"""Prueba la lógica del modo real con módulos falsos de torch/diffusers/peft (sin GPU ni descargas)."""
import sys
import types
from contextlib import contextmanager

import pytest
from PIL import Image

from backend.app.config import Ajustes
from backend.app.generador import GeneracionFallida, GeneradorReal, Peticion

LLAMADAS = {}


def _modulos_falsos(cuda=True):
    LLAMADAS.clear()
    torch = types.ModuleType("torch")
    torch.float16, torch.float32 = "fp16", "fp32"

    class OOM(Exception):
        pass

    torch.cuda = types.SimpleNamespace(is_available=lambda: cuda, OutOfMemoryError=OOM,
                                       empty_cache=lambda: LLAMADAS.setdefault("vaciar", True))

    class Gen:
        def __init__(self, device):
            LLAMADAS["generator_device"] = device

        def manual_seed(self, s):
            LLAMADAS["semilla"] = s
            return self

    torch.Generator = Gen

    @contextmanager
    def inference_mode():
        yield

    torch.inference_mode = inference_mode

    diffusers = types.ModuleType("diffusers")

    class Pipe:
        def __init__(self):
            self.unet = "unet-base"

        @classmethod
        def from_pretrained(cls, base, **kw):
            LLAMADAS["base"] = (base, kw["torch_dtype"], kw.get("safety_checker", "x"))
            return cls()

        def load_lora_weights(self, ruta):
            LLAMADAS["lora_diffusers"] = ruta

        def fuse_lora(self):
            LLAMADAS["fusionado"] = True

        def to(self, dispositivo):
            LLAMADAS["to"] = dispositivo
            return self

        def set_progress_bar_config(self, **kw):
            pass

        def __call__(self, **kw):
            if LLAMADAS.get("forzar_oom"):
                raise OOM()
            LLAMADAS["llamada"] = kw
            return types.SimpleNamespace(images=[Image.new("RGB", (kw["width"], kw["height"]))])

    class UNet:
        @staticmethod
        def from_pretrained(id_, subfolder=None, torch_dtype=None):
            LLAMADAS["unet"] = (id_, subfolder, torch_dtype)
            return "unet-dpo"

    diffusers.StableDiffusionPipeline, diffusers.UNet2DConditionModel = Pipe, UNet

    peft = types.ModuleType("peft")

    class Peft:
        @staticmethod
        def from_pretrained(unet, ruta):
            LLAMADAS["peft"] = (unet, ruta)
            return types.SimpleNamespace(merge_and_unload=lambda: "unet-fusionada")

    peft.PeftModel = Peft
    return {"torch": torch, "diffusers": diffusers, "peft": peft}


@pytest.fixture
def falsos(monkeypatch):
    def aplicar(cuda=True):
        for nombre, mod in _modulos_falsos(cuda).items():
            monkeypatch.setitem(sys.modules, nombre, mod)
    return aplicar


def _peticion():
    return Peticion(prompt="a traditional Sikka ikat textile motif", negativo="", semilla=1000, pasos=30, cfg=7.5, ancho=512, alto=512)


def test_carga_lora_peft_sobre_unet_dpo(falsos, tmp_path):
    falsos()
    lora = tmp_path / "mejor"
    lora.mkdir()
    (lora / "adapter_config.json").write_text("{}")
    g = GeneradorReal(Ajustes(modo="real", lora=str(lora)))
    g._cargar()
    assert g.estado == "listo" and g.gpu is True
    assert LLAMADAS["base"] == ("stable-diffusion-v1-5/stable-diffusion-v1-5", "fp16", None)
    assert LLAMADAS["unet"] == ("mhdang/dpo-sd1.5-text2image-v1", "unet", "fp16")
    assert LLAMADAS["peft"] == ("unet-dpo", str(lora))
    assert g.pipe.unet == "unet-fusionada" and LLAMADAS["to"] == "cuda"

    img = g.generar(_peticion())
    assert img.size == (512, 512)
    assert LLAMADAS["semilla"] == 1000 and LLAMADAS["generator_device"] == "cuda"
    kw = LLAMADAS["llamada"]
    assert kw["num_inference_steps"] == 30 and kw["guidance_scale"] == 7.5 and kw["negative_prompt"] is None


def test_carga_lora_formato_diffusers_y_unet_local(falsos, tmp_path):
    falsos(cuda=False)
    lora = tmp_path / "lora"
    lora.mkdir()
    unet = tmp_path / "unet_local"
    unet.mkdir()
    (unet / "config.json").write_text("{}")
    g = GeneradorReal(Ajustes(modo="real", lora=str(lora), unet_dpo=str(unet)))
    g._cargar()
    assert g.estado == "listo" and g.gpu is False
    assert LLAMADAS["unet"] == (str(unet), None, "fp32")
    assert LLAMADAS["lora_diffusers"] == str(lora) and LLAMADAS["fusionado"] and LLAMADAS["to"] == "cpu"


def test_lora_inexistente_deja_estado_error(falsos, tmp_path):
    falsos()
    g = GeneradorReal(Ajustes(modo="real", lora=str(tmp_path / "no_existe")))
    g._cargar()
    assert g.estado == "error"


def test_memoria_gpu_agotada(falsos, tmp_path):
    falsos()
    lora = tmp_path / "mejor"
    lora.mkdir()
    (lora / "adapter_config.json").write_text("{}")
    g = GeneradorReal(Ajustes(modo="real", lora=str(lora)))
    g._cargar()
    LLAMADAS["forzar_oom"] = True
    with pytest.raises(GeneracionFallida):
        g.generar(_peticion())
    assert LLAMADAS["vaciar"]
