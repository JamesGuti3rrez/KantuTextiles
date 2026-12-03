"""Motor Stable Diffusion 1.5 + U-Net Diffusion-DPO + LoRA (PEFT) con muestreo DPMSolver++ manual.

Reproduce el procedimiento validado del proyecto MotifLoRA-Sikka, sin pipelines de diffusers:
- Carga y generación libre: clase MotifLoRA de app/motiflora_app.py (= notebooks 07, 08, 11 y 19).
  Componentes sueltos resueltos en la caché local de Hugging Face con revisiones fijadas (sin descargas);
  LoRA con add_adapter(LoraConfig) + set_peft_model_state_dict (LoRA en fp32, U-Net/VAE en fp16);
  embeddings de los prompts y de "" calculados una vez (después se libera CLIP); DPMSolverMultistep
  (config de SD 1.5); ruido inicial en CPU con torch.Generator().manual_seed(semilla); CFG con el
  embedding de "" como incondicional; autocast fp16 en la U-Net; VAE en fp16 con respaldo fp32 si hay NaN.
- Generación guiada: función img2img de la celda 14 del notebook 24 (Factibilidad img2img con plantillas
  sobre C_v3): latente de la plantilla = media de la distribución del VAE, add_noise desde
  t_start = pasos - int(pasos * strength) con set_begin_index, mismo ruido por semilla y mismo bucle CFG.

Cada llamada genera UNA imagen (como la app de demostración). El servicio garantiza que solo hay una
generación a la vez en la GPU.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
from pathlib import Path

import numpy as np
from PIL import Image

from .base import GeneracionFallida, Motor, PeticionMotor, Resultado
from .registro import resolver

log = logging.getLogger("kantu.motor.sd15")


def _sha256(ruta: Path) -> str:
    return hashlib.sha256(ruta.read_bytes()).hexdigest()


class MotorSD15LoraDPM(Motor):
    tipo = "sd15_lora_dpm"

    def __init__(self, espec, ajustes) -> None:
        super().__init__(espec, ajustes)
        self.dispositivo = None
        self.detalles: dict = {}

    # ------------------------------------------------------------------ carga
    def _resolver_local(self, repo: str, revision: str, archivos: list[str], cache: str | None) -> Path:
        """= resolver_local de motiflora_app.py: rutas del snapshot local, sin conexión."""
        from huggingface_hub import hf_hub_download

        rutas = {f: Path(hf_hub_download(repo, f, revision=revision, local_files_only=True, cache_dir=cache))
                 for f in archivos}
        raiz = rutas[archivos[0]].parents[len(Path(archivos[0]).parts) - 1]
        if not all(r == raiz / f for f, r in rutas.items()):
            raise RuntimeError(f"Archivos de {repo} repartidos en snapshots distintos")
        return raiz

    def cargar(self) -> None:
        d = self.espec.datos
        variables = self.ajustes.variables()
        lora = Path(resolver(d["lora"], variables)).expanduser()
        for nombre in ("lora_config.json", "lora_peft.safetensors", "prompts.json"):
            if not (lora / nombre).is_file():
                raise FileNotFoundError(f"Falta {nombre} en la carpeta del adaptador del modelo {self.espec.id!r}.")

        # Prompts: la fuente de verdad es prompts.json del adaptador; deben coincidir EXACTAMENTE con el catálogo
        prompts_lora = json.loads((lora / "prompts.json").read_text(encoding="utf-8"))["prompts"]
        faltan = sorted(c for c in self.prompts if c not in prompts_lora)
        distintos = sorted(c for c in self.prompts if c in prompts_lora and prompts_lora[c] != self.prompts[c])
        if faltan or distintos:
            raise ValueError("Los prompts de categorias.json no coinciden con los del adaptador "
                             f"(faltan: {faltan or '-'}; distintos: {distintos or '-'}).")
        orden = [c for c in prompts_lora if c in self.prompts]   # mismo orden que el entrenamiento y la app

        # Caché de Hugging Face local y sin conexión (no se descarga nada)
        hf_home = self.ajustes.hf_home or os.environ.get("HF_HOME", "")
        cache = None
        if hf_home:
            os.environ["HF_HOME"] = hf_home
            os.environ["HF_HUB_CACHE"] = cache = str(Path(hf_home) / "hub")
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"

        import torch
        if not str(self.ajustes.dispositivo).startswith("cuda") or not torch.cuda.is_available():
            raise RuntimeError("Este modelo necesita una GPU NVIDIA con CUDA (el procedimiento validado usa fp16 + autocast en CUDA).")
        from diffusers import AutoencoderKL, DPMSolverMultistepScheduler, UNet2DConditionModel
        from diffusers.training_utils import cast_training_params
        from peft import LoraConfig
        from peft.utils import get_peft_model_state_dict, set_peft_model_state_dict
        from safetensors.torch import load_file
        from transformers import CLIPTextModel, CLIPTokenizer

        dev = torch.device(self.ajustes.dispositivo)
        self.dispositivo, self.gpu = dev, True
        self._torch, self._DPMS = torch, DPMSolverMultistepScheduler

        base, unet_ref = d["base"], d["unet"]
        ruta_base = self._resolver_local(base["repo"], base["revision"],
                                         ["vae/config.json", "tokenizer/vocab.json", "text_encoder/config.json",
                                          "scheduler/scheduler_config.json"], cache)
        ruta_dpo = self._resolver_local(unet_ref["repo"], unet_ref["revision"],
                                        ["unet/config.json", "unet/diffusion_pytorch_model.safetensors"], cache)

        tok = CLIPTokenizer.from_pretrained(ruta_base, subfolder="tokenizer")
        clip = CLIPTextModel.from_pretrained(ruta_base, subfolder="text_encoder", variant="fp16", torch_dtype=torch.float16,
                                             use_safetensors=True).to(dev).eval()
        ids = tok([self.prompts[c] for c in orden] + [""], padding="max_length", max_length=tok.model_max_length,
                  truncation=True, return_tensors="pt").input_ids.to(dev)
        with torch.no_grad():
            e = clip(ids)[0]
        self.emb = {c: e[k].contiguous() for k, c in enumerate(orden)}
        self.emb_vacio = e[-1:].contiguous()
        del clip, e
        torch.cuda.empty_cache()

        self.vae = AutoencoderKL.from_pretrained(ruta_base, subfolder="vae", torch_dtype=torch.float16,
                                                 use_safetensors=True).to(dev).eval()
        self.sf = self.vae.config.scaling_factor
        self.unet = UNet2DConditionModel.from_pretrained(ruta_dpo, subfolder="unet", torch_dtype=torch.float16,
                                                         use_safetensors=True).to(dev)
        self.unet.requires_grad_(False)
        cfg = json.loads((lora / "lora_config.json").read_text(encoding="utf-8"))
        self.unet.add_adapter(LoraConfig(r=cfg["r"], lora_alpha=cfg["lora_alpha"], init_lora_weights="gaussian",
                                         target_modules=cfg["target_modules"]))
        cast_training_params(self.unet, dtype=torch.float32)
        sd = load_file(str(lora / "lora_peft.safetensors"))
        res = set_peft_model_state_dict(self.unet, {k: v.to(dev) for k, v in sd.items()}, adapter_name="default")
        if getattr(res, "unexpected_keys", []):
            raise RuntimeError("Claves inesperadas al cargar el adaptador LoRA")
        # Comprobación del notebook 24: los tensores cargados son idénticos a los del archivo
        cargado = {k: v.detach().float().cpu() for k, v in get_peft_model_state_dict(self.unet).items()}
        if set(cargado) != set(sd) or not all(torch.equal(cargado[k], sd[k].float()) for k in sd):
            raise RuntimeError("El adaptador LoRA no se cargó correctamente")
        del cargado
        self.unet.requires_grad_(False)
        self.unet.eval()
        self.unet.enable_adapters()
        self.sched_config = DPMSolverMultistepScheduler.from_pretrained(ruta_base, subfolder="scheduler").config
        self.lat = int(self.espec.validado.get("resolucion", 512)) // 8

        self.detalles = {
            "adaptador_sha256": _sha256(lora / "lora_peft.safetensors"),
            "lora": f"rank {cfg['r']}, alpha {cfg['lora_alpha']}, módulos {', '.join(cfg['target_modules'])}",
            "unet": f"{unet_ref['repo']}@{unet_ref['revision'][:10]}",
            "base": f"{base['repo']}@{base['revision'][:10]}",
            "gpu_nombre": torch.cuda.get_device_name(dev),
            "vram_gib_tras_carga": round(torch.cuda.memory_allocated(dev) / 2**30, 2),
        }

    def info(self) -> dict:
        return {**super().info(), **self.detalles}

    # ------------------------------------------------------------ generación
    def _generar(self, p: PeticionMotor) -> Resultado:
        torch = self._torch
        try:
            with torch.no_grad():
                return self._muestrear(p)
        except torch.cuda.OutOfMemoryError as exc:
            torch.cuda.empty_cache()
            raise GeneracionFallida("La GPU se quedó sin memoria.") from exc

    def _muestrear(self, p: PeticionMotor) -> Resultado:
        torch, dev = self._torch, self.dispositivo
        if p.categoria not in self.emb:
            raise ValueError(f"Categoría sin embedding: {p.categoria!r}")
        # Scheduler nuevo en cada llamada (equivale a set_timesteps sobre el mismo objeto, sin arrastrar estado)
        sched = self._DPMS.from_config(self.sched_config)
        sched.set_timesteps(p.pasos, device=dev)
        ruido = torch.randn((1, 4, self.lat, self.lat), generator=torch.Generator().manual_seed(int(p.semilla))).to(dev)
        extra: dict = {}
        if p.modalidad == "libre":
            lat = ruido * sched.init_noise_sigma
            ts = sched.timesteps
        else:
            n_ini = min(int(p.pasos * p.strength), p.pasos)
            if n_ini < 1:
                raise ValueError("strength demasiado bajo para ese número de pasos")
            t_start = p.pasos - n_ini
            ts = sched.timesteps[t_start * sched.order:]
            if hasattr(sched, "set_begin_index"):
                sched.set_begin_index(t_start * sched.order)
            lado = self.lat * 8
            plantilla = p.plantilla.convert("RGB")
            if plantilla.size != (lado, lado):
                raise ValueError(f"La plantilla debe medir {lado}x{lado}")
            arr = np.asarray(plantilla, dtype=np.uint8).copy()
            x = torch.from_numpy(arr).permute(2, 0, 1)[None].float().div(127.5).sub(1).to(dev, torch.float16)
            z0 = (self.vae.encode(x).latent_dist.mean * self.sf).float()
            lat = sched.add_noise(z0, ruido, ts[:1])
            extra.update(pasos_ejecutados=int(len(ts)), t_inicial=int(ts[0]))
        cond = torch.cat([self.emb_vacio, self.emb[p.categoria].unsqueeze(0)])
        for t in ts:
            x = sched.scale_model_input(torch.cat([lat, lat]), t)
            with torch.autocast("cuda", dtype=torch.float16):
                eps = self.unet(x, t, encoder_hidden_states=cond).sample.float()
            u, c = eps.chunk(2)
            lat = sched.step(u + p.cfg * (c - u), t, lat).prev_sample
        y = self.vae.decode((lat / self.sf).to(torch.float16)).sample
        if not torch.isfinite(y).all():
            self.vae.float()
            y = self.vae.decode(lat.float() / self.sf).sample
            self.vae.half()
            extra["vae_fp32"] = True
        img = ((y[0].float().clamp(-1, 1) + 1) * 127.5).round().to(torch.uint8).permute(1, 2, 0).cpu().numpy()
        return Resultado(Image.fromarray(img), extra)
