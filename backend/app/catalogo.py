"""Las 7 categorías de motivos de Sikka y sus prompts (backend/categorias.json).

Los prompts deben ser EXACTAMENTE los del adaptador activo (su prompts.json): el motor real lo comprueba
al arrancar y no genera si no coinciden.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

EXTENSIONES_FOTO = {".jpg", ".jpeg", ".png", ".webp"}
MAX_FOTOS = 4


@dataclass(frozen=True)
class Categoria:
    id: str
    nombre: str
    descripcion: str
    tipo: str
    prompt: str
    prompt_confirmado: bool


class Catalogo:
    def __init__(self, archivo: Path, carpeta_referencias: Path):
        self.carpeta_referencias = carpeta_referencias
        datos = json.loads(archivo.read_text(encoding="utf-8"))
        categorias = datos.get("categorias")
        if not isinstance(categorias, list) or not categorias:
            raise ValueError(f"{archivo.name}: falta la lista 'categorias'")
        vistas: set[str] = set()
        self._lista: list[Categoria] = []
        for i, c in enumerate(categorias):
            faltan = [k for k in ("id", "nombre", "descripcion", "tipo", "prompt") if not str(c.get(k, "")).strip()]
            if faltan:
                raise ValueError(f"{archivo.name}: a la categoría #{i + 1} le falta {', '.join(faltan)}")
            if c["id"] in vistas:
                raise ValueError(f"{archivo.name}: el id {c['id']!r} está repetido")
            vistas.add(c["id"])
            self._lista.append(Categoria(
                id=c["id"], nombre=c["nombre"], descripcion=c["descripcion"], tipo=c["tipo"],
                prompt=c["prompt"].strip(), prompt_confirmado=bool(c.get("prompt_confirmado", False)),
            ))
        self._por_id = {c.id: c for c in self._lista}

    def __iter__(self):
        return iter(self._lista)

    def __len__(self) -> int:
        return len(self._lista)

    def obtener(self, id_: str) -> Categoria | None:
        return self._por_id.get(id_)

    def prompts(self) -> dict[str, str]:
        return {c.id: c.prompt for c in self._lista}

    def provisionales(self) -> list[str]:
        return [c.id for c in self._lista if not c.prompt_confirmado]

    def fotos(self, id_: str) -> list[str]:
        """URLs de hasta 4 fotos reales en backend/referencias/<id>/ (si el equipo las agrega)."""
        carpeta = self.carpeta_referencias / id_
        if not carpeta.is_dir():
            return []
        archivos = sorted(p.name for p in carpeta.iterdir() if p.is_file() and p.suffix.lower() in EXTENSIONES_FOTO)
        return [f"/referencias/{id_}/{nombre}" for nombre in archivos[:MAX_FOTOS]]
