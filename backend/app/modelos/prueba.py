"""Motor de prueba: dibuja un motivo de ejemplo sin GPU ni modelo.

Solo sirve para desarrollar la web sin GPU y para los tests automáticos. No sustituye al modelo real:
con KANTU_MODO=real nunca se usa (si el modelo real falla, la API responde 503).
"""
from __future__ import annotations

import random
import time
import zlib

from PIL import Image, ImageDraw, ImageFilter, ImageOps

from .base import Motor, PeticionMotor, Resultado


class MotorPrueba(Motor):
    tipo = "prueba"
    FONDOS = [(35, 48, 80), (46, 22, 34), (92, 16, 28), (30, 30, 46), (24, 52, 72)]
    TRAMAS = [(241, 220, 203), (234, 210, 170), (228, 165, 92), (246, 236, 222)]

    def cargar(self) -> None:
        self.gpu = False

    def _generar(self, peticion: PeticionMotor) -> Resultado:
        semilla = (peticion.semilla * 1_000_003) ^ zlib.crc32(peticion.prompt.encode("utf-8"))
        azar = random.Random(semilla)
        lado = int(self.espec.validado.get("resolucion", 512))
        fondo, trama = azar.choice(self.FONDOS), azar.choice(self.TRAMAS)
        if peticion.modalidad == "guiada" and peticion.plantilla is not None:
            # Colorea la plantilla para que se vea que la estructura viene de ella
            gris = ImageOps.grayscale(peticion.plantilla.resize((lado, lado)))
            img = ImageOps.colorize(gris, black=fondo, white=trama).filter(ImageFilter.GaussianBlur(1.2))
        else:
            img = self._rombos(azar, lado, fondo, trama)
        retraso = getattr(self.ajustes, "retraso_prueba", 0)
        if retraso:
            time.sleep(retraso)
        return Resultado(img, {"motor": "prueba"})

    @staticmethod
    def _rombos(azar: random.Random, lado: int, fondo, trama) -> Image.Image:
        acento = azar.choice([(217, 138, 44), (142, 20, 36), (241, 220, 203)])
        img = Image.new("RGB", (lado, lado), fondo)
        dib = ImageDraw.Draw(img)
        paso = azar.choice([64, 80, 96, 128])
        for fila, y in enumerate(range(-paso, lado + paso, paso // 2)):
            desfase = (paso // 2) if fila % 2 else 0
            for x in range(-paso + desfase, lado + paso, paso):
                r = paso // 2 - 4
                dib.polygon([(x, y - r), (x + r, y), (x, y + r), (x - r, y)], outline=trama, width=max(3, paso // 14))
                r2 = r // 2
                dib.polygon([(x, y - r2), (x + r2, y), (x, y + r2), (x - r2, y)], fill=acento)
                if azar.random() < 0.55:
                    dib.rectangle([x - 3, y - r - 6, x + 3, y - r + 2], fill=trama)
        # Bordes "deshilachados" para que se parezca más a un tejido que a un dibujo vectorial
        return img.filter(ImageFilter.GaussianBlur(0.6))
