"""Ajustes del backend.

Se leen de variables de entorno con prefijo KANTU_ y, si existe, del archivo backend/.env
(las variables de entorno tienen prioridad). Ver backend/.env.example.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
CARPETA_BACKEND = RAIZ / "backend"

MODOS = ("prueba", "real")


def _leer_env(ruta: Path) -> dict[str, str]:
    """Lee un archivo KEY=VALOR sencillo (ignora líneas vacías y comentarios)."""
    datos: dict[str, str] = {}
    if not ruta.is_file():
        return datos
    for linea in ruta.read_text(encoding="utf-8").splitlines():
        linea = linea.strip()
        if not linea or linea.startswith("#") or "=" not in linea:
            continue
        clave, valor = linea.split("=", 1)
        valor = valor.strip()
        if len(valor) >= 2 and valor[0] == valor[-1] and valor[0] in "\"'":
            valor = valor[1:-1]
        datos[clave.strip()] = valor
    return datos


def _ruta(valor: str, por_defecto: Path) -> Path:
    if not valor:
        return por_defecto
    ruta = Path(valor).expanduser()
    return ruta if ruta.is_absolute() else (RAIZ / ruta)


def _entero(valor: str | None, por_defecto: int, minimo: int, maximo: int, nombre: str) -> int:
    if valor in (None, ""):
        return por_defecto
    try:
        numero = int(valor)
    except ValueError as exc:
        raise ValueError(f"{nombre} debe ser un número entero (recibido: {valor!r})") from exc
    if not minimo <= numero <= maximo:
        raise ValueError(f"{nombre} debe estar entre {minimo} y {maximo} (recibido: {numero})")
    return numero


def _decimal(valor: str | None, por_defecto: float, minimo: float, maximo: float, nombre: str) -> float:
    if valor in (None, ""):
        return por_defecto
    try:
        numero = float(valor)
    except ValueError as exc:
        raise ValueError(f"{nombre} debe ser un número (recibido: {valor!r})") from exc
    if not minimo <= numero <= maximo:
        raise ValueError(f"{nombre} debe estar entre {minimo} y {maximo} (recibido: {numero})")
    return numero


@dataclass
class Ajustes:
    # "prueba": imágenes de ejemplo sin GPU (para desarrollar). "real": Stable Diffusion + LoRA C.
    modo: str = "prueba"
    # Modelo base y UNet de Diffusion-DPO: identificadores de Hugging Face o carpetas locales.
    modelo_base: str = "stable-diffusion-v1-5/stable-diffusion-v1-5"
    unet_dpo: str = "mhdang/dpo-sd1.5-text2image-v1"
    # Carpeta del adaptador LoRA C (la carpeta "mejor/" del notebook 07).
    lora: str = ""
    dispositivo: str = "auto"
    nombre_modelo: str = "MotifLoRA-Sikka-C"
    pasos: int = 30
    ancho: int = 512
    alto: int = 512
    negativo: str = ""
    # Estilo que ve la empresa -> guidance scale (CFG). Solo "equilibrado" (7.5) está validado.
    cfg_fiel: float = 10.0
    cfg_equilibrado: float = 7.5
    cfg_creativo: float = 5.0
    carpeta_datos: Path = field(default_factory=lambda: CARPETA_BACKEND / "datos")
    carpeta_referencias: Path = field(default_factory=lambda: CARPETA_BACKEND / "referencias")
    carpeta_frontend: Path = field(default_factory=lambda: RAIZ / "frontend")
    archivo_categorias: Path = field(default_factory=lambda: CARPETA_BACKEND / "categorias.json")
    max_imagenes: int = 300
    max_por_minuto: int = 60
    clave: str = ""
    origenes: list[str] = field(default_factory=list)
    retraso_prueba: float = 1.5

    def cfg_de(self, estilo: str) -> float:
        return {"fiel": self.cfg_fiel, "equilibrado": self.cfg_equilibrado, "creativo": self.cfg_creativo}[estilo]


def cargar_ajustes(archivo_env: Path | None = None, entorno: dict[str, str] | None = None) -> Ajustes:
    valores = _leer_env(archivo_env if archivo_env is not None else CARPETA_BACKEND / ".env")
    fuente = os.environ if entorno is None else entorno
    valores.update({k: v for k, v in fuente.items() if k.startswith("KANTU_")})
    v = valores.get

    modo = (v("KANTU_MODO") or "prueba").strip().lower()
    if modo not in MODOS:
        raise ValueError(f"KANTU_MODO debe ser 'prueba' o 'real' (recibido: {modo!r})")
    base = Ajustes()
    ajustes = Ajustes(
        modo=modo,
        modelo_base=v("KANTU_MODELO_BASE") or base.modelo_base,
        unet_dpo=v("KANTU_UNET_DPO", base.unet_dpo),
        lora=v("KANTU_LORA") or "",
        dispositivo=(v("KANTU_DISPOSITIVO") or "auto").strip().lower(),
        nombre_modelo=v("KANTU_NOMBRE_MODELO") or base.nombre_modelo,
        pasos=_entero(v("KANTU_PASOS"), base.pasos, 5, 100, "KANTU_PASOS"),
        ancho=_entero(v("KANTU_ANCHO"), base.ancho, 256, 1024, "KANTU_ANCHO"),
        alto=_entero(v("KANTU_ALTO"), base.alto, 256, 1024, "KANTU_ALTO"),
        negativo=v("KANTU_NEGATIVO") or "",
        cfg_fiel=_decimal(v("KANTU_CFG_FIEL"), base.cfg_fiel, 1, 20, "KANTU_CFG_FIEL"),
        cfg_equilibrado=_decimal(v("KANTU_CFG_EQUILIBRADO"), base.cfg_equilibrado, 1, 20, "KANTU_CFG_EQUILIBRADO"),
        cfg_creativo=_decimal(v("KANTU_CFG_CREATIVO"), base.cfg_creativo, 1, 20, "KANTU_CFG_CREATIVO"),
        carpeta_datos=_ruta(v("KANTU_CARPETA_DATOS") or "", base.carpeta_datos),
        carpeta_referencias=_ruta(v("KANTU_CARPETA_REFERENCIAS") or "", base.carpeta_referencias),
        carpeta_frontend=_ruta(v("KANTU_CARPETA_FRONTEND") or "", base.carpeta_frontend),
        archivo_categorias=_ruta(v("KANTU_CATEGORIAS") or "", base.archivo_categorias),
        max_imagenes=_entero(v("KANTU_MAX_IMAGENES"), base.max_imagenes, 10, 100000, "KANTU_MAX_IMAGENES"),
        max_por_minuto=_entero(v("KANTU_MAX_POR_MINUTO"), base.max_por_minuto, 1, 10000, "KANTU_MAX_POR_MINUTO"),
        clave=v("KANTU_CLAVE") or "",
        origenes=[o.strip() for o in (v("KANTU_ORIGENES") or "").split(",") if o.strip()],
        retraso_prueba=_decimal(v("KANTU_RETRASO_PRUEBA"), base.retraso_prueba, 0, 30, "KANTU_RETRASO_PRUEBA"),
    )
    if ajustes.clave and len(ajustes.clave) < 8:
        raise ValueError("KANTU_CLAVE debe tener al menos 8 caracteres.")
    if ajustes.modo == "real" and not ajustes.lora:
        raise ValueError("En modo real hay que indicar KANTU_LORA (carpeta del adaptador LoRA C).")
    return ajustes
