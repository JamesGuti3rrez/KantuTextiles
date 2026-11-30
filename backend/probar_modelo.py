"""Prueba el modelo desde la terminal, sin abrir la web.

Carga Stable Diffusion + LoRA C con la configuración de backend/.env y genera una imagen por categoría
(o solo la indicada) en backend/datos/prueba_modelo/. Sirve para confirmar que la carga y los prompts
funcionan antes de usar la web.

Uso (desde la carpeta del repo, con el .venv que tiene torch/diffusers):
    python -m backend.probar_modelo
    python -m backend.probar_modelo --categoria ruha --semilla 1000
"""
from __future__ import annotations

import argparse
import sys
import time

from .app.catalogo import Catalogo
from .app.config import cargar_ajustes
from .app.generador import GeneradorReal, Peticion


def main() -> int:
    parser = argparse.ArgumentParser(description="Genera imágenes de prueba con el modelo real.")
    parser.add_argument("--categoria", help="id de la categoría (por defecto, todas)")
    parser.add_argument("--semilla", type=int, default=1000)
    parser.add_argument("--estilo", choices=["fiel", "equilibrado", "creativo"], default="equilibrado")
    args = parser.parse_args()

    ajustes = cargar_ajustes()
    if ajustes.modo != "real":
        print("Configura KANTU_MODO=real y KANTU_LORA en backend/.env antes de probar el modelo.")
        return 1
    catalogo = Catalogo(ajustes.archivo_categorias, ajustes.carpeta_referencias)
    categorias = [c for c in catalogo if not args.categoria or c.id == args.categoria]
    if not categorias:
        print(f"No existe la categoría {args.categoria!r}. Opciones: {', '.join(c.id for c in catalogo)}")
        return 1

    print("Cargando el modelo…")
    inicio = time.perf_counter()
    generador = GeneradorReal(ajustes)
    generador._cargar()
    if generador.estado != "listo":
        print(f"No se pudo cargar el modelo: {generador.error}")
        return 1
    print(f"Modelo listo en {time.perf_counter() - inicio:.1f} s (dispositivo: {generador.dispositivo})")

    salida = ajustes.carpeta_datos / "prueba_modelo"
    salida.mkdir(parents=True, exist_ok=True)
    for c in categorias:
        t = time.perf_counter()
        imagen = generador.generar(Peticion(prompt=c.prompt, negativo=ajustes.negativo, semilla=args.semilla,
                                            pasos=ajustes.pasos, cfg=ajustes.cfg_de(args.estilo),
                                            ancho=ajustes.ancho, alto=ajustes.alto))
        archivo = salida / f"{c.id}-{args.estilo}-semilla{args.semilla}.png"
        imagen.save(archivo)
        aviso = "" if c.prompt_confirmado else "   (prompt PROVISIONAL)"
        print(f"  {c.id:<18} {time.perf_counter() - t:5.1f} s  ->  {archivo}{aviso}")
    print("Listo.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
