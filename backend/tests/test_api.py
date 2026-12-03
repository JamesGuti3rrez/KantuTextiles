"""Rutas anteriores (/api/*), mantenidas por compatibilidad, y comportamiento general del servidor."""
import json

import pytest
from fastapi.testclient import TestClient

from backend.app.config import Ajustes, cargar_ajustes
from backend.app.main import create_app
from backend.app.modelos.prueba import MotorPrueba

IDS = ["burung", "manu_ata_bian", "ruha", "medeng_laa_waler", "medeng_talin", "medeng_turan_rua", "sese_weor"]


def generar(cliente, **datos):
    return cliente.post("/api/generate", json={"category": "ruha", **datos})


# --- estado y catálogo ---
def test_health_en_modo_prueba(cliente):
    r = cliente.get("/api/health")
    assert r.status_code == 200
    assert r.json() == {"estado": "listo", "modo": "prueba", "gpu": False, "requiere_clave": False, "mensaje": None}


def test_las_siete_categorias_sin_prompts(cliente):
    datos = cliente.get("/api/categories").json()
    assert [c["id"] for c in datos] == IDS
    for c in datos:
        assert set(c) == {"id", "nombre", "descripcion", "tipo", "fotos"}
        assert c["fotos"] == []


def test_fotos_de_referencia_se_publican(ajustes):
    carpeta = ajustes.carpeta_referencias / "ruha"
    carpeta.mkdir(parents=True)
    for nombre in ("b.jpg", "a.png", "nota.txt", "c.jpg", "d.jpg", "e.jpg"):
        (carpeta / nombre).write_bytes(b"x")
    with TestClient(create_app(ajustes)) as c:
        ruha = next(x for x in c.get("/api/categories").json() if x["id"] == "ruha")
        assert ruha["fotos"] == ["/referencias/ruha/a.png", "/referencias/ruha/b.jpg", "/referencias/ruha/c.jpg", "/referencias/ruha/d.jpg"]
        assert c.get(ruha["fotos"][0]).status_code == 200


def test_models_describe_la_inferencia(cliente):
    d = cliente.get("/api/models").json()
    assert d["pasos"] == 30 and d["ancho"] == 512 and d["estilos"]["equilibrado"] == 7.5


# --- generación (ruta anterior) ---
def test_genera_png_512_y_lo_registra(cliente, ajustes):
    r = generar(cliente, style="fiel", seed=1000)
    assert r.status_code == 200
    d = r.json()
    assert d["category"] == "ruha" and d["style"] == "fiel" and d["seed"] == 1000
    assert d["width"] == d["height"] == 512
    assert "prompt" not in d and "guidance_scale" not in d  # la respuesta antigua no cambia de forma
    img = cliente.get(d["image_url"])
    assert img.status_code == 200 and img.headers["content-type"] == "image/png"
    registro = (ajustes.carpeta_datos / "registro.jsonl").read_text(encoding="utf-8").splitlines()
    linea = json.loads(registro[-1])
    assert linea["id"] == d["id"] and linea["cfg"] == 10.0 and linea["pasos"] == 30 and linea["modalidad"] == "libre"
    assert "Sikka" in linea["prompt"] and linea["parametros_validados"] is False


def test_misma_semilla_misma_imagen(cliente, ajustes):
    a, b = generar(cliente, seed=7).json(), generar(cliente, seed=7).json()
    c = generar(cliente, seed=8).json()
    leer = lambda d: (ajustes.carpeta_datos / "imagenes" / f"{d['id']}.png").read_bytes()  # noqa: E731
    # el PNG lleva metadatos distintos (id, fecha): se comparan los píxeles
    from io import BytesIO

    from PIL import Image
    pix = lambda d: Image.open(BytesIO(leer(d))).tobytes()  # noqa: E731
    assert pix(a) == pix(b) != pix(c)


def test_semilla_aleatoria_si_no_se_envia(cliente):
    assert generar(cliente).json()["seed"] != generar(cliente).json()["seed"]


@pytest.mark.parametrize("datos", [
    {"category": "no_existe"},
    {"category": "ruha", "style": "raro"},
    {"category": "ruha", "seed": -1},
    {"category": "ruha", "steps": 500},
    {"category": "ruha", "guidance_scale": 0},
    {"category": "ruha", "extra": 1},
    {},
])
def test_solicitudes_invalidas(cliente, datos):
    r = cliente.post("/api/generate", json=datos)
    assert r.status_code == 422
    assert "detail" in r.json()


def test_generador_cargando_responde_503(ajustes, espec):
    class Lento(MotorPrueba):
        def iniciar(self, prompts, en_segundo_plano=True):
            self.estado = "cargando"

    with TestClient(create_app(ajustes, motor=Lento(espec, ajustes))) as c:
        assert c.get("/api/health").json()["estado"] == "cargando"
        r = c.post("/api/generate", json={"category": "ruha"})
        assert r.status_code == 503 and "preparando" in r.json()["detail"]


def test_error_interno_no_expone_detalles(ajustes, espec):
    class Roto(MotorPrueba):
        def _generar(self, p):
            raise RuntimeError("/home/secreto/pesos.safetensors no existe")

    with TestClient(create_app(ajustes, motor=Roto(espec, ajustes))) as c:
        r = c.post("/api/generate", json={"category": "ruha"})
        assert r.status_code == 500 and "secreto" not in r.text


def test_limite_por_minuto(ajustes):
    ajustes.max_por_minuto = 2
    with TestClient(create_app(ajustes)) as c:
        assert generar(c).status_code == 200 and generar(c).status_code == 200
        assert generar(c).status_code == 429


def test_conserva_solo_las_ultimas_imagenes(ajustes):
    ajustes.max_imagenes = 10
    with TestClient(create_app(ajustes)) as c:
        ids = [generar(c, seed=i).json()["id"] for i in range(13)]
    quedan = {p.stem for p in (ajustes.carpeta_datos / "imagenes").glob("*.png")}
    assert len(quedan) == 10 and ids[-1] in quedan and ids[0] not in quedan


# --- Mis diseños (ruta anterior) ---
def test_guardar_listar_y_eliminar_diseno(cliente):
    d = generar(cliente, style="creativo").json()
    assert cliente.get("/api/designs").json() == []
    g = cliente.post("/api/designs", json={"image_id": d["id"]})
    assert g.status_code == 201 and g.json()["image_url"].startswith("/generadas/guardadas/")
    assert cliente.post("/api/designs", json={"image_id": d["id"]}).status_code == 201  # idempotente
    lista = cliente.get("/api/designs").json()
    assert [x["id"] for x in lista] == [d["id"]] and lista[0]["style"] == "creativo"
    assert cliente.get(lista[0]["image_url"]).status_code == 200
    assert cliente.delete(f"/api/designs/{d['id']}").status_code == 204
    assert cliente.get("/api/designs").json() == []
    assert cliente.delete(f"/api/designs/{d['id']}").status_code == 404


def test_diseno_guardado_sobrevive_a_la_limpieza(ajustes):
    ajustes.max_imagenes = 10
    with TestClient(create_app(ajustes)) as c:
        primero = generar(c).json()
        c.post("/api/designs", json={"image_id": primero["id"]})
        for i in range(12):
            generar(c, seed=i)
        guardado = c.get("/api/designs").json()[0]
        assert c.get(guardado["image_url"]).status_code == 200


@pytest.mark.parametrize("id_", ["../../etc/passwd", "a" * 31, "z" * 32])
def test_ids_invalidos_o_inexistentes(cliente, id_):
    assert cliente.post("/api/designs", json={"image_id": id_}).status_code in (404, 422)


# --- solo se publican imágenes ---
def test_datos_internos_no_se_publican(cliente):
    d = generar(cliente).json()
    cliente.post("/api/designs", json={"image_id": d["id"]})
    for ruta in ("/generadas/registro.jsonl", "/generadas/guardados.json", f"/generadas/imagenes/{d['id']}.json",
                 "/generadas/imagenes/../registro.jsonl", "/generadas/prueba_modelo/x.png", "/generadas/imagenes/nada.png"):
        assert cliente.get(ruta).status_code in (404, 422), ruta  # nunca 200
    assert cliente.get(d["image_url"]).status_code == 200


# --- clave de acceso ---
def test_clave_de_acceso(ajustes):
    ajustes.clave = "telar-2026"
    with TestClient(create_app(ajustes)) as c:
        assert c.get("/api/health").json()["requiere_clave"] is True
        assert generar(c).status_code == 401
        assert c.get("/api/designs").status_code == 401
        assert c.post("/api/v1/generaciones/libre", json={"categoria": "ruha"}).status_code == 401
        r = c.post("/api/generate", json={"category": "ruha"}, headers={"X-Kantu-Clave": "telar-2026"})
        assert r.status_code == 200


def test_bloquea_tras_muchas_claves_incorrectas(ajustes):
    ajustes.clave = "telar-2026"
    with TestClient(create_app(ajustes)) as c:
        for _ in range(10):
            assert c.get("/api/designs", headers={"X-Kantu-Clave": "mala"}).status_code == 401
        r = c.get("/api/designs", headers={"X-Kantu-Clave": "telar-2026"})
        assert r.status_code == 429  # ni con la correcta, hasta que pase la ventana


def test_un_acierto_no_borra_los_errores(ajustes):
    # Los errores solo caducan con el tiempo: acertar la clave no reinicia el contador
    ajustes.clave = "telar-2026"
    with TestClient(create_app(ajustes)) as c:
        for _ in range(9):
            c.get("/api/designs", headers={"X-Kantu-Clave": "mala"})
        assert c.get("/api/designs", headers={"X-Kantu-Clave": "telar-2026"}).status_code == 200
        c.get("/api/designs", headers={"X-Kantu-Clave": "mala"})
        assert c.get("/api/designs", headers={"X-Kantu-Clave": "telar-2026"}).status_code == 429


def test_encabezado_de_ip_falso_no_salta_el_limite(ajustes):
    ajustes.max_por_minuto = 2
    with TestClient(create_app(ajustes)) as c:  # el cliente de prueba no es una conexión local
        for i in range(2):
            assert generar(c).status_code == 200
        r = c.post("/api/generate", json={"category": "ruha"}, headers={"CF-Connecting-IP": "10.0.0.99"})
        assert r.status_code == 429


def test_clave_corta_rechazada(tmp_path):
    with pytest.raises(ValueError, match="8 caracteres"):
        cargar_ajustes(tmp_path / "no.env", entorno={"KANTU_CLAVE": "corta"})


# --- web y caché ---
def test_sirve_la_web_sin_cache(cliente):
    r = cliente.get("/")
    assert r.status_code == 200 and "Kantu" in r.text
    assert r.headers["cache-control"] == "no-store"


# --- configuración ---
def test_ajustes_desde_entorno(tmp_path):
    env = tmp_path / ".env"
    env.write_text('KANTU_MODO=prueba\nKANTU_MAX_EN_ESPERA="3"\n# comentario\nKANTU_ESPERA_MAX_S=30\n'
                   'KANTU_PLANTILLAS=/tmp/plantillas\nKANTU_ORIGENES=http://127.0.0.1:5500/, http://localhost:5500\n',
                   encoding="utf-8")
    a = cargar_ajustes(env, entorno={"KANTU_MAX_EN_ESPERA": "4"})
    assert a.max_en_espera == 4 and a.espera_max_s == 30.0 and str(a.plantillas) == "/tmp/plantillas"
    assert a.origenes == ["http://127.0.0.1:5500", "http://localhost:5500"] and a.modelo_activo == "c_v3"


def test_produccion_exige_clave_y_origenes_https(tmp_path):
    base = {"KANTU_ENTORNO": "produccion", "KANTU_MODO": "real"}
    with pytest.raises(ValueError, match="KANTU_CLAVE"):
        cargar_ajustes(tmp_path / "no.env", entorno=base)
    with pytest.raises(ValueError, match="HTTPS"):
        cargar_ajustes(tmp_path / "no.env", entorno={**base, "KANTU_CLAVE": "una-clave-larga", "KANTU_ORIGENES": "http://x.com"})
    with pytest.raises(ValueError, match="real"):
        cargar_ajustes(tmp_path / "no.env", entorno={"KANTU_ENTORNO": "produccion"})
    a = cargar_ajustes(tmp_path / "no.env", entorno={**base, "KANTU_CLAVE": "una-clave-larga",
                                                     "KANTU_ORIGENES": "https://kantu.vercel.app"})
    assert a.entorno == "produccion"


def test_origen_comodin_rechazado(tmp_path):
    with pytest.raises(ValueError, match=r"\*"):
        cargar_ajustes(tmp_path / "no.env", entorno={"KANTU_ORIGENES": "*"})


def test_valores_fuera_de_rango(tmp_path):
    with pytest.raises(ValueError, match="KANTU_MAX_POR_MINUTO"):
        cargar_ajustes(tmp_path / "no.env", entorno={"KANTU_MAX_POR_MINUTO": "0"})
    with pytest.raises(ValueError, match="KANTU_MODO"):
        cargar_ajustes(tmp_path / "no.env", entorno={"KANTU_MODO": "rapido"})


def test_modo_prueba_no_necesita_torch():
    import sys
    import backend.app.modelos.prueba  # noqa: F401
    import backend.app.modelos.registro  # noqa: F401
    assert "torch" not in sys.modules and "diffusers" not in sys.modules


def test_ajustes_por_defecto_son_validos():
    assert Ajustes().modo == "prueba" and Ajustes().max_en_espera == 2
