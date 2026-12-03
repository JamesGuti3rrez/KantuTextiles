"""Servicio de generación: valida la solicitud, espera su turno de GPU, llama al motor y guarda el resultado.

No conoce ningún modelo concreto: usa la especificación del registro (valores validados, rangos y
capacidades) y la interfaz Motor. Una sola generación a la vez en la GPU; como mucho
KANTU_MAX_EN_ESPERA solicitudes esperando y, cada una, KANTU_ESPERA_MAX_S segundos. Si se supera,
responde "ocupado" sin tocar la GPU.
"""
from __future__ import annotations

import logging
import secrets
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timezone

from ..almacen import Almacen
from ..catalogo import Catalogo
from ..modelos.base import MODALIDADES, GeneracionFallida, Motor, MotorNoDisponible, PeticionMotor
from ..plantillas import Plantillas

log = logging.getLogger("kantu.servicio")
SEMILLA_MAX = 2**32 - 1


class SolicitudInvalida(Exception):
    def __init__(self, detalle: str, codigo: str = "solicitud_invalida", campos: list[str] | None = None):
        super().__init__(detalle)
        self.detalle, self.codigo, self.campos = detalle, codigo, campos or []


class Ocupado(Exception):
    def __init__(self, reintentar_s: int = 5):
        super().__init__("El generador está ocupado con otras imágenes. Se reintentará en unos segundos.")
        self.reintentar_s = reintentar_s


class TurnosGPU:
    """Una generación a la vez; cola corta y acotada en el tiempo."""

    def __init__(self, max_en_espera: int, espera_max_s: float):
        self.max_en_espera = max_en_espera
        self.espera_max_s = espera_max_s
        self._gpu = threading.Lock()
        self._mutex = threading.Lock()
        self._en_curso = 0      # generando + esperando

    @property
    def ocupacion(self) -> int:
        return self._en_curso

    @contextmanager
    def turno(self):
        with self._mutex:
            if self._en_curso >= 1 + self.max_en_espera:
                raise Ocupado()
            self._en_curso += 1
        try:
            if not self._gpu.acquire(timeout=self.espera_max_s):
                raise Ocupado()
            try:
                yield
            finally:
                self._gpu.release()
        finally:
            with self._mutex:
                self._en_curso -= 1


class ServicioGeneracion:
    def __init__(self, ajustes, catalogo: Catalogo, plantillas: Plantillas, motor: Motor, almacen: Almacen):
        self.ajustes, self.catalogo, self.plantillas, self.motor, self.almacen = ajustes, catalogo, plantillas, motor, almacen
        self.turnos = TurnosGPU(ajustes.max_en_espera, ajustes.espera_max_s)

    # --- información para la web ---
    @property
    def espec(self):
        return self.motor.espec

    def guiada_disponible(self) -> bool:
        return "guiada" in self.motor.capacidades and len(self.plantillas) > 0

    def modalidades(self, categoria: str) -> list[str]:
        mods = ["libre"] if "libre" in self.motor.capacidades else []
        if self.guiada_disponible() and self.plantillas.listar(categoria):
            mods.append("guiada")
        return mods

    def capacidades_activas(self) -> list[str]:
        return [m for m in self.motor.capacidades if m != "guiada" or self.guiada_disponible()]

    # --- generación ---
    def _rango(self, nombre: str, valor: float, campos: list[str]) -> None:
        lo, hi = self.espec.rangos[nombre]
        if not lo <= valor <= hi:
            campos.append(nombre)

    def preparar(self, modalidad: str, datos: dict) -> tuple[PeticionMotor, dict]:
        """Valida y completa con los valores por defecto del modelo. Devuelve la petición y los metadatos."""
        if modalidad not in MODALIDADES or modalidad not in self.capacidades_activas():
            raise SolicitudInvalida("El modelo activo no ofrece esa modalidad de generación.", "modalidad_no_disponible")
        categoria = self.catalogo.obtener(datos.get("categoria", ""))
        if categoria is None:
            raise SolicitudInvalida("Categoría desconocida.", "categoria_desconocida", ["categoria"])
        v = self.espec.validado
        pasos = int(datos["pasos"]) if datos.get("pasos") is not None else int(v["pasos"])
        cfg = float(datos["cfg"]) if datos.get("cfg") is not None else float(v["cfg"])
        campos: list[str] = []
        self._rango("pasos", pasos, campos)
        self._rango("cfg", cfg, campos)
        strength = plantilla = imagen_plantilla = None
        if modalidad == "guiada":
            plantilla = self.plantillas.obtener(datos.get("plantilla", ""))
            if plantilla is None:
                raise SolicitudInvalida("Plantilla no disponible.", "plantilla_no_disponible", ["plantilla"])
            if plantilla.categoria != categoria.id:
                raise SolicitudInvalida("Esa plantilla no corresponde a la categoría elegida.", "plantilla_otra_categoria",
                                        ["plantilla"])
            strength = float(datos["strength"]) if datos.get("strength") is not None else float(v["strength"])
            self._rango("strength", strength, campos)
            imagen_plantilla = self.plantillas.imagen(plantilla)
        if campos:
            raise SolicitudInvalida("Hay parámetros fuera del rango permitido.", "fuera_de_rango", campos)
        semilla = datos.get("semilla")
        semilla = int(semilla) if semilla is not None else secrets.randbelow(SEMILLA_MAX + 1)
        validados = pasos == int(v["pasos"]) and cfg == float(v["cfg"]) and (
            modalidad == "libre" or strength == float(v["strength"]))
        peticion = PeticionMotor(modalidad=modalidad, categoria=categoria.id, prompt=categoria.prompt, semilla=semilla,
                                 pasos=pasos, cfg=cfg, strength=strength, plantilla=imagen_plantilla)
        lado = int(v.get("resolucion", 512))
        meta = {
            "modelo": {"id": self.espec.id, "nombre": self.espec.nombre, "version": self.espec.version},
            "modo": self.ajustes.modo, "categoria": categoria.id, "categoria_nombre": categoria.nombre,
            "modalidad": modalidad, "prompt": categoria.prompt, "semilla": semilla, "pasos": pasos, "cfg": cfg,
            "strength": strength, "plantilla": plantilla.id if plantilla else None,
            "plantilla_sha256": plantilla.sha256 if plantilla else None,
            "scheduler": v.get("scheduler"), "ancho": lado, "alto": lado, "parametros_validados": validados,
        }
        return peticion, meta

    def generar(self, modalidad: str, datos: dict, propietario: str | None, extra_meta: dict | None = None) -> dict:
        if self.motor.estado != "listo":
            raise MotorNoDisponible("El generador se está preparando." if self.motor.estado == "cargando"
                                    else "El generador no está disponible.")
        peticion, meta = self.preparar(modalidad, datos)
        with self.turnos.turno():
            inicio = time.perf_counter()
            try:
                resultado = self.motor.generar(peticion)
            except (MotorNoDisponible, GeneracionFallida):
                raise
            except Exception as exc:  # noqa: BLE001 - el detalle va al registro del servidor, nunca a la respuesta
                log.exception("Error del motor al generar (%s, %s)", modalidad, peticion.categoria)
                raise GeneracionFallida(str(exc)) from exc
            duracion = time.perf_counter() - inicio
        meta.update(extra_meta or {})
        meta.update({
            "creado": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "duracion_s": round(duracion, 2), "ancho": resultado.imagen.width, "alto": resultado.imagen.height,
            "detalles_motor": resultado.extra,
        })
        if propietario:
            meta["propietario"] = propietario
        guardado = self.almacen.guardar_imagen(resultado.imagen, meta)
        log.info("Imagen %s · %s · %s · semilla %s · %.2f s", guardado["id"][:8], modalidad, peticion.categoria,
                 peticion.semilla, duracion)
        return guardado
