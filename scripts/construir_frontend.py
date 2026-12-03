"""Construye la web estática para Vercel (o para servirla en local como en Vercel).

    python3 scripts/construir_frontend.py

- Copia frontend/ a dist/.
- Escribe dist/js/config.js con la URL del backend tomada de KANTU_API_URL; si no está definida,
  escribe null y la web muestra «generación temporalmente no disponible».
- Comprueba que todas las referencias locales (src, href, url()) existen en dist/.
- Falla si en dist/ aparece algo que no debe publicarse (pesos, .env, rutas locales, claves).

Solo usa la biblioteca estándar: no hace falta instalar nada.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
from pathlib import Path
from urllib.parse import urlparse

RAIZ = Path(__file__).resolve().parent.parent
ORIGEN = RAIZ / "frontend"
DESTINO = RAIZ / "dist"

EXT_PROHIBIDAS = {".safetensors", ".ckpt", ".pt", ".pth", ".bin", ".onnx", ".env", ".py", ".jsonl"}
TEXTO_PROHIBIDO = [
    (re.compile(r"/home/[A-Za-z0-9_.-]+"), "ruta local /home/..."),
    (re.compile(r"/mnt/[a-z]/"), "ruta local /mnt/..."),
    (re.compile(r"[A-Za-z]:\\\\?(Users|Modelos)"), "ruta local de Windows"),
    (re.compile(r"KANTU_CLAVE"), "nombre de la variable de la clave"),
    (re.compile(r"hf_[A-Za-z0-9]{30,}"), "token de Hugging Face"),
]
EXT_TEXTO = {".html", ".js", ".css", ".svg", ".json", ".txt", ".md"}
REF_HTML = re.compile(r"""(?:src|href)\s*=\s*["']([^"'#]+)["']""", re.I)
REF_CSS = re.compile(r"""url\(\s*["']?([^"')]+)["']?\s*\)""", re.I)


def fallar(msg: str) -> None:
    print("ERROR: " + msg, file=sys.stderr)
    sys.exit(1)


def url_api() -> str | None:
    valor = os.environ.get("KANTU_API_URL", "").strip().rstrip("/")
    if not valor:
        return None
    u = urlparse(valor)
    local = u.hostname in {"127.0.0.1", "localhost"}
    if u.scheme not in {"http", "https"} or not u.hostname:
        fallar(f"KANTU_API_URL no es una URL válida: {valor!r}")
    if u.scheme != "https" and not local:
        fallar("KANTU_API_URL debe usar https:// (una página https no puede llamar a una API http).")
    if u.username or u.password or u.query or u.fragment or u.path not in {"", "/"}:
        fallar("KANTU_API_URL debe ser solo el origen del backend, sin usuario, ruta ni parámetros.")
    return valor


def copiar() -> None:
    if DESTINO.exists():
        shutil.rmtree(DESTINO)
    shutil.copytree(ORIGEN, DESTINO)


def escribir_config(api: str | None) -> None:
    contenido = (
        "// Generado por scripts/construir_frontend.py. No editar a mano.\n"
        f"window.KANTU_API = {json.dumps(api)};\n"
    )
    (DESTINO / "js" / "config.js").write_text(contenido, encoding="utf-8")


def verificar_referencias() -> list[str]:
    rotas = []
    for f in DESTINO.rglob("*"):
        if f.suffix not in {".html", ".css"}:
            continue
        texto = f.read_text(encoding="utf-8")
        refs = REF_HTML.findall(texto) if f.suffix == ".html" else REF_CSS.findall(texto)
        for ref in refs:
            ref = ref.strip()
            if re.match(r"^(https?:|data:|mailto:|//)", ref, re.I):
                continue
            ruta = (f.parent / ref.split("?")[0]).resolve()
            if not ruta.is_file() or DESTINO.resolve() not in ruta.parents:
                rotas.append(f"{f.relative_to(DESTINO)} -> {ref}")
    return rotas


def escanear() -> list[str]:
    problemas = []
    for f in DESTINO.rglob("*"):
        if not f.is_file():
            continue
        rel = f.relative_to(DESTINO)
        if f.suffix.lower() in EXT_PROHIBIDAS or f.name.startswith(".env"):
            problemas.append(f"{rel}: tipo de archivo que no debe publicarse")
        if f.suffix.lower() in EXT_TEXTO:
            texto = f.read_text(encoding="utf-8", errors="replace")
            for patron, desc in TEXTO_PROHIBIDO:
                if patron.search(texto):
                    problemas.append(f"{rel}: contiene {desc}")
    return problemas


def main() -> None:
    if not (ORIGEN / "index.html").is_file():
        fallar(f"No se encontró {ORIGEN / 'index.html'}")
    api = url_api()
    copiar()
    escribir_config(api)
    rotas = verificar_referencias()
    if rotas:
        fallar("Referencias rotas en dist/:\n  " + "\n  ".join(rotas))
    problemas = escanear()
    if problemas:
        fallar("dist/ contiene material que no debe publicarse:\n  " + "\n  ".join(problemas))
    total = sum(f.stat().st_size for f in DESTINO.rglob("*") if f.is_file())
    n = sum(1 for f in DESTINO.rglob("*") if f.is_file())
    print(f"dist/ listo: {n} archivos, {total / 1e6:.2f} MB")
    print("Backend: " + (api or "no configurado (la web mostrará «generación no disponible»)"))


if __name__ == "__main__":
    main()
