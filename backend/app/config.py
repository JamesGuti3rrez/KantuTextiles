"""Ajustes del backend.

Se leen de variables de entorno con prefijo KANTU_ y, si existe, del archivo backend/.env
(las variables de entorno tienen prioridad). Ver backend/.env.example.

Las rutas locales (pesos, plantillas, datos) solo se configuran aquí, nunca en el código del
motor ni en el frontend: así el mismo backend sirve en WSL y, más adelante, en otra máquina con GPU.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
CARPETA_BACKEND = RAIZ / "backend"

MODOS = ("prueba", "real")
ENTORNOS = ("local", "produccion")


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


def _ruta(valor: str, por_defecto: Path | None) -> Path | None:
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
    # "prueba": motor de ejemplo sin GPU (solo para desarrollar la web y para los tests).
    # "real": el motor del modelo activo del registro (backend/modelos.json).
    modo: str = "prueba"
    # "local": desarrollo en el propio equipo. "produccion": exige clave y CORS restringido.
    entorno: str = "local"
    modelo_activo: str = "c_v3"
    archivo_modelos: Path = field(default_factory=lambda: CARPETA_BACKEND / "modelos.json")
    # Variables que se pueden usar como ${NOMBRE} en modelos.json (rutas de pesos fuera del repo)
    raiz_modelos: str = ""
    hf_home: str = ""          # caché local de Hugging Face (sin descargas: HF_HUB_OFFLINE=1)
    dispositivo: str = "cuda"
    # Plantillas de la generación guiada (carpeta con los PNG; el manifiesto con los sha256 al lado)
    plantillas: Path | None = None
    manifiesto_plantillas: Path | None = None
    carpeta_datos: Path = field(default_factory=lambda: CARPETA_BACKEND / "datos")
    carpeta_referencias: Path = field(default_factory=lambda: CARPETA_BACKEND / "referencias")
    carpeta_frontend: Path = field(default_factory=lambda: RAIZ / "frontend")
    archivo_categorias: Path = field(default_factory=lambda: CARPETA_BACKEND / "categorias.json")
    max_imagenes: int = 300
    max_por_minuto: int = 60
    # Concurrencia de la GPU: 1 imagen a la vez; como mucho max_en_espera peticiones esperando su turno
    max_en_espera: int = 2
    espera_max_s: float = 60.0
    clave: str = ""
    origenes: list[str] = field(default_factory=list)
    retraso_prueba: float = 1.5

    def variables(self) -> dict[str, str]:
        """Valores disponibles para ${...} en modelos.json."""
        return {"KANTU_RAIZ_MODELOS": self.raiz_modelos, "KANTU_HF_HOME": self.hf_home}


def cargar_ajustes(archivo_env: Path | None = None, entorno: dict[str, str] | None = None) -> Ajustes:
    valores = _leer_env(archivo_env if archivo_env is not None else CARPETA_BACKEND / ".env")
    fuente = os.environ if entorno is None else entorno
    valores.update({k: v for k, v in fuente.items() if k.startswith("KANTU_")})
    v = valores.get

    modo = (v("KANTU_MODO") or "prueba").strip().lower()
    if modo not in MODOS:
        raise ValueError(f"KANTU_MODO debe ser 'prueba' o 'real' (recibido: {modo!r})")
    tipo_entorno = (v("KANTU_ENTORNO") or "local").strip().lower()
    if tipo_entorno not in ENTORNOS:
        raise ValueError(f"KANTU_ENTORNO debe ser 'local' o 'produccion' (recibido: {tipo_entorno!r})")
    base = Ajustes()
    ajustes = Ajustes(
        modo=modo,
        entorno=tipo_entorno,
        modelo_activo=(v("KANTU_MODELO_ACTIVO") or base.modelo_activo).strip(),
        archivo_modelos=_ruta(v("KANTU_MODELOS") or "", base.archivo_modelos),
        raiz_modelos=v("KANTU_RAIZ_MODELOS") or "",
        hf_home=v("KANTU_HF_HOME") or "",
        dispositivo=(v("KANTU_DISPOSITIVO") or base.dispositivo).strip().lower(),
        plantillas=_ruta(v("KANTU_PLANTILLAS") or "", None),
        manifiesto_plantillas=_ruta(v("KANTU_PLANTILLAS_MANIFIESTO") or "", None),
        carpeta_datos=_ruta(v("KANTU_CARPETA_DATOS") or "", base.carpeta_datos),
        carpeta_referencias=_ruta(v("KANTU_CARPETA_REFERENCIAS") or "", base.carpeta_referencias),
        carpeta_frontend=_ruta(v("KANTU_CARPETA_FRONTEND") or "", base.carpeta_frontend),
        archivo_categorias=_ruta(v("KANTU_CATEGORIAS") or "", base.archivo_categorias),
        max_imagenes=_entero(v("KANTU_MAX_IMAGENES"), base.max_imagenes, 10, 100000, "KANTU_MAX_IMAGENES"),
        max_por_minuto=_entero(v("KANTU_MAX_POR_MINUTO"), base.max_por_minuto, 1, 10000, "KANTU_MAX_POR_MINUTO"),
        max_en_espera=_entero(v("KANTU_MAX_EN_ESPERA"), base.max_en_espera, 0, 50, "KANTU_MAX_EN_ESPERA"),
        espera_max_s=_decimal(v("KANTU_ESPERA_MAX_S"), base.espera_max_s, 1, 600, "KANTU_ESPERA_MAX_S"),
        clave=v("KANTU_CLAVE") or "",
        origenes=[o.strip().rstrip("/") for o in (v("KANTU_ORIGENES") or "").split(",") if o.strip()],
        retraso_prueba=_decimal(v("KANTU_RETRASO_PRUEBA"), base.retraso_prueba, 0, 30, "KANTU_RETRASO_PRUEBA"),
    )
    validar(ajustes)
    return ajustes


def validar(ajustes: Ajustes) -> None:
    """Comprobaciones que dependen de varios ajustes a la vez."""
    if ajustes.clave and len(ajustes.clave) < 8:
        raise ValueError("KANTU_CLAVE debe tener al menos 8 caracteres.")
    if "*" in ajustes.origenes:
        raise ValueError("KANTU_ORIGENES no admite '*': indica los dominios exactos de la web.")
    if ajustes.entorno == "produccion":
        if ajustes.modo != "real":
            raise ValueError("En producción KANTU_MODO debe ser 'real'.")
        if not ajustes.clave:
            raise ValueError("En producción hay que definir KANTU_CLAVE (y, antes de abrirlo al público, autenticación real).")
        if not ajustes.origenes or any(not o.startswith("https://") for o in ajustes.origenes):
            raise ValueError("En producción KANTU_ORIGENES debe listar los dominios HTTPS de la web (p. ej. el de Vercel).")
