"""Rutas anteriores (/api/health, /api/generate, /api/designs…), mantenidas temporalmente por compatibilidad.

Obsoletas: la web usa /api/v1. Por debajo usan el mismo servicio (generación libre con el modelo activo).
El antiguo «Estilo» se traduce a CFG como antes (fiel 10 · equilibrado 7,5 · creativo 5); solo 7,5 está validado.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request

from .esquemas import PeticionGenerarLegado, PeticionGuardarLegado

CFG_ESTILO = {"fiel": 10.0, "equilibrado": 7.5, "creativo": 5.0}
MENSAJES = {"cargando": "El generador se está preparando.", "error": "El generador no está disponible."}


def salida(meta: dict) -> dict:
    return {"id": meta.get("id"), "category": meta.get("categoria"), "category_name": meta.get("categoria_nombre"),
            "style": meta.get("estilo") or "equilibrado", "seed": meta.get("semilla"), "width": meta.get("ancho"),
            "height": meta.get("alto"), "model": (meta.get("modelo") or {}).get("nombre"),
            "image_url": meta.get("url_imagen"), "created_at": meta.get("creado")}


def crear_router(app_state) -> APIRouter:
    s = app_state
    r = APIRouter(prefix="/api", tags=["obsoleto"], deprecated=True)
    clave = Depends(s.seguridad.exigir_clave)

    @r.get("/health")
    def salud():
        m = s.servicio.motor
        return {"estado": m.estado, "modo": s.ajustes.modo, "gpu": m.gpu,
                "requiere_clave": bool(s.ajustes.clave), "mensaje": MENSAJES.get(m.estado)}

    @r.get("/categories")
    def categorias():
        return [{"id": c.id, "nombre": c.nombre, "descripcion": c.descripcion, "tipo": c.tipo, "fotos": s.catalogo.fotos(c.id)}
                for c in s.catalogo]

    @r.get("/models")
    def modelos():
        e = s.servicio.espec
        lado = int(e.validado.get("resolucion", 512))
        return {"modelo": e.nombre, "modo": s.ajustes.modo, "pasos": int(e.validado["pasos"]), "ancho": lado, "alto": lado,
                "estilos": dict(CFG_ESTILO)}

    @r.post("/generate", dependencies=[clave])
    def generar(datos: PeticionGenerarLegado, request: Request):
        if s.catalogo.obtener(datos.category) is None:
            raise HTTPException(status_code=422, detail="Categoría desconocida.")
        propietario = s.seguridad.propietario(request)
        s.seguridad.contar_solicitud(request)
        cfg = datos.guidance_scale if datos.guidance_scale is not None else CFG_ESTILO[datos.style]
        meta = s.servicio.generar("libre", {"categoria": datos.category, "semilla": datos.seed, "pasos": datos.steps,
                                            "cfg": cfg}, propietario, extra_meta={"estilo": datos.style})
        return salida(meta)

    @r.get("/designs", dependencies=[clave])
    def listar_disenos(request: Request):
        return [salida(d) for d in s.almacen.listar_disenos(s.seguridad.propietario(request))]

    @r.post("/designs", status_code=201, dependencies=[clave])
    def guardar_diseno(datos: PeticionGuardarLegado, request: Request):
        if not s.almacen.id_valido(datos.image_id):
            raise HTTPException(status_code=422, detail="Solicitud inválida")
        diseno = s.almacen.guardar_diseno(datos.image_id, s.seguridad.propietario(request))
        if diseno is None:
            raise HTTPException(status_code=404, detail="Esa imagen ya no está disponible.")
        return salida(diseno)

    @r.delete("/designs/{id_}", status_code=204, dependencies=[clave])
    def eliminar_diseno(id_: str, request: Request):
        if not s.almacen.id_valido(id_) or not s.almacen.eliminar_diseno(id_, s.seguridad.propietario(request)):
            raise HTTPException(status_code=404, detail="No se encontró ese diseño.")

    return r
