"""Esquemas de entrada de la API. Los rangos finos (pasos, CFG, strength) dependen del modelo activo
y los comprueba el servicio con backend/modelos.json; aquí solo se fijan límites generales."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

SEMILLA_MAX = 2**32 - 1


class _Base(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PeticionLibre(_Base):
    categoria: str = Field(min_length=1, max_length=64)
    semilla: int | None = Field(default=None, ge=0, le=SEMILLA_MAX)
    pasos: int | None = Field(default=None, ge=1, le=200)
    cfg: float | None = Field(default=None, ge=0, le=50)


class PeticionGuiada(PeticionLibre):
    plantilla: str = Field(min_length=3, max_length=48, pattern=r"^[a-z][a-z_]*_[A-Z]$")
    strength: float | None = Field(default=None, gt=0, le=1)


class PeticionGuardar(_Base):
    id: str = Field(min_length=32, max_length=32)


# --- rutas anteriores (compatibilidad) ---
class PeticionGenerarLegado(_Base):
    category: str = Field(min_length=1, max_length=64)
    style: Literal["fiel", "equilibrado", "creativo"] = "equilibrado"
    seed: int | None = Field(default=None, ge=0, le=SEMILLA_MAX)
    steps: int | None = Field(default=None, ge=10, le=60)
    guidance_scale: float | None = Field(default=None, ge=1, le=15)


class PeticionGuardarLegado(_Base):
    image_id: str = Field(min_length=32, max_length=32)
