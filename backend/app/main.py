"""API de Kantu Textiles.

Arranque:  python -m uvicorn backend.app.main:app --port 8000   (desde la carpeta del repo)

Rutas:
  GET    /api/health        estado del generador (cargando | listo | error)
  GET    /api/categories    las 7 categorías (sin prompts)
  GET    /api/models        configuración de inferencia activa
  POST   /api/generate      genera UNA imagen 512x512 y devuelve su URL y parámetros
  GET    /api/designs       Mis diseños
  POST   /api/designs       guarda una imagen generada en Mis diseños
  DELETE /api/designs/{id}  la quita de Mis diseños
  /                         la web (carpeta frontend/)
"""
from __future__ import annotations

import logging
import secrets
import threading
import time
from collections import deque
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from .almacen import Almacen
from .catalogo import Catalogo
from .config import Ajustes, cargar_ajustes
from .generador import GeneracionFallida, Generador, GeneradorNoDisponible, Peticion, crear_generador

log = logging.getLogger("kantu")
SEMILLA_MAX = 2**32 - 1


class PeticionGenerar(BaseModel):
    model_config = ConfigDict(extra="forbid")
    category: str = Field(min_length=1, max_length=64)
    style: Literal["fiel", "equilibrado", "creativo"] = "equilibrado"
    seed: int | None = Field(default=None, ge=0, le=SEMILLA_MAX)
    # Opcionales para uso técnico (la web de la empresa no los envía)
    steps: int | None = Field(default=None, ge=10, le=60)
    guidance_scale: float | None = Field(default=None, ge=1, le=15)


class PeticionGuardar(BaseModel):
    model_config = ConfigDict(extra="forbid")
    image_id: str = Field(min_length=32, max_length=32)


class VentanaPorIp:
    """Cuenta eventos por dirección IP dentro de una ventana deslizante de 'segundos'."""

    def __init__(self, maximo: int, segundos: float):
        self.maximo = maximo
        self.segundos = segundos
        self._marcas: dict[str, deque] = {}
        self._lock = threading.Lock()

    def _vigentes(self, cliente: str, ahora: float) -> deque | None:
        marcas = self._marcas.get(cliente)
        if marcas is None:
            return None
        while marcas and ahora - marcas[0] > self.segundos:
            marcas.popleft()
        if not marcas:
            del self._marcas[cliente]  # no acumular IPs que ya no se usan
            return None
        return marcas

    def lleno(self, cliente: str) -> bool:
        with self._lock:
            marcas = self._vigentes(cliente, time.monotonic())
            return marcas is not None and len(marcas) >= self.maximo

    def registrar(self, cliente: str) -> None:
        with self._lock:
            ahora = time.monotonic()
            self._vigentes(cliente, ahora)
            self._marcas.setdefault(cliente, deque()).append(ahora)

    def limpiar(self, cliente: str) -> None:
        with self._lock:
            self._marcas.pop(cliente, None)

    def permitir(self, cliente: str) -> bool:
        """Registra el evento si hay cupo; devuelve False si ya se alcanzó el máximo."""
        with self._lock:
            ahora = time.monotonic()
            marcas = self._vigentes(cliente, ahora)
            if marcas is not None and len(marcas) >= self.maximo:
                return False
            self._marcas.setdefault(cliente, deque()).append(ahora)
            return True


PROXIES_LOCALES = {"127.0.0.1", "::1"}
MAX_CLAVES_FALLIDAS = 10      # intentos con clave incorrecta…
VENTANA_CLAVES = 600          # …por IP cada 10 minutos


def _ip(request: Request) -> str:
    directa = request.client.host if request.client else "desconocido"
    # Solo se confía en el encabezado de Cloudflare si la conexión viene del propio equipo
    # (cloudflared corre en la misma máquina); si no, cualquiera podría falsificarlo.
    if directa in PROXIES_LOCALES:
        return request.headers.get("cf-connecting-ip") or directa
    return directa


def create_app(ajustes: Ajustes | None = None, generador: Generador | None = None) -> FastAPI:
    ajustes = ajustes or cargar_ajustes()
    catalogo = Catalogo(ajustes.archivo_categorias, ajustes.carpeta_referencias)
    almacen = Almacen(ajustes.carpeta_datos, ajustes.max_imagenes)
    generador = generador or crear_generador(ajustes)
    limite = VentanaPorIp(ajustes.max_por_minuto, 60)
    claves_fallidas = VentanaPorIp(MAX_CLAVES_FALLIDAS, VENTANA_CLAVES)

    @asynccontextmanager
    async def ciclo_de_vida(_: FastAPI):
        if ajustes.modo == "real" and catalogo.provisionales():
            log.warning("Prompts provisionales (reemplazar en categorias.json): %s", ", ".join(catalogo.provisionales()))
        generador.iniciar()
        log.info("Kantu Textiles en modo %s", ajustes.modo)
        yield

    app = FastAPI(title="Kantu Textiles · Generador de motivos", version="1.0.0", lifespan=ciclo_de_vida,
                  docs_url="/api/docs", redoc_url=None, openapi_url="/api/openapi.json")
    app.state.ajustes, app.state.catalogo, app.state.almacen, app.state.generador = ajustes, catalogo, almacen, generador

    if ajustes.origenes:
        app.add_middleware(CORSMiddleware, allow_origins=ajustes.origenes, allow_methods=["GET", "POST", "DELETE"],
                           allow_headers=["Content-Type", "X-Kantu-Clave"])

    @app.middleware("http")
    async def sin_cache(request: Request, call_next):
        respuesta = await call_next(request)
        ruta = request.url.path
        if ruta.startswith("/generadas/") or ruta.startswith("/referencias/"):
            respuesta.headers.setdefault("Cache-Control", "public, max-age=86400")
        else:
            # La web y la API siempre frescas (evita mezclar versiones viejas en caché)
            respuesta.headers["Cache-Control"] = "no-store"
        return respuesta

    @app.exception_handler(RequestValidationError)
    async def solicitud_invalida(_: Request, exc: RequestValidationError):
        campos = sorted({str(e["loc"][-1]) for e in exc.errors() if e.get("loc")})
        return JSONResponse(status_code=422, content={"detail": "Solicitud inválida", "campos": campos})

    def exigir_clave(request: Request) -> None:
        if not ajustes.clave:
            return
        ip = _ip(request)
        if claves_fallidas.lleno(ip):
            raise HTTPException(status_code=429, detail="Demasiados intentos con una clave incorrecta. Espera unos minutos.")
        if not secrets.compare_digest(request.headers.get("x-kantu-clave", ""), ajustes.clave):
            claves_fallidas.registrar(ip)
            raise HTTPException(status_code=401, detail="Se necesita la clave de acceso.")
        claves_fallidas.limpiar(ip)  # un acierto borra los errores previos (p. ej. un typo)

    @app.get("/api/health")
    def salud():
        mensajes = {"cargando": "El generador se está preparando.", "error": "El generador no está disponible."}
        return {"estado": generador.estado, "modo": ajustes.modo, "gpu": generador.gpu,
                "requiere_clave": bool(ajustes.clave), "mensaje": mensajes.get(generador.estado)}

    @app.get("/api/categories")
    def categorias():
        return [{"id": c.id, "nombre": c.nombre, "descripcion": c.descripcion, "tipo": c.tipo, "fotos": catalogo.fotos(c.id)}
                for c in catalogo]

    @app.get("/api/models")
    def modelos():
        return {"modelo": ajustes.nombre_modelo, "modo": ajustes.modo, "pasos": ajustes.pasos,
                "ancho": ajustes.ancho, "alto": ajustes.alto,
                "estilos": {e: ajustes.cfg_de(e) for e in ("fiel", "equilibrado", "creativo")}}

    @app.post("/api/generate", dependencies=[Depends(exigir_clave)])
    def generar(datos: PeticionGenerar, request: Request):
        categoria = catalogo.obtener(datos.category)
        if categoria is None:
            raise HTTPException(status_code=422, detail="Categoría desconocida.")
        if not limite.permitir(_ip(request)):
            raise HTTPException(status_code=429, detail="Demasiadas solicitudes seguidas. Espera un momento.")
        semilla = datos.seed if datos.seed is not None else secrets.randbelow(SEMILLA_MAX + 1)
        pasos = datos.steps or ajustes.pasos
        cfg = datos.guidance_scale if datos.guidance_scale is not None else ajustes.cfg_de(datos.style)
        peticion = Peticion(prompt=categoria.prompt, negativo=ajustes.negativo, semilla=semilla, pasos=pasos,
                            cfg=cfg, ancho=ajustes.ancho, alto=ajustes.alto)
        inicio = time.perf_counter()
        try:
            imagen = generador.generar(peticion)
        except GeneradorNoDisponible as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        except GeneracionFallida as exc:
            raise HTTPException(status_code=500, detail="No se pudo crear la imagen. Inténtalo de nuevo.") from exc
        except Exception as exc:  # noqa: BLE001 - nunca exponer detalles internos en la respuesta
            log.exception("Error al generar")
            raise HTTPException(status_code=500, detail="No se pudo crear la imagen. Inténtalo de nuevo.") from exc
        duracion = round((time.perf_counter() - inicio) * 1000)
        meta = almacen.guardar_imagen(imagen, {
            "category": categoria.id, "category_name": categoria.nombre, "style": datos.style,
            "prompt": peticion.prompt, "negative_prompt": peticion.negativo, "seed": semilla, "steps": pasos,
            "guidance_scale": cfg, "width": imagen.width, "height": imagen.height, "model": ajustes.nombre_modelo,
            "mode": ajustes.modo, "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "duration_ms": duracion,
        })
        log.info("Imagen %s · %s · semilla %s · %d ms", meta["id"][:8], categoria.id, semilla, duracion)
        return _publico(meta)

    @app.get("/api/designs", dependencies=[Depends(exigir_clave)])
    def listar_disenos():
        return [_publico(d) for d in almacen.listar_disenos()]

    @app.post("/api/designs", status_code=201, dependencies=[Depends(exigir_clave)])
    def guardar_diseno(datos: PeticionGuardar):
        if not almacen.id_valido(datos.image_id):
            raise HTTPException(status_code=422, detail="Solicitud inválida")
        diseno = almacen.guardar_diseno(datos.image_id)
        if diseno is None:
            raise HTTPException(status_code=404, detail="Esa imagen ya no está disponible.")
        return _publico(diseno)

    @app.delete("/api/designs/{id_}", status_code=204, dependencies=[Depends(exigir_clave)])
    def eliminar_diseno(id_: str):
        if not almacen.id_valido(id_) or not almacen.eliminar_diseno(id_):
            raise HTTPException(status_code=404, detail="No se encontró ese diseño.")

    # Solo se publican las imágenes PNG; el registro y los metadatos (.json) quedan privados en el servidor
    @app.get("/generadas/{carpeta}/{nombre}", include_in_schema=False)
    def imagen(carpeta: Literal["imagenes", "guardadas"], nombre: str):
        if not nombre.endswith(".png") or not almacen.id_valido(nombre[:-4]):
            raise HTTPException(status_code=404, detail="No encontrada.")
        ruta = (almacen.imagenes if carpeta == "imagenes" else almacen.guardadas) / nombre
        if not ruta.is_file():
            raise HTTPException(status_code=404, detail="No encontrada.")
        return FileResponse(ruta, media_type="image/png")

    ajustes.carpeta_referencias.mkdir(parents=True, exist_ok=True)
    app.mount("/referencias", StaticFiles(directory=ajustes.carpeta_referencias), name="referencias")
    if ajustes.carpeta_frontend.is_dir():
        app.mount("/", StaticFiles(directory=ajustes.carpeta_frontend, html=True), name="web")
    return app


# Campos que viajan al navegador (el prompt y los ajustes técnicos quedan solo en el registro del servidor)
CAMPOS_PUBLICOS = ("id", "category", "category_name", "style", "seed", "width", "height", "model", "image_url", "created_at")


def _publico(meta: dict) -> dict:
    return {k: meta[k] for k in CAMPOS_PUBLICOS if k in meta}


logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
app = create_app()
