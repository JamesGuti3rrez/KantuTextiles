"""Registro de modelos y comprobaciones del motor real que no necesitan GPU.

La carga y la generación reales con CUDA se prueban con `python -m backend.probar_modelo --comparar`
(compara con las imágenes de los notebooks) y con el test marcado `gpu` (pytest -m gpu).
"""
import json

import pytest

from backend.app.config import Ajustes
from backend.app.modelos.base import PeticionMotor
from backend.app.modelos.registro import cargar_registro, crear_motor, resolver
from backend.app.modelos.sd15_lora_dpm import MotorSD15LoraDPM


def _registro(tmp_path, **cambios):
    base = json.loads((Ajustes().archivo_modelos).read_text(encoding="utf-8"))
    base["modelos"]["c_v3"].update(cambios)
    archivo = tmp_path / "modelos.json"
    archivo.write_text(json.dumps(base), encoding="utf-8")
    return archivo


def test_registro_del_repo_es_valido():
    r = cargar_registro(Ajustes().archivo_modelos)
    e = r["c_v3"]
    assert e.tipo == "sd15_lora_dpm" and e.capacidades == ("libre", "guiada")
    assert e.validado == {"pasos": 30, "cfg": 7.5, "strength": 0.8, "resolucion": 512, "scheduler": "DPMSolverMultistep"}
    assert "/home/" not in json.dumps(e.datos)        # sin rutas privadas en el repo


@pytest.mark.parametrize("cambios,mensaje", [
    ({"tipo": "otro"}, "tipo de motor"),
    ({"capacidades": ["video"]}, "capacidades"),
    ({"validado": {"pasos": 30, "cfg": 99, "strength": 0.8}}, "fuera de su rango"),
])
def test_registro_invalido(tmp_path, cambios, mensaje):
    with pytest.raises(ValueError, match=mensaje):
        cargar_registro(_registro(tmp_path, **cambios))


def test_modelo_activo_desconocido(tmp_path):
    with pytest.raises(ValueError, match="no está"):
        crear_motor(Ajustes(modelo_activo="e21"))


def test_modo_real_usa_el_motor_del_registro_y_prueba_el_de_ejemplo():
    assert crear_motor(Ajustes(modo="real")).tipo == "sd15_lora_dpm"
    assert crear_motor(Ajustes(modo="prueba")).tipo == "prueba"


def test_resolver_variables():
    assert resolver("${KANTU_RAIZ_MODELOS}/lora/x", {"KANTU_RAIZ_MODELOS": "/m"}) == "/m/lora/x"
    with pytest.raises(ValueError, match="KANTU_RAIZ_MODELOS"):
        resolver("${KANTU_RAIZ_MODELOS}/lora/x", {})


def _adaptador(tmp_path, prompts):
    lora = tmp_path / "modelos" / "lora" / "linea_base_c_v3" / "20261129_201632" / "mejor"
    lora.mkdir(parents=True)
    (lora / "lora_config.json").write_text("{}")
    (lora / "lora_peft.safetensors").write_bytes(b"")
    (lora / "prompts.json").write_text(json.dumps({"prompts": prompts}), encoding="utf-8")
    return tmp_path / "modelos"


def _motor(tmp_path, prompts_lora, prompts_catalogo):
    raiz = _adaptador(tmp_path, prompts_lora)
    ajustes = Ajustes(modo="real", raiz_modelos=str(raiz))
    motor = MotorSD15LoraDPM(cargar_registro(ajustes.archivo_modelos)["c_v3"], ajustes)
    motor.iniciar(prompts_catalogo, en_segundo_plano=False)
    return motor


def test_falta_archivo_del_adaptador(tmp_path):
    ajustes = Ajustes(modo="real", raiz_modelos=str(tmp_path / "no_existe"))
    motor = MotorSD15LoraDPM(cargar_registro(ajustes.archivo_modelos)["c_v3"], ajustes)
    motor.iniciar({"ruha": "x"}, en_segundo_plano=False)
    assert motor.estado == "error" and "Falta lora_config.json" in motor.error


def test_prompts_distintos_al_adaptador_impiden_generar(tmp_path):
    motor = _motor(tmp_path, {"ruha": "prompt validado", "burung": "otro"}, {"ruha": "prompt CAMBIADO", "burung": "otro"})
    assert motor.estado == "error" and "ruha" in motor.error and "no coinciden" in motor.error


def test_categoria_sin_prompt_en_el_adaptador(tmp_path):
    motor = _motor(tmp_path, {"ruha": "p"}, {"ruha": "p", "nueva": "q"})
    assert motor.estado == "error" and "nueva" in motor.error


def test_raiz_de_modelos_sin_definir():
    motor = MotorSD15LoraDPM(cargar_registro(Ajustes().archivo_modelos)["c_v3"], Ajustes(modo="real"))
    motor.iniciar({"ruha": "p"}, en_segundo_plano=False)
    assert motor.estado == "error" and "KANTU_RAIZ_MODELOS" in motor.error


@pytest.mark.gpu
def test_gpu_carga_real_y_genera():
    """Solo con GPU y backend/.env en modo real: pytest -m gpu (o el ejecutor con -m gpu)."""
    from backend.app.catalogo import Catalogo
    from backend.app.config import cargar_ajustes
    from backend.app.plantillas import Plantillas

    ajustes = cargar_ajustes()
    if ajustes.modo != "real":
        pytest.skip("backend/.env no está en modo real")
    catalogo = Catalogo(ajustes.archivo_categorias, ajustes.carpeta_referencias)
    plantillas = Plantillas(ajustes.plantillas)
    motor = crear_motor(ajustes)
    motor.iniciar(catalogo.prompts(), en_segundo_plano=False)
    assert motor.estado == "listo", motor.error
    c = catalogo.obtener("ruha")
    a = motor.generar(PeticionMotor("libre", c.id, c.prompt, 1000, 30, 7.5)).imagen
    b = motor.generar(PeticionMotor("libre", c.id, c.prompt, 1000, 30, 7.5)).imagen
    assert a.size == (512, 512) and a.tobytes() == b.tobytes()
    pl = plantillas.listar("medeng_talin")[0]
    t = catalogo.obtener("medeng_talin")
    g = motor.generar(PeticionMotor("guiada", t.id, t.prompt, 1000, 30, 7.5, 0.8, plantillas.imagen(pl)))
    assert g.imagen.size == (512, 512) and g.extra["pasos_ejecutados"] == 24
