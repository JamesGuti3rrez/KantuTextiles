"""Registro de modelos (backend/modelos.json) y creación del motor activo.

Solo se carga UN motor por proceso: el de KANTU_MODELO_ACTIVO. Cambiar de modelo = cambiar la variable
y reiniciar el backend. Las rutas de los pesos se escriben en el JSON como ${KANTU_RAIZ_MODELOS}/...
y se resuelven con los ajustes; así el repositorio no contiene rutas privadas.
"""
from __future__ import annotations

import importlib
import json
import re
from pathlib import Path

from .base import MODALIDADES, EspecModelo, Motor

# tipo de motor -> "módulo:Clase". Se importa solo el que se usa (el de prueba no necesita torch).
TIPOS = {
    "sd15_lora_dpm": "backend.app.modelos.sd15_lora_dpm:MotorSD15LoraDPM",
    "prueba": "backend.app.modelos.prueba:MotorPrueba",
}
RANGOS_OBLIGATORIOS = ("pasos", "cfg")
VARIABLE = re.compile(r"\$\{([A-Z0-9_]+)\}")


def cargar_registro(archivo: Path) -> dict[str, EspecModelo]:
    datos = json.loads(archivo.read_text(encoding="utf-8"))
    modelos = datos.get("modelos")
    if not isinstance(modelos, dict) or not modelos:
        raise ValueError(f"{archivo.name}: falta el objeto 'modelos'")
    registro: dict[str, EspecModelo] = {}
    for id_, m in modelos.items():
        faltan = [k for k in ("tipo", "nombre", "version", "capacidades", "validado", "rangos") if k not in m]
        if faltan:
            raise ValueError(f"{archivo.name}: al modelo {id_!r} le falta {', '.join(faltan)}")
        if m["tipo"] not in TIPOS:
            raise ValueError(f"{archivo.name}: tipo de motor desconocido {m['tipo']!r} en {id_!r}")
        capacidades = tuple(m["capacidades"])
        if not capacidades or any(c not in MODALIDADES for c in capacidades):
            raise ValueError(f"{archivo.name}: capacidades no válidas en {id_!r}: {capacidades}")
        rangos = m["rangos"]
        necesarios = RANGOS_OBLIGATORIOS + (("strength",) if "guiada" in capacidades else ())
        for clave in necesarios:
            if clave not in m["validado"] or clave not in rangos:
                raise ValueError(f"{archivo.name}: {id_!r} necesita 'validado.{clave}' y 'rangos.{clave}'")
            lo, hi = rangos[clave]
            if not lo <= m["validado"][clave] <= hi:
                raise ValueError(f"{archivo.name}: en {id_!r} el valor validado de {clave} está fuera de su rango")
        registro[id_] = EspecModelo(id=id_, tipo=m["tipo"], nombre=m["nombre"], version=m["version"],
                                    capacidades=capacidades, validado=dict(m["validado"]),
                                    rangos={k: list(v) for k, v in rangos.items()}, datos=m)
    return registro


def resolver(texto: str, variables: dict[str, str]) -> str:
    """Sustituye ${VAR} por su valor; falla con un mensaje claro si la variable no está definida."""
    def cambiar(m: re.Match) -> str:
        valor = variables.get(m.group(1), "")
        if not valor:
            raise ValueError(f"Falta definir {m.group(1)} en backend/.env (se usa en modelos.json).")
        return valor
    return VARIABLE.sub(cambiar, texto)


def clase_motor(tipo: str) -> type[Motor]:
    modulo, clase = TIPOS[tipo].split(":")
    return getattr(importlib.import_module(modulo), clase)


def crear_motor(ajustes, registro: dict[str, EspecModelo] | None = None) -> Motor:
    registro = registro if registro is not None else cargar_registro(ajustes.archivo_modelos)
    espec = registro.get(ajustes.modelo_activo)
    if espec is None:
        raise ValueError(f"KANTU_MODELO_ACTIVO={ajustes.modelo_activo!r} no está en {Path(ajustes.archivo_modelos).name} "
                         f"(opciones: {', '.join(registro)})")
    # En modo prueba se usa el motor de ejemplo con la MISMA especificación (rangos, capacidades):
    # la API y la web se comportan igual que con el modelo real, pero sin GPU.
    tipo = "prueba" if ajustes.modo == "prueba" else espec.tipo
    return clase_motor(tipo)(espec, ajustes)
