"""Archivos generados: imágenes, metadatos, registro y diseños guardados (Mis diseños).

Todo vive en KANTU_CARPETA_DATOS, separado del repositorio y de los resultados de investigación.
Cada imagen y cada diseño guardado lleva el 'propietario' (hash del identificador del navegador que la
pidió): Mis diseños y los metadatos solo se muestran a su propietario. No es una autenticación real
(ver docs/INTEGRACION_MODELO.md); evita que los diseños de unos se mezclen con los de otros.
"""
from __future__ import annotations

import json
import re
import shutil
import threading
import uuid
from pathlib import Path

from PIL import Image, PngImagePlugin

ID_VALIDO = re.compile(r"^[a-f0-9]{32}$")
# Campos internos que nunca viajan al navegador ni se escriben dentro del PNG
PRIVADOS = ("propietario",)


def normalizar(meta: dict) -> dict:
    """Convierte metadatos del formato anterior (category, seed, image_url…) al actual."""
    if "categoria" in meta or "category" not in meta:
        return meta
    return {
        "id": meta.get("id"), "creado": meta.get("created_at"),
        "modelo": {"id": "", "nombre": meta.get("model", ""), "version": ""},
        "categoria": meta.get("category"), "categoria_nombre": meta.get("category_name"), "modalidad": "libre",
        "prompt": meta.get("prompt", ""), "semilla": meta.get("seed"), "pasos": meta.get("steps"),
        "cfg": meta.get("guidance_scale"), "strength": None, "plantilla": None,
        "ancho": meta.get("width"), "alto": meta.get("height"), "parametros_validados": None,
        "duracion_s": round(meta.get("duration_ms", 0) / 1000, 2), "estilo": meta.get("style"),
        "url_imagen": meta.get("image_url"), **({"propietario": meta["propietario"]} if "propietario" in meta else {}),
    }


def publico(meta: dict) -> dict:
    return {k: v for k, v in meta.items() if k not in PRIVADOS}


class Almacen:
    """
    datos/
      imagenes/<id>.png + <id>.json   últimas imágenes generadas (se borran las más antiguas)
      guardadas/<id>.png              diseños guardados en Mis diseños (no se borran solos)
      guardados.json                  lista de Mis diseños, la más reciente primero
      registro.jsonl                  una línea por imagen generada, con todos sus parámetros
    """

    def __init__(self, carpeta: Path, max_imagenes: int, local: bool = True):
        self.carpeta = carpeta
        self.imagenes = carpeta / "imagenes"
        self.guardadas = carpeta / "guardadas"
        self.archivo_guardados = carpeta / "guardados.json"
        self.archivo_registro = carpeta / "registro.jsonl"
        self.max_imagenes = max_imagenes
        # En local, lo que no tiene propietario (datos de versiones anteriores) sigue visible
        self.local = local
        self._lock = threading.Lock()
        self.imagenes.mkdir(parents=True, exist_ok=True)
        self.guardadas.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def id_valido(id_: str) -> bool:
        return bool(ID_VALIDO.match(id_ or ""))

    def visible(self, meta: dict, propietario: str | None) -> bool:
        dueno = meta.get("propietario")
        if dueno:
            return dueno == propietario
        return self.local

    # --- imágenes generadas ---
    def guardar_imagen(self, imagen: Image.Image, meta: dict) -> dict:
        id_ = uuid.uuid4().hex
        meta = {**meta, "id": id_, "url_imagen": f"/generadas/imagenes/{id_}.png"}
        info = PngImagePlugin.PngInfo()
        info.add_text("kantu", json.dumps(publico(meta), ensure_ascii=False))
        with self._lock:
            imagen.save(self.imagenes / f"{id_}.png", format="PNG", pnginfo=info)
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
        return normalizar(json.loads(archivo.read_text(encoding="utf-8")))

    def meta_visible(self, id_: str, propietario: str | None) -> dict | None:
        """Metadatos de una imagen reciente o de un diseño guardado, solo si los puede ver ese propietario."""
        meta = self.meta_imagen(id_)
        if meta is None:
            with self._lock:
                meta = next((d for d in self._leer_guardados() if d.get("id") == id_), None)
        if meta is None or not self.visible(meta, propietario):
            return None
        return meta

    # --- Mis diseños ---
    def _leer_guardados(self) -> list[dict]:
        if not self.archivo_guardados.is_file():
            return []
        try:
            datos = json.loads(self.archivo_guardados.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return []
        return [normalizar(d) for d in datos] if isinstance(datos, list) else []

    def _escribir_guardados(self, lista: list[dict]) -> None:
        temporal = self.archivo_guardados.with_suffix(".tmp")
        temporal.write_text(json.dumps(lista, ensure_ascii=False, indent=1), encoding="utf-8")
        temporal.replace(self.archivo_guardados)

    def listar_disenos(self, propietario: str | None) -> list[dict]:
        with self._lock:
            return [d for d in self._leer_guardados()
                    if self.visible(d, propietario) and (self.guardadas / f"{d['id']}.png").is_file()]

    def guardar_diseno(self, id_: str, propietario: str | None) -> dict | None:
        """Copia la imagen a guardadas/. None si no existe, ya se borró o es de otra persona."""
        with self._lock:
            lista = self._leer_guardados()
            existente = next((d for d in lista if d["id"] == id_), None)
            if existente:
                return existente if self.visible(existente, propietario) else None
            meta = self.meta_imagen(id_)
            origen = self.imagenes / f"{id_}.png"
            if meta is None or not origen.is_file() or not self.visible(meta, propietario):
                return None
            shutil.copy2(origen, self.guardadas / f"{id_}.png")
            diseno = {**meta, "url_imagen": f"/generadas/guardadas/{id_}.png"}
            if propietario:
                diseno["propietario"] = propietario
            self._escribir_guardados([diseno, *lista])
            return diseno

    def eliminar_diseno(self, id_: str, propietario: str | None) -> bool:
        with self._lock:
            lista = self._leer_guardados()
            objetivo = next((d for d in lista if d["id"] == id_), None)
            if objetivo is None or not self.visible(objetivo, propietario):
                return False
            self._escribir_guardados([d for d in lista if d["id"] != id_])
            (self.guardadas / f"{id_}.png").unlink(missing_ok=True)
            return True
