"""Contrato v1 de la API (/api/v1). No depende de ningún modelo concreto: todo sale del servicio."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse

from ..almacen import publico
from .esquemas import PeticionGuardar, PeticionGuiada, PeticionLibre

MENSAJES = {"cargando": "El generador se está preparando.", "error": "El generador no está disponible."}


def salida(meta: dict) -> dict:
    """Generación tal como la ve la web (sin el propietario)."""
    return publico(meta)


def crear_router(app_state) -> APIRouter:
    s = app_state
    r = APIRouter(prefix="/api/v1", tags=["v1"])
    clave = Depends(s.seguridad.exigir_clave)

    @r.get("/salud")
    def salud():
        m = s.servicio.motor
        return {"estado": m.estado, "modo": s.ajustes.modo, "entorno": s.ajustes.entorno, "gpu": m.gpu,
                "modelo_activo": m.espec.id, "requiere_clave": bool(s.ajustes.clave), "mensaje": MENSAJES.get(m.estado),
                "plantillas": len(s.plantillas), "ocupacion": s.servicio.turnos.ocupacion}

    @r.get("/modelo")
    def modelo():
        e = s.servicio.espec
        return {**e.publico(), "capacidades": s.servicio.capacidades_activas(), "modo": s.ajustes.modo,
                "limites": {"max_en_espera": s.ajustes.max_en_espera, "espera_max_s": s.ajustes.espera_max_s,
                            "max_por_minuto": s.ajustes.max_por_minuto}}

    @r.get("/categorias")
    def categorias():
        return [{"id": c.id, "nombre": c.nombre, "descripcion": c.descripcion, "tipo": c.tipo,
                 "fotos": s.catalogo.fotos(c.id), "modalidades": s.servicio.modalidades(c.id),
                 "plantillas": [p.id for p in s.plantillas.listar(c.id)] if s.servicio.guiada_disponible() else []}
                for c in s.catalogo]

    @r.get("/plantillas")
    def plantillas(categoria: str | None = None):
        if not s.servicio.guiada_disponible():
            return []
        return [p.publico() for p in s.plantillas.listar(categoria)]

    @r.get("/plantillas/{nombre}", include_in_schema=False)
    def plantilla_png(nombre: str):
        p = s.plantillas.obtener(nombre[:-4]) if nombre.endswith(".png") else None
        if p is None:
            raise HTTPException(status_code=404, detail="No encontrada.")
        return FileResponse(p.archivo, media_type="image/png")

    @r.post("/generaciones/libre", status_code=201, dependencies=[clave])
    def generar_libre(datos: PeticionLibre, request: Request):
        propietario = s.seguridad.propietario(request)
        s.seguridad.contar_solicitud(request)
        return salida(s.servicio.generar("libre", datos.model_dump(), propietario))

    @r.post("/generaciones/guiada", status_code=201, dependencies=[clave])
    def generar_guiada(datos: PeticionGuiada, request: Request):
        propietario = s.seguridad.propietario(request)
        s.seguridad.contar_solicitud(request)
        return salida(s.servicio.generar("guiada", datos.model_dump(), propietario))

    @r.get("/generaciones/{id_}", dependencies=[clave])
    def obtener_generacion(id_: str, request: Request):
        meta = s.almacen.meta_visible(id_, s.seguridad.propietario(request)) if s.almacen.id_valido(id_) else None
        if meta is None:
            raise HTTPException(status_code=404, detail="No se encontró esa imagen.")
        return salida(meta)

    @r.get("/disenos", dependencies=[clave])
    def listar_disenos(request: Request):
        return [salida(d) for d in s.almacen.listar_disenos(s.seguridad.propietario(request))]

    @r.post("/disenos", status_code=201, dependencies=[clave])
    def guardar_diseno(datos: PeticionGuardar, request: Request):
        if not s.almacen.id_valido(datos.id):
            raise HTTPException(status_code=422, detail="Solicitud inválida")
        diseno = s.almacen.guardar_diseno(datos.id, s.seguridad.propietario(request))
        if diseno is None:
            raise HTTPException(status_code=404, detail="Esa imagen ya no está disponible.")
        return salida(diseno)

    @r.delete("/disenos/{id_}", status_code=204, dependencies=[clave])
    def eliminar_diseno(id_: str, request: Request):
        if not s.almacen.id_valido(id_) or not s.almacen.eliminar_diseno(id_, s.seguridad.propietario(request)):
            raise HTTPException(status_code=404, detail="No se encontró ese diseño.")

    return r
