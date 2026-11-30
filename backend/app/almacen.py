"""Archivos generados: imágenes, registro de parámetros y diseños guardados (Mis diseños)."""
from __future__ import annotations

import json
import re
import shutil
import threading
import uuid
from pathlib import Path

from PIL import Image

ID_VALIDO = re.compile(r"^[a-f0-9]{32}$")


class Almacen:
    """
    datos/
      imagenes/<id>.png + <id>.json   últimas imágenes generadas (se borran las más antiguas)
      guardadas/<id>.png              diseños que la empresa guardó (no se borran solos)
      guardados.json                  lista de Mis diseños, la más reciente primero
      registro.jsonl                  una línea por imagen generada, con todos sus parámetros
    """

    def __init__(self, carpeta: Path, max_imagenes: int):
        self.carpeta = carpeta
        self.imagenes = carpeta / "imagenes"
        self.guardadas = carpeta / "guardadas"
        self.archivo_guardados = carpeta / "guardados.json"
        self.archivo_registro = carpeta / "registro.jsonl"
        self.max_imagenes = max_imagenes
        self._lock = threading.Lock()
        self.imagenes.mkdir(parents=True, exist_ok=True)
        self.guardadas.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def id_valido(id_: str) -> bool:
        return bool(ID_VALIDO.match(id_ or ""))

    # --- imágenes generadas ---
    def guardar_imagen(self, imagen: Image.Image, meta: dict) -> dict:
        id_ = uuid.uuid4().hex
        meta = {**meta, "id": id_, "image_url": f"/generadas/imagenes/{id_}.png"}
        with self._lock:
            imagen.save(self.imagenes / f"{id_}.png", format="PNG", optimize=True)
            (self.imagenes / f"{id_}.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
            with self.archivo_registro.open("a", encoding="utf-8") as f:
                f.write(json.dumps(meta, ensure_ascii=False) + "\n")
            self._limpiar()
        return meta

    def _limpiar(self) -> None:
        """Conserva solo las últimas max_imagenes (los diseños guardados están aparte y no se tocan)."""
        pngs = sorted(self.imagenes.glob("*.png"), key=lambda p: p.stat().st_mtime_ns)
        for png in pngs[: max(0, len(pngs) - self.max_imagenes)]:
            png.unlink(missing_ok=True)
            png.with_suffix(".json").unlink(missing_ok=True)

    def meta_imagen(self, id_: str) -> dict | None:
        if not self.id_valido(id_):
            return None
        archivo = self.imagenes / f"{id_}.json"
        if not archivo.is_file():
            return None
        return json.loads(archivo.read_text(encoding="utf-8"))

    # --- Mis diseños ---
    def _leer_guardados(self) -> list[dict]:
        if not self.archivo_guardados.is_file():
            return []
        try:
            datos = json.loads(self.archivo_guardados.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return []
        return datos if isinstance(datos, list) else []

    def _escribir_guardados(self, lista: list[dict]) -> None:
        temporal = self.archivo_guardados.with_suffix(".tmp")
        temporal.write_text(json.dumps(lista, ensure_ascii=False, indent=1), encoding="utf-8")
        temporal.replace(self.archivo_guardados)

    def listar_disenos(self) -> list[dict]:
        with self._lock:
            return [d for d in self._leer_guardados() if (self.guardadas / f"{d['id']}.png").is_file()]

    def guardar_diseno(self, id_: str) -> dict | None:
        """Copia la imagen a guardadas/. Devuelve None si la imagen no existe (o ya se borró)."""
        with self._lock:
            lista = self._leer_guardados()
            existente = next((d for d in lista if d["id"] == id_), None)
            if existente:
                return existente
            meta = self.meta_imagen(id_)
            origen = self.imagenes / f"{id_}.png"
            if meta is None or not origen.is_file():
                return None
            shutil.copy2(origen, self.guardadas / f"{id_}.png")
            diseno = {**meta, "image_url": f"/generadas/guardadas/{id_}.png"}
            self._escribir_guardados([diseno, *lista])
            return diseno

    def eliminar_diseno(self, id_: str) -> bool:
        with self._lock:
            lista = self._leer_guardados()
            nueva = [d for d in lista if d["id"] != id_]
            if len(nueva) == len(lista):
                return False
            self._escribir_guardados(nueva)
            (self.guardadas / f"{id_}.png").unlink(missing_ok=True)
            return True
