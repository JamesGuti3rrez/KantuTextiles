"""Plantillas geométricas de la generación guiada (experimento 24).

Se leen de KANTU_PLANTILLAS (carpeta con los PNG) y se verifican contra el manifiesto plantillas.csv
del experimento (por defecto, ../tablas/plantillas.csv junto a esa carpeta), que guarda el sha256 de cada
archivo. Solo se ofrecen las plantillas íntegras. Los archivos se buscan por su id dentro de la carpeta
configurada (la columna 'archivo' del CSV, con la ruta absoluta original, se ignora) y la web solo ve ids.
"""
from __future__ import annotations

import csv
import hashlib
import logging
import re
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

log = logging.getLogger("kantu.plantillas")
ID_PLANTILLA = re.compile(r"^[a-z][a-z_]{0,40}_[A-Z]$")


@dataclass(frozen=True)
class Plantilla:
    id: str
    categoria: str
    variante: str
    descripcion: str
    sha256: str
    archivo: Path

    def publico(self) -> dict:
        return {"id": self.id, "categoria": self.categoria, "variante": self.variante,
                "descripcion": self.descripcion, "url": f"/api/v1/plantillas/{self.id}.png"}


class Plantillas:
    def __init__(self, carpeta: Path | None, manifiesto: Path | None = None, lado: int = 512):
        self.carpeta = carpeta
        self.problemas: list[str] = []
        self._validas: dict[str, Plantilla] = {}
        self._cache: dict[str, Image.Image] = {}
        if carpeta is None:
            return
        manifiesto = manifiesto or (carpeta.parent / "tablas" / "plantillas.csv")
        if not carpeta.is_dir():
            self.problemas.append("La carpeta de plantillas (KANTU_PLANTILLAS) no existe.")
            return
        if not manifiesto.is_file():
            self.problemas.append("No se encontró el manifiesto plantillas.csv con los sha256.")
            return
        with manifiesto.open(encoding="utf-8", newline="") as f:
            filas = list(csv.DictReader(f))
        for fila in filas:
            id_ = f"{fila.get('clase', '').strip()}_{fila.get('plantilla', '').strip()}"
            if not ID_PLANTILLA.match(id_):
                self.problemas.append(f"Fila del manifiesto con id no válido: {id_!r}")
                continue
            archivo = carpeta / f"{id_}.png"
            esperado = (fila.get("sha256") or "").strip().lower()
            if not archivo.is_file():
                self.problemas.append(f"{id_}: falta el archivo")
                continue
            real = hashlib.sha256(archivo.read_bytes()).hexdigest()
            if real != esperado:
                self.problemas.append(f"{id_}: el sha256 no coincide con el manifiesto")
                continue
            try:
                with Image.open(archivo) as im:
                    if im.size != (lado, lado):
                        self.problemas.append(f"{id_}: mide {im.size}, se esperaba {lado}x{lado}")
                        continue
            except OSError:
                self.problemas.append(f"{id_}: no es una imagen válida")
                continue
            self._validas[id_] = Plantilla(id=id_, categoria=fila["clase"].strip(), variante=fila["plantilla"].strip(),
                                           descripcion=(fila.get("descripcion") or "").strip(), sha256=real, archivo=archivo)
        for p in self.problemas:
            log.warning("Plantilla descartada: %s", p)
        log.info("Plantillas íntegras: %d", len(self._validas))

    def __len__(self) -> int:
        return len(self._validas)

    def listar(self, categoria: str | None = None) -> list[Plantilla]:
        return [p for p in self._validas.values() if categoria is None or p.categoria == categoria]

    def categorias(self) -> set[str]:
        return {p.categoria for p in self._validas.values()}

    def obtener(self, id_: str) -> Plantilla | None:
        if not ID_PLANTILLA.match(id_ or ""):
            return None
        return self._validas.get(id_)

    def imagen(self, plantilla: Plantilla) -> Image.Image:
        """RGB 512x512, igual que np.asarray(a512(...)) en el notebook 24 (PNG sin pérdidas)."""
        if plantilla.id not in self._cache:
            with Image.open(plantilla.archivo) as im:
                self._cache[plantilla.id] = im.convert("RGB")
        return self._cache[plantilla.id]
