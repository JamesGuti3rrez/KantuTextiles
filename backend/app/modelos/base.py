"""Interfaz común de los motores de generación.

Un motor carga UN modelo (una sola vez) y genera UNA imagen por llamada. La API y el servicio solo
conocen esta interfaz; para usar otro modelo compatible basta con otra entrada en backend/modelos.json,
y para otra arquitectura, una clase nueva que herede de Motor y se registre en registro.TIPOS.
"""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Any

from PIL import Image

log = logging.getLogger("kantu.motor")

MODALIDADES = ("libre", "guiada")


class MotorNoDisponible(Exception):
    """El motor todavía carga o no pudo iniciar."""


class GeneracionFallida(Exception):
    """La imagen no se pudo generar (por ejemplo, falta de memoria en la GPU)."""


@dataclass(frozen=True)
class EspecModelo:
    """Una entrada de backend/modelos.json."""

    id: str
    tipo: str
    nombre: str
    version: str
    capacidades: tuple[str, ...]
    validado: dict[str, Any]
    rangos: dict[str, list[float]]
    datos: dict[str, Any] = field(default_factory=dict, compare=False)

    def publico(self) -> dict:
        """Lo que se puede mostrar en la web (sin rutas ni detalles internos)."""
        return {"id": self.id, "nombre": self.nombre, "version": self.version, "capacidades": list(self.capacidades),
                "validado": dict(self.validado), "rangos": {k: list(v) for k, v in self.rangos.items()}}


@dataclass(frozen=True)
class PeticionMotor:
    modalidad: str                 # "libre" | "guiada"
    categoria: str
    prompt: str
    semilla: int
    pasos: int
    cfg: float
    strength: float | None = None
    plantilla: Image.Image | None = None   # RGB 512x512, solo en la modalidad guiada


@dataclass
class Resultado:
    imagen: Image.Image
    extra: dict[str, Any] = field(default_factory=dict)   # p. ej. {"vae_fp32": True, "pasos_ejecutados": 24}


class Motor:
    """estado: 'cargando' | 'listo' | 'error'."""

    tipo = "base"

    def __init__(self, espec: EspecModelo, ajustes) -> None:
        self.espec = espec
        self.ajustes = ajustes
        self.estado = "cargando"
        self.gpu = False
        self.error: str | None = None
        self.carga_s: float | None = None
        self.prompts: dict[str, str] = {}

    @property
    def capacidades(self) -> tuple[str, ...]:
        return self.espec.capacidades

    def iniciar(self, prompts: dict[str, str], en_segundo_plano: bool = True) -> None:
        """Carga el modelo. En segundo plano para que la web abra al instante (/salud responde 'cargando')."""
        self.prompts = dict(prompts)
        if en_segundo_plano:
            threading.Thread(target=self._cargar_seguro, name="carga-modelo", daemon=True).start()
        else:
            self._cargar_seguro()

    def _cargar_seguro(self) -> None:
        inicio = time.perf_counter()
        try:
            self.cargar()
            self.carga_s = round(time.perf_counter() - inicio, 1)
            self.estado = "listo"
            log.info("Modelo %s listo en %.1f s", self.espec.id, self.carga_s)
        except Exception as exc:  # noqa: BLE001 - se informa y la web muestra "no disponible"
            self.estado = "error"
            self.error = str(exc)
            log.exception("No se pudo cargar el modelo %s: %s", self.espec.id, exc)

    def generar(self, peticion: PeticionMotor) -> Resultado:
        if self.estado == "cargando":
            raise MotorNoDisponible("El generador se está preparando.")
        if self.estado != "listo":
            raise MotorNoDisponible("El generador no está disponible.")
        if peticion.modalidad not in self.capacidades:
            raise ValueError(f"El modelo activo no ofrece la modalidad {peticion.modalidad!r}.")
        if peticion.modalidad == "guiada" and peticion.plantilla is None:
            raise ValueError("La modalidad guiada necesita una plantilla.")
        return self._generar(peticion)

    def info(self) -> dict:
        """Información técnica para el registro del servidor (no se envía tal cual a la web)."""
        return {"modelo": self.espec.id, "tipo": self.tipo, "gpu": self.gpu, "carga_s": self.carga_s}

    # --- a implementar por cada motor ---
    def cargar(self) -> None:  # pragma: no cover
        raise NotImplementedError

    def _generar(self, peticion: PeticionMotor) -> Resultado:  # pragma: no cover
        raise NotImplementedError
