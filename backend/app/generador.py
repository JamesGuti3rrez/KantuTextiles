"""Generadores de imágenes.

- GeneradorPrueba: no necesita GPU ni modelo; dibuja un motivo de ejemplo para poder desarrollar la web.
- GeneradorReal: Stable Diffusion 1.5 (Diffusion-DPO) + adaptador LoRA C, como en la app Gradio del equipo.

Todo lo que depende de torch/diffusers está en GeneradorReal._cargar_pipeline: si el responsable del modelo
carga el pipeline de otra forma, ese es el único lugar que hay que adaptar.
"""
from __future__ import annotations

import logging
import random
import threading
import time
import zlib
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

from .config import Ajustes

log = logging.getLogger("kantu.generador")


class GeneradorNoDisponible(Exception):
    """El generador todavía carga o no pudo iniciar."""


class GeneracionFallida(Exception):
    """La imagen no se pudo generar (por ejemplo, falta de memoria en la GPU)."""


@dataclass(frozen=True)
class Peticion:
    prompt: str
    negativo: str
    semilla: int
    pasos: int
    cfg: float
    ancho: int
    alto: int


class Generador:
    """Interfaz común. estado: 'cargando' | 'listo' | 'error'."""

    modo = "base"

    def __init__(self) -> None:
        self.estado = "cargando"
        self.gpu = False
        self._lock = threading.Lock()

    def iniciar(self) -> None:  # pragma: no cover - lo implementan las subclases
        raise NotImplementedError

    def generar(self, peticion: Peticion) -> Image.Image:
        if self.estado == "cargando":
            raise GeneradorNoDisponible("El generador se está preparando.")
        if self.estado != "listo":
            raise GeneradorNoDisponible("El generador no está disponible.")
        # La GPU de 8 GiB atiende una imagen a la vez: las demás esperan su turno.
        with self._lock:
            return self._generar(peticion)

    def _generar(self, peticion: Peticion) -> Image.Image:  # pragma: no cover
        raise NotImplementedError


class GeneradorPrueba(Generador):
    """Dibuja un motivo tipo ikat (rombos) distinto según la semilla y el prompt. Sin GPU."""

    modo = "prueba"
    FONDOS = [(35, 48, 80), (46, 22, 34), (92, 16, 28), (30, 30, 46), (24, 52, 72)]
    TRAMAS = [(241, 220, 203), (234, 210, 170), (228, 165, 92), (246, 236, 222)]

    def __init__(self, retraso: float = 1.5):
        super().__init__()
        self.retraso = retraso

    def iniciar(self) -> None:
        self.estado = "listo"

    def _generar(self, peticion: Peticion) -> Image.Image:
        semilla = (peticion.semilla * 1_000_003) ^ zlib.crc32(peticion.prompt.encode("utf-8"))
        azar = random.Random(semilla)
        ancho, alto = peticion.ancho, peticion.alto
        fondo = azar.choice(self.FONDOS)
        trama = azar.choice(self.TRAMAS)
        acento = azar.choice([(217, 138, 44), (142, 20, 36), (241, 220, 203)])
        img = Image.new("RGB", (ancho, alto), fondo)
        dib = ImageDraw.Draw(img)
        paso = azar.choice([64, 80, 96, 128])
        for fila, y in enumerate(range(-paso, alto + paso, paso // 2)):
            desfase = (paso // 2) if fila % 2 else 0
            for x in range(-paso + desfase, ancho + paso, paso):
                r = paso // 2 - 4
                dib.polygon([(x, y - r), (x + r, y), (x, y + r), (x - r, y)], outline=trama, width=max(3, paso // 14))
                r2 = r // 2
                dib.polygon([(x, y - r2), (x + r2, y), (x, y + r2), (x - r2, y)], fill=acento)
                if azar.random() < 0.55:
                    dib.rectangle([x - 3, y - r - 6, x + 3, y - r + 2], fill=trama)
        # Bordes "deshilachados" para que se parezca más a un tejido que a un dibujo vectorial
        img = img.filter(ImageFilter.GaussianBlur(0.6))
        if self.retraso:
            time.sleep(self.retraso)
        return img


class GeneradorReal(Generador):
    """Stable Diffusion 1.5 + UNet Diffusion-DPO + LoRA C. Necesita torch, diffusers y peft."""

    modo = "real"

    def __init__(self, ajustes: Ajustes):
        super().__init__()
        self.ajustes = ajustes
        self.pipe = None
        self.dispositivo = "cpu"
        self.error: str | None = None

    def iniciar(self) -> None:
        # Cargar tarda unos segundos: se hace en segundo plano para que la web abra al instante
        # (mientras tanto /api/health responde "cargando").
        threading.Thread(target=self._cargar, name="carga-modelo", daemon=True).start()

    def _cargar(self) -> None:
        inicio = time.perf_counter()
        try:
            self.pipe = self._cargar_pipeline()
            self.estado = "listo"
            log.info("Modelo listo en %.1f s (dispositivo: %s)", time.perf_counter() - inicio, self.dispositivo)
        except Exception as exc:  # noqa: BLE001 - se informa y la web muestra "no disponible"
            self.estado = "error"
            self.error = str(exc)
            log.exception("No se pudo cargar el modelo: %s", exc)

    def _cargar_pipeline(self):
        import torch
        from diffusers import StableDiffusionPipeline, UNet2DConditionModel

        a = self.ajustes
        if a.dispositivo == "auto":
            self.dispositivo = "cuda" if torch.cuda.is_available() else "cpu"
        else:
            self.dispositivo = a.dispositivo
        self.gpu = self.dispositivo.startswith("cuda")
        if not self.gpu:
            log.warning("No hay GPU CUDA: se usará la CPU y cada imagen puede tardar varios minutos.")
        dtype = torch.float16 if self.gpu else torch.float32

        pipe = StableDiffusionPipeline.from_pretrained(
            a.modelo_base, torch_dtype=dtype, safety_checker=None, requires_safety_checker=False
        )
        if a.unet_dpo:
            carpeta = Path(a.unet_dpo).expanduser()
            # Un id de Hugging Face (o una copia local del repo) guarda la UNet en la subcarpeta "unet".
            subcarpeta = None if (carpeta / "config.json").is_file() else "unet"
            pipe.unet = UNet2DConditionModel.from_pretrained(a.unet_dpo, subfolder=subcarpeta, torch_dtype=dtype)

        lora = Path(a.lora).expanduser()
        if not lora.exists():
            raise FileNotFoundError("No se encontró la carpeta del adaptador LoRA indicada en KANTU_LORA.")
        if (lora / "adapter_config.json").is_file():
            # Adaptador guardado con PEFT (unet.save_pretrained): se aplica a la UNet y se fusiona.
            from peft import PeftModel

            pipe.unet = PeftModel.from_pretrained(pipe.unet, str(lora)).merge_and_unload()
        else:
            # Adaptador en formato diffusers (pipe.save_lora_weights).
            pipe.load_lora_weights(str(lora))
            pipe.fuse_lora()

        pipe = pipe.to(self.dispositivo)
        pipe.set_progress_bar_config(disable=True)
        return pipe

    def _generar(self, peticion: Peticion) -> Image.Image:
        import torch

        generador = torch.Generator(device=self.dispositivo).manual_seed(peticion.semilla)
        try:
            with torch.inference_mode():
                salida = self.pipe(
                    prompt=peticion.prompt,
                    negative_prompt=peticion.negativo or None,
                    num_inference_steps=peticion.pasos,
                    guidance_scale=peticion.cfg,
                    width=peticion.ancho,
                    height=peticion.alto,
                    generator=generador,
                )
        except torch.cuda.OutOfMemoryError as exc:
            torch.cuda.empty_cache()
            raise GeneracionFallida("La GPU se quedó sin memoria.") from exc
        return salida.images[0]


def crear_generador(ajustes: Ajustes) -> Generador:
    if ajustes.modo == "real":
        return GeneradorReal(ajustes)
    return GeneradorPrueba(retraso=ajustes.retraso_prueba)
