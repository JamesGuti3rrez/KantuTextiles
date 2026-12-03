"""API de Kantu Textiles (FastAPI).

Arranque (desde la carpeta del repo, solo en este equipo):
    python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000

Contrato v1 (ver docs/INTEGRACION_MODELO.md):
  GET    /api/v1/salud                     estado del generador (cargando | listo | error)
  GET    /api/v1/modelo                    modelo activo, capacidades, valores validados y rangos
  GET    /api/v1/categorias                las 7 categorías (sin prompts) con sus modalidades y plantillas
  GET    /api/v1/plantillas[?categoria=]   plantillas íntegras de la generación guiada
  GET    /api/v1/plantillas/{id}.png       imagen de una plantilla
  POST   /api/v1/generaciones/libre        genera UNA imagen desde texto
  POST   /api/v1/generaciones/guiada       genera UNA imagen desde una plantilla (img2img)
  GET    /api/v1/generaciones/{id}         metadatos de una imagen (solo su propietario)
  GET/POST/DELETE /api/v1/disenos[/{id}]   Mis diseños (solo los del propietario)
  /api/health, /api/generate, /api/designs…  rutas anteriores, obsoletas, por compatibilidad
  /                                        la web (carpeta frontend/)
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .almacen import Almacen
from .api import legado, v1
from .catalogo import Catalogo
from .config import Ajustes, cargar_ajustes, validar
from .modelos.base import GeneracionFallida, Motor, MotorNoDisponible
from .modelos.registro import crear_motor
from .plantillas import Plantillas
from .seguridad import Seguridad
from .servicios.generacion import Ocupado, ServicioGeneracion, SolicitudInvalida

log = logging.getLogger("kantu")
ERROR_GENERICO = "No se pudo crear la imagen. Inténtalo de nuevo."


def create_app(ajustes: Ajustes | None = None, motor: Motor | None = None) -> FastAPI:
    ajustes = ajustes or cargar_ajustes()
    validar(ajustes)
    catalogo = Catalogo(ajustes.archivo_categorias, ajustes.carpeta_referencias)
    plantillas = Plantillas(ajustes.plantillas, ajustes.manifiesto_plantillas)
    almacen = Almacen(ajustes.carpeta_datos, ajustes.max_imagenes, local=ajustes.entorno == "local")
    motor = motor or crear_motor(ajustes)
    servicio = ServicioGeneracion(ajustes, catalogo, plantillas, motor, almacen)
    estado = SimpleNamespace(ajustes=ajustes, catalogo=catalogo, plantillas=plantillas, almacen=almacen,
                             servicio=servicio, seguridad=Seguridad(ajustes))

    @asynccontextmanager
    async def ciclo_de_vida(_: FastAPI):
        if ajustes.modo == "prueba":
            log.warning("MODO PRUEBA: imágenes de ejemplo sin modelo. Para el modelo real: KANTU_MODO=real en backend/.env")
        # El motor de prueba carga al instante; el real, en segundo plano (la web muestra "Preparando el generador…")
        motor.iniciar(catalogo.prompts(), en_segundo_plano=motor.tipo != "prueba")
        log.info("Kantu Textiles · modo %s · entorno %s · modelo %s", ajustes.modo, ajustes.entorno, motor.espec.id)
        yield

    app = FastAPI(title="Kantu Textiles · Generador de motivos", version="2.0.0", lifespan=ciclo_de_vida,
                  docs_url="/api/docs", redoc_url=None, openapi_url="/api/openapi.json")
    app.state.kantu = estado

    if ajustes.origenes:
        # CORS solo decide qué páginas pueden LEER las respuestas desde un navegador: no autentica.
        app.add_middleware(CORSMiddleware, allow_origins=ajustes.origenes, allow_methods=["GET", "POST", "DELETE"],
                           allow_headers=["Content-Type", "X-Kantu-Clave", "X-Kantu-Usuario"],
                           expose_headers=["Retry-After"])

    @app.middleware("http")
    async def cabeceras(request: Request, call_next):
        respuesta = await call_next(request)
        ruta = request.url.path
        if ruta.startswith(("/generadas/", "/referencias/")) or (ruta.startswith("/api/v1/plantillas/") and ruta.endswith(".png")):
            respuesta.headers.setdefault("Cache-Control", "public, max-age=86400")
        else:
            # La web y la API siempre frescas (evita mezclar versiones viejas en caché)
            respuesta.headers["Cache-Control"] = "no-store"
        respuesta.headers.setdefault("X-Content-Type-Options", "nosniff")
        return respuesta

    @app.exception_handler(RequestValidationError)
    async def solicitud_invalida(_: Request, exc: RequestValidationError):
        campos = sorted({str(e["loc"][-1]) for e in exc.errors() if e.get("loc")})
        return JSONResponse(status_code=422, content={"detail": "Solicitud inválida", "codigo": "solicitud_invalida",
                                                      "campos": campos})

    @app.exception_handler(SolicitudInvalida)
    async def invalida(_: Request, exc: SolicitudInvalida):
        return JSONResponse(status_code=422, content={"detail": exc.detalle, "codigo": exc.codigo, "campos": exc.campos})

    @app.exception_handler(Ocupado)
    async def ocupado(_: Request, exc: Ocupado):
        return JSONResponse(status_code=503, headers={"Retry-After": str(exc.reintentar_s)},
                            content={"detail": str(exc), "codigo": "ocupado"})

    @app.exception_handler(MotorNoDisponible)
    async def no_disponible(_: Request, exc: MotorNoDisponible):
        codigo = "cargando" if motor.estado == "cargando" else "no_disponible"
        return JSONResponse(status_code=503, content={"detail": str(exc), "codigo": codigo})

    @app.exception_handler(GeneracionFallida)
    async def fallida(_: Request, exc: GeneracionFallida):
        log.error("Generación fallida: %s", exc)
        return JSONResponse(status_code=500, content={"detail": ERROR_GENERICO, "codigo": "generacion_fallida"})

    @app.exception_handler(Exception)
    async def inesperado(_: Request, exc: Exception):  # nunca exponer detalles internos (rutas, pesos…)
        log.exception("Error inesperado: %s", exc)
        return JSONResponse(status_code=500, content={"detail": ERROR_GENERICO, "codigo": "error_interno"})

    app.include_router(v1.crear_router(estado))
    app.include_router(legado.crear_router(estado))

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


logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
app = create_app()
