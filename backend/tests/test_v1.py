"""Contrato /api/v1 con el motor de prueba (sin GPU)."""
import hashlib
import json
import threading
import time
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from backend.app.main import create_app
from backend.app.modelos.base import GeneracionFallida
from backend.app.modelos.prueba import MotorPrueba
from backend.app.plantillas import Plantillas
from backend.app.servicios.generacion import Ocupado, TurnosGPU

A = {"X-Kantu-Usuario": "aaaaaaaa-1111-2222-3333-444444444444"}
B = {"X-Kantu-Usuario": "bbbbbbbb-1111-2222-3333-444444444444"}
GEOMETRICAS = {"medeng_laa_waler", "medeng_talin", "medeng_turan_rua", "sese_weor"}


def libre(c, headers=None, **datos):
    return c.post("/api/v1/generaciones/libre", json={"categoria": "ruha", **datos}, headers=headers or {})


def guiada(c, headers=None, **datos):
    return c.post("/api/v1/generaciones/guiada",
                  json={"categoria": "medeng_talin", "plantilla": "medeng_talin_A", **datos}, headers=headers or {})


# --- estado, modelo, catálogo ---
def test_salud(cliente):
    d = cliente.get("/api/v1/salud").json()
    assert d["estado"] == "listo" and d["modo"] == "prueba" and d["modelo_activo"] == "c_v3" and d["plantillas"] == 3


def test_modelo_describe_valores_validados_sin_rutas(cliente):
    r = cliente.get("/api/v1/modelo")
    d = r.json()
    assert d["id"] == "c_v3" and d["capacidades"] == ["libre", "guiada"]
    assert d["validado"]["pasos"] == 30 and d["validado"]["cfg"] == 7.5 and d["validado"]["strength"] == 0.8
    assert d["rangos"]["strength"] == [0.25, 0.95] and d["limites"]["max_en_espera"] == 2
    assert "/home" not in r.text and "KANTU_RAIZ" not in r.text and "lora" not in d


def test_categorias_con_modalidades_y_plantillas(cliente):
    cats = {c["id"]: c for c in cliente.get("/api/v1/categorias").json()}
    assert len(cats) == 7 and "prompt" not in cats["ruha"]
    assert cats["ruha"]["modalidades"] == ["libre"] and cats["ruha"]["plantillas"] == []
    assert cats["medeng_talin"]["modalidades"] == ["libre", "guiada"]
    assert cats["medeng_talin"]["plantillas"] == ["medeng_talin_A", "medeng_talin_B"]
    assert cats["medeng_laa_waler"]["modalidades"] == ["libre"]  # sin plantillas validadas en esta prueba


def test_plantillas_y_su_imagen(cliente):
    todas = cliente.get("/api/v1/plantillas").json()
    assert [p["id"] for p in todas] == ["medeng_talin_A", "medeng_talin_B", "sese_weor_A"]
    talin = cliente.get("/api/v1/plantillas", params={"categoria": "medeng_talin"}).json()
    assert len(talin) == 2 and talin[0]["url"] == "/api/v1/plantillas/medeng_talin_A.png"
    assert "archivo" not in talin[0] and "/ruta/original" not in json.dumps(todas)
    r = cliente.get(talin[0]["url"])
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"
    for mala in ("/api/v1/plantillas/..%2F..%2Fetc%2Fpasswd", "/api/v1/plantillas/medeng_talin_Z.png",
                 "/api/v1/plantillas/medeng_talin_A.json", "/api/v1/plantillas/../tablas/plantillas.csv"):
        assert cliente.get(mala).status_code == 404, mala


# --- integridad de plantillas ---
def test_plantilla_alterada_o_ausente_se_descarta(ajustes):
    (ajustes.plantillas / "medeng_talin_B.png").write_bytes(b"alterada")
    (ajustes.plantillas / "sese_weor_A.png").unlink()
    p = Plantillas(ajustes.plantillas)
    assert [x.id for x in p.listar()] == ["medeng_talin_A"]
    assert any("sha256" in m for m in p.problemas) and any("falta" in m for m in p.problemas)


def test_sin_manifiesto_no_hay_plantillas(ajustes):
    (ajustes.plantillas.parent / "tablas" / "plantillas.csv").unlink()
    assert len(Plantillas(ajustes.plantillas)) == 0


def test_sin_plantillas_no_hay_modalidad_guiada(ajustes):
    ajustes.plantillas = None
    with TestClient(create_app(ajustes)) as c:
        assert c.get("/api/v1/modelo").json()["capacidades"] == ["libre"]
        assert c.get("/api/v1/plantillas").json() == []
        r = guiada(c)
        assert r.status_code == 422 and r.json()["codigo"] == "modalidad_no_disponible"


# --- generación libre ---
def test_libre_con_valores_validados(cliente):
    r = libre(cliente, semilla=1000)
    assert r.status_code == 201
    d = r.json()
    assert d["modalidad"] == "libre" and d["semilla"] == 1000 and d["pasos"] == 30 and d["cfg"] == 7.5
    assert d["strength"] is None and d["plantilla"] is None and d["parametros_validados"] is True
    assert d["modelo"]["id"] == "c_v3" and d["prompt"].startswith("a traditional Sikka ikat textile motif")
    assert d["ancho"] == d["alto"] == 512 and "propietario" not in d
    png = Image.open(BytesIO(cliente.get(d["url_imagen"]).content))
    incrustado = json.loads(png.text["kantu"])
    assert incrustado["semilla"] == 1000 and "propietario" not in incrustado


def test_libre_con_parametros_no_validados(cliente):
    d = libre(cliente, cfg=9, pasos=40).json()
    assert d["cfg"] == 9 and d["pasos"] == 40 and d["parametros_validados"] is False


@pytest.mark.parametrize("datos,campo", [({"pasos": 100}, "pasos"), ({"cfg": 20}, "cfg"), ({"pasos": 5}, "pasos")])
def test_libre_fuera_de_rango(cliente, datos, campo):
    r = libre(cliente, **datos)
    assert r.status_code == 422 and r.json()["codigo"] == "fuera_de_rango" and r.json()["campos"] == [campo]


@pytest.mark.parametrize("datos", [{"categoria": "no_existe"}, {"categoria": "ruha", "semilla": -1},
                                   {"categoria": "ruha", "extra": 1}, {"categoria": "ruha", "estilo": "fiel"}, {}])
def test_libre_solicitud_invalida(cliente, datos):
    r = cliente.post("/api/v1/generaciones/libre", json=datos)
    assert r.status_code == 422 and "detail" in r.json() and "codigo" in r.json()


# --- generación guiada ---
def test_guiada_con_strength_por_defecto(cliente):
    r = guiada(cliente, semilla=1000)
    assert r.status_code == 201
    d = r.json()
    assert d["modalidad"] == "guiada" and d["plantilla"] == "medeng_talin_A" and d["strength"] == 0.8
    assert d["parametros_validados"] is True and len(d["plantilla_sha256"]) == 64


def test_guiada_strength_distinto_no_validado(cliente):
    d = guiada(cliente, strength=0.65).json()
    assert d["strength"] == 0.65 and d["parametros_validados"] is False


@pytest.mark.parametrize("datos,codigo", [
    ({"plantilla": "sese_weor_A"}, "plantilla_otra_categoria"),
    ({"categoria": "ruha", "plantilla": "medeng_talin_A"}, "plantilla_otra_categoria"),
    ({"plantilla": "medeng_talin_C"}, "plantilla_no_disponible"),
    ({"strength": 0.1}, "fuera_de_rango"),
    ({"plantilla": "../../etc/passwd"}, "solicitud_invalida"),
])
def test_guiada_invalida(cliente, datos, codigo):
    r = guiada(cliente, **datos)
    assert r.status_code == 422 and r.json()["codigo"] == codigo


# --- metadatos y propietario ---
def test_metadatos_de_una_generacion(cliente):
    d = libre(cliente, headers=A, semilla=5).json()
    assert cliente.get(f"/api/v1/generaciones/{d['id']}", headers=A).json()["semilla"] == 5
    assert cliente.get(f"/api/v1/generaciones/{d['id']}", headers=B).status_code == 404
    assert cliente.get(f"/api/v1/generaciones/{d['id']}").status_code == 404   # sin identificador tampoco
    assert cliente.get("/api/v1/generaciones/nada").status_code == 404


def test_mis_disenos_separados_por_propietario(cliente, ajustes):
    d = libre(cliente, headers=A).json()
    assert cliente.post("/api/v1/disenos", json={"id": d["id"]}, headers=B).status_code == 404  # no es suya
    g = cliente.post("/api/v1/disenos", json={"id": d["id"]}, headers=A)
    assert g.status_code == 201 and g.json()["url_imagen"].startswith("/generadas/guardadas/")
    assert [x["id"] for x in cliente.get("/api/v1/disenos", headers=A).json()] == [d["id"]]
    assert cliente.get("/api/v1/disenos", headers=B).json() == []
    assert cliente.get("/api/v1/disenos").json() == []
    assert cliente.delete(f"/api/v1/disenos/{d['id']}", headers=B).status_code == 404
    assert cliente.delete(f"/api/v1/disenos/{d['id']}", headers=A).status_code == 204
    guardados = (ajustes.carpeta_datos / "registro.jsonl").read_text(encoding="utf-8")
    assert A["X-Kantu-Usuario"] not in guardados          # solo se guarda el hash
    assert hashlib.sha256(A["X-Kantu-Usuario"].encode()).hexdigest() in guardados


def test_identificador_no_valido(cliente):
    assert libre(cliente, headers={"X-Kantu-Usuario": "corto"}).status_code == 400
    assert cliente.get("/api/v1/disenos", headers={"X-Kantu-Usuario": "<script>alert(1)</script>xxxxxxxx"}).status_code == 400


def test_produccion_exige_identificador(ajustes, espec):
    ajustes.modo, ajustes.entorno, ajustes.clave, ajustes.origenes = "real", "produccion", "clave-segura-1", ["https://kantu.vercel.app"]
    with TestClient(create_app(ajustes, motor=MotorPrueba(espec, ajustes))) as c:
        h = {"X-Kantu-Clave": "clave-segura-1"}
        assert c.get("/api/v1/disenos", headers=h).status_code == 400
        assert c.get("/api/v1/disenos", headers={**h, **A}).status_code == 200


def test_disenos_antiguos_sin_propietario_solo_en_local(ajustes):
    from backend.app.almacen import Almacen
    with TestClient(create_app(ajustes)) as c:
        d = libre(c).json()                                      # sin identificador: sin propietario
        assert c.post("/api/v1/disenos", json={"id": d["id"]}).status_code == 201
        assert len(c.get("/api/v1/disenos").json()) == 1          # local: visible sin identificador…
        assert len(c.get("/api/v1/disenos", headers=A).json()) == 1   # …y con identificador
    # El mismo almacén en producción no los muestra a nadie
    produccion = Almacen(ajustes.carpeta_datos, ajustes.max_imagenes, local=False)
    assert produccion.listar_disenos(None) == [] and produccion.listar_disenos("x" * 64) == []
    assert produccion.eliminar_diseno(d["id"], None) is False


# --- GPU ocupada y errores ---
def test_ocupado_cuando_la_cola_esta_llena(ajustes, espec):
    ajustes.max_en_espera = 0

    class Lento(MotorPrueba):
        def _generar(self, p):
            time.sleep(0.6)
            return super()._generar(p)

    with TestClient(create_app(ajustes, motor=Lento(espec, ajustes))) as c:
        respuestas = []
        hilos = [threading.Thread(target=lambda: respuestas.append(libre(c))) for _ in range(3)]
        for h in hilos:
            h.start()
            time.sleep(0.05)
        for h in hilos:
            h.join()
        codigos = sorted(r.status_code for r in respuestas)
        assert codigos == [201, 503, 503]
        ocupada = next(r for r in respuestas if r.status_code == 503)
        assert ocupada.json()["codigo"] == "ocupado" and ocupada.headers["retry-after"] == "5"
        assert c.get("/api/v1/salud").json()["ocupacion"] == 0


def test_turnos_gpu_esperan_y_caducan():
    t = TurnosGPU(max_en_espera=1, espera_max_s=0.2)
    orden = []

    def largo():
        with t.turno():
            orden.append("largo")
            time.sleep(0.5)

    h = threading.Thread(target=largo)
    h.start()
    time.sleep(0.05)
    with pytest.raises(Ocupado):          # espera 0,2 s y se rinde
        with t.turno():
            pass
    h.join()
    with t.turno():                       # libre otra vez
        orden.append("despues")
    assert orden == ["largo", "despues"] and t.ocupacion == 0


def test_memoria_agotada_responde_500(ajustes, espec):
    class SinMemoria(MotorPrueba):
        def _generar(self, p):
            raise GeneracionFallida("La GPU se quedó sin memoria.")

    with TestClient(create_app(ajustes, motor=SinMemoria(espec, ajustes))) as c:
        r = libre(c)
        assert r.status_code == 500 and r.json()["codigo"] == "generacion_fallida"
        assert libre(c).status_code == 500   # el servicio sigue respondiendo


def test_cargando_y_error(ajustes, espec):
    class Cargando(MotorPrueba):
        def iniciar(self, prompts, en_segundo_plano=True):
            self.estado = "cargando"

    class Falla(MotorPrueba):
        def cargar(self):
            raise RuntimeError("no hay pesos")

    with TestClient(create_app(ajustes, motor=Cargando(espec, ajustes))) as c:
        r = libre(c)
        assert r.status_code == 503 and r.json()["codigo"] == "cargando"
    with TestClient(create_app(ajustes, motor=Falla(espec, ajustes))) as c:
        assert c.get("/api/v1/salud").json()["estado"] == "error"
        r = libre(c)
        assert r.status_code == 503 and r.json()["codigo"] == "no_disponible" and "pesos" not in r.text


# --- CORS ---
def test_cors_solo_para_origenes_configurados(ajustes):
    ajustes.origenes = ["http://127.0.0.1:5500"]
    with TestClient(create_app(ajustes)) as c:
        ok = c.options("/api/v1/generaciones/libre", headers={
            "Origin": "http://127.0.0.1:5500", "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type,x-kantu-usuario"})
        assert ok.headers.get("access-control-allow-origin") == "http://127.0.0.1:5500"
        otro = c.get("/api/v1/salud", headers={"Origin": "https://malicioso.example"})
        assert "access-control-allow-origin" not in otro.headers
