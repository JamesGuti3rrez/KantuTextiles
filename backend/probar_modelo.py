"""Prueba el modelo real desde la terminal, sin abrir la web.

Usa la configuración de backend/.env (KANTU_MODO=real) y el modelo activo del registro.

Uso (desde la carpeta del repo, con el .venv que tiene torch/diffusers):
    python -m backend.probar_modelo                                   # 1 imagen libre por categoría (semilla 1000)
    python -m backend.probar_modelo --categoria ruha --semilla 1000
    python -m backend.probar_modelo --modalidad guiada --plantilla medeng_talin_B
    python -m backend.probar_modelo --comparar                        # reproducibilidad frente a los notebooks 19 y 24

--comparar genera con las semillas de referencia y compara píxel a píxel con las imágenes guardadas por los
notebooks (solo las lee): libre frente al notebook 19 (C_descriptivo) y al 24 (libre_C_v3), y guiada con
strength 0,80 frente al 24 (guiada_C_v3). Los notebooks generaron por lotes en fp16, así que se espera una
diferencia pequeña (~2–3/255); el criterio es diferencia absoluta media <= 3,0. Además comprueba que la misma
semilla da exactamente la misma imagen, y mide tiempo por imagen y VRAM. El informe (resumen.json, mosaicos)
se escribe en KANTU_CARPETA_DATOS/verificacion/<fecha>/, nunca en las carpetas de los experimentos.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from .app.catalogo import Catalogo
from .app.config import cargar_ajustes
from .app.modelos.base import PeticionMotor
from .app.modelos.registro import crear_motor, resolver
from .app.plantillas import Plantillas

RES24 = "${KANTU_RAIZ_MODELOS}/resultados/img2img_plantillas/20261202_225046/muestras"
REFERENCIAS = {
    "libre_nb19": "${KANTU_RAIZ_MODELOS}/resultados/linea_base_c_v3/20261129_201632/muestras/descriptivo/C_descriptivo_{categoria}_s{semilla}.png",
    "libre_nb24": RES24 + "/libre_C_v3/{categoria}_s{semilla}.png",
    "guiada_nb24": RES24 + "/guiada_C_v3/{plantilla}_st{st}_s{semilla}.png",
}
UMBRAL_MEDIA = 3.0


def diferencia(a: Image.Image, b: Image.Image) -> tuple[float, int]:
    x = np.asarray(a.convert("RGB")).astype(np.int16)
    y = np.asarray(b.convert("RGB")).astype(np.int16)
    d = np.abs(x - y)
    return float(d.mean()), int(d.max())


def mosaico(filas: list[tuple[str, Image.Image, Image.Image]], destino: Path) -> None:
    lado = 192
    img = Image.new("RGB", (lado * 3, (lado + 16) * len(filas)), (250, 245, 240))
    dib = ImageDraw.Draw(img)
    for i, (titulo, ref, nuestra) in enumerate(filas):
        y = i * (lado + 16)
        dif = np.abs(np.asarray(ref.convert("RGB")).astype(np.int16) - np.asarray(nuestra).astype(np.int16))
        mapa = Image.fromarray(np.clip(dif * 8, 0, 255).astype(np.uint8))
        for j, im in enumerate((ref, nuestra, mapa)):
            img.paste(im.resize((lado, lado)), (j * lado, y + 16))
        dib.text((4, y + 2), f"{titulo}   [referencia | backend | diferencia x8]", fill=(60, 20, 20))
    img.save(destino)


def lote_libre(motor, categoria: str, semillas: list[int]) -> list[Image.Image]:
    """= libre() del notebook 24 / muestrear() del notebook 19: varias semillas en UN lote (solo verificación)."""
    import torch
    dev, v = motor.dispositivo, motor.espec.validado
    sched = motor._DPMS.from_config(motor.sched_config)
    sched.set_timesteps(int(v["pasos"]), device=dev)
    with torch.no_grad():
        ruido = torch.cat([torch.randn((1, 4, motor.lat, motor.lat), generator=torch.Generator().manual_seed(s))
                           for s in semillas]).to(dev)
        lat = ruido * sched.init_noise_sigma
        n = len(semillas)
        cond = torch.cat([motor.emb_vacio.expand(n, -1, -1), motor.emb[categoria].unsqueeze(0).expand(n, -1, -1)])
        for t in sched.timesteps:
            x = sched.scale_model_input(torch.cat([lat, lat]), t)
            with torch.autocast("cuda", dtype=torch.float16):
                eps = motor.unet(x, t, encoder_hidden_states=cond).sample.float()
            u, c = eps.chunk(2)
            lat = sched.step(u + float(v["cfg"]) * (c - u), t, lat).prev_sample
        imgs = []
        for i in range(n):
            y = motor.vae.decode((lat[i:i + 1] / motor.sf).to(torch.float16)).sample
            imgs.append(Image.fromarray(((y[0].float().clamp(-1, 1) + 1) * 127.5).round().to(torch.uint8)
                                        .permute(1, 2, 0).cpu().numpy()))
    return imgs


def verificar_lote(motor, catalogo, ajustes, salida: Path) -> int:
    variables = ajustes.variables()
    filas = []
    print("\n— En lote de 3 (como el notebook 24) frente a libre_C_v3 —")
    for cat in ("medeng_laa_waler", "medeng_talin", "medeng_turan_rua", "sese_weor"):
        semillas = [1000, 1001, 1002]
        for s, img in zip(semillas, lote_libre(motor, cat, semillas)):
            ref = Image.open(resolver(REFERENCIAS["libre_nb24"], variables).format(categoria=cat, semilla=s))
            media, maxima = diferencia(ref, img)
            filas.append({"lote": 3, "referencia": "nb24", "caso": f"{cat}_s{s}", "dif_media": round(media, 3), "dif_max": maxima})
            print(f"  lote 3   {cat}_s{s:<6} dif media {media:5.2f} · máx {maxima}")
    print("\n— En lote de 10 (como el notebook 19) frente a C_descriptivo —")
    for cat in ("medeng_talin", "medeng_turan_rua", "burung"):
        semillas = list(range(1000, 1010))
        for s, img in zip(semillas, lote_libre(motor, cat, semillas)):
            ref = Image.open(resolver(REFERENCIAS["libre_nb19"], variables).format(categoria=cat, semilla=s))
            media, maxima = diferencia(ref, img)
            filas.append({"lote": 10, "referencia": "nb19", "caso": f"{cat}_s{s}", "dif_media": round(media, 3), "dif_max": maxima})
            if s <= 1002:
                print(f"  lote 10  {cat}_s{s:<6} dif media {media:5.2f} · máx {maxima}")
    peor = max(f["dif_media"] for f in filas)
    media_global = float(np.mean([f["dif_media"] for f in filas]))
    (salida / "verificacion_lote.json").write_text(json.dumps({"dif_media_global": round(media_global, 3), "peor": peor,
                                                              "casos": filas}, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"\nEn lote: dif media global {media_global:.3f} · peor {peor:.3f} ({len(filas)} imágenes) · informe {salida}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Genera imágenes de prueba con el modelo real.")
    ap.add_argument("--categoria", help="id de la categoría (por defecto, todas)")
    ap.add_argument("--semilla", type=int, default=1000)
    ap.add_argument("--modalidad", choices=["libre", "guiada"], default="libre")
    ap.add_argument("--plantilla", help="id de la plantilla (modalidad guiada), p. ej. medeng_talin_B")
    ap.add_argument("--strength", type=float)
    ap.add_argument("--comparar", action="store_true", help="compara con las imágenes de referencia de los notebooks")
    ap.add_argument("--semillas", default="1000,1001,1002", help="semillas para --comparar")
    ap.add_argument("--lote", action="store_true",
                    help="verificación: genera EN LOTE como los notebooks (3 semillas = nb24, 10 = nb19) y compara")
    a = ap.parse_args()

    ajustes = cargar_ajustes()
    if ajustes.modo != "real":
        print("Configura KANTU_MODO=real en backend/.env antes de probar el modelo.")
        return 1
    catalogo = Catalogo(ajustes.archivo_categorias, ajustes.carpeta_referencias)
    plantillas = Plantillas(ajustes.plantillas, ajustes.manifiesto_plantillas)
    print(f"Plantillas íntegras: {len(plantillas)}" + (f" · descartadas: {plantillas.problemas}" if plantillas.problemas else ""))

    import torch
    print(f"Cargando el modelo {ajustes.modelo_activo}…")
    motor = crear_motor(ajustes)
    motor.iniciar(catalogo.prompts(), en_segundo_plano=False)
    if motor.estado != "listo":
        print(f"No se pudo cargar el modelo: {motor.error}")
        return 1
    print(f"Modelo listo en {motor.carga_s} s · {json.dumps(motor.info(), ensure_ascii=False)}")
    v = motor.espec.validado

    def generar(modalidad, cat, semilla, plantilla=None, strength=None):
        c = catalogo.obtener(cat)
        p = PeticionMotor(modalidad=modalidad, categoria=c.id, prompt=c.prompt, semilla=semilla, pasos=int(v["pasos"]),
                          cfg=float(v["cfg"]), strength=strength,
                          plantilla=plantillas.imagen(plantilla) if plantilla else None)
        torch.cuda.synchronize()
        t = time.perf_counter()
        r = motor.generar(p)
        torch.cuda.synchronize()
        return r, time.perf_counter() - t

    salida = ajustes.carpeta_datos / "verificacion" / datetime.now().strftime("%Y%m%d_%H%M%S")
    salida.mkdir(parents=True, exist_ok=True)

    if a.lote:
        return verificar_lote(motor, catalogo, ajustes, salida)

    if not a.comparar:
        cats = [c.id for c in catalogo if not a.categoria or c.id == a.categoria]
        for cat in cats:
            pl = None
            if a.modalidad == "guiada":
                pl = plantillas.obtener(a.plantilla or "")
                if pl is None or pl.categoria != cat:
                    continue
            r, dt = generar(a.modalidad, cat, a.semilla, pl, a.strength or float(v["strength"]) if pl else None)
            archivo = salida / f"{cat}_{a.modalidad}{'_' + pl.id if pl else ''}_s{a.semilla}.png"
            r.imagen.save(archivo)
            print(f"  {cat:<18} {dt:5.2f} s  ->  {archivo}")
        return 0

    semillas = [int(s) for s in a.semillas.split(",")]
    variables = ajustes.variables()
    filas, mos = [], {"libre_nb19": [], "libre_nb24": [], "guiada_nb24": []}
    tiempos = {"libre": [], "guiada": []}
    torch.cuda.reset_peak_memory_stats()

    def comparar(grupo, ref_ruta, r, dt, etiqueta, modalidad):
        ref_ruta = Path(ref_ruta)
        tiempos[modalidad].append(dt)
        if not ref_ruta.is_file():
            filas.append({"grupo": grupo, "caso": etiqueta, "estado": "sin_referencia"})
            return
        ref = Image.open(ref_ruta)
        media, maxima = diferencia(ref, r.imagen)
        ok = media <= UMBRAL_MEDIA
        filas.append({"grupo": grupo, "caso": etiqueta, "dif_media": round(media, 3), "dif_max": maxima,
                      "ok": ok, "segundos": round(dt, 2), **({"extra": r.extra} if r.extra else {})})
        r.imagen.save(salida / f"{grupo}_{etiqueta}.png")
        if len(mos[grupo]) < 12:
            mos[grupo].append((f"{grupo} {etiqueta} · dif {media:.2f}", ref, r.imagen))
        print(f"  {grupo:<12} {etiqueta:<34} dif media {media:5.2f} · máx {maxima:3d} · {dt:4.2f} s  {'OK' if ok else 'REVISAR'}")

    print("\n— Libre frente al notebook 19 (C_descriptivo, paso 600) —")
    for cat in [c.id for c in catalogo]:
        for s in semillas:
            r, dt = generar("libre", cat, s)
            comparar("libre_nb19", resolver(REFERENCIAS["libre_nb19"], variables).format(categoria=cat, semilla=s),
                     r, dt, f"{cat}_s{s}", "libre")
    print("\n— Libre frente al notebook 24 (libre_C_v3) —")
    for cat in sorted(plantillas.categorias()):
        for s in semillas:
            r, dt = generar("libre", cat, s)
            comparar("libre_nb24", resolver(REFERENCIAS["libre_nb24"], variables).format(categoria=cat, semilla=s),
                     r, dt, f"{cat}_s{s}", "libre")
    print("\n— Guiada (strength 0,80) frente al notebook 24 (guiada_C_v3) —")
    st = float(v["strength"])
    for pl in plantillas.listar():
        for s in semillas:
            r, dt = generar("guiada", pl.categoria, s, pl, st)
            comparar("guiada_nb24", resolver(REFERENCIAS["guiada_nb24"], variables).format(
                plantilla=pl.id, st=f"{int(round(st * 100)):02d}", semilla=s), r, dt, f"{pl.id}_st{int(st * 100)}_s{s}", "guiada")

    print("\n— Determinismo —")
    r1, _ = generar("libre", "ruha", 1000)
    r2, _ = generar("libre", "ruha", 1000)
    pl0 = plantillas.listar()[0] if len(plantillas) else None
    det_libre = np.array_equal(np.asarray(r1.imagen), np.asarray(r2.imagen))
    det_guiada = None
    if pl0:
        g1, _ = generar("guiada", pl0.categoria, 1000, pl0, st)
        g2, _ = generar("guiada", pl0.categoria, 1000, pl0, st)
        det_guiada = np.array_equal(np.asarray(g1.imagen), np.asarray(g2.imagen))
    print(f"  misma semilla → misma imagen: libre {det_libre} · guiada {det_guiada}")

    for grupo, lista in mos.items():
        if lista:
            mosaico(lista, salida / f"mosaico_{grupo}.png")
    comparadas = [f for f in filas if "ok" in f]
    resumen = {
        "modelo": motor.espec.id, "info_motor": motor.info(), "umbral_dif_media": UMBRAL_MEDIA, "semillas": semillas,
        "comparadas": len(comparadas), "correctas": sum(f["ok"] for f in comparadas),
        "sin_referencia": sum(1 for f in filas if f.get("estado") == "sin_referencia"),
        "dif_media_global": round(float(np.mean([f["dif_media"] for f in comparadas])), 3) if comparadas else None,
        "dif_media_peor": max((f["dif_media"] for f in comparadas), default=None),
        "determinismo": {"libre": det_libre, "guiada": det_guiada},
        "segundos_por_imagen": {k: round(float(np.mean(t)), 2) for k, t in tiempos.items() if t},
        "vram_pico_gib": round(torch.cuda.max_memory_allocated() / 2**30, 2),
        "plantillas_descartadas": plantillas.problemas, "casos": filas,
    }
    (salida / "resumen.json").write_text(json.dumps(resumen, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"\n{resumen['correctas']}/{resumen['comparadas']} dentro del umbral · dif media global {resumen['dif_media_global']} · "
          f"peor {resumen['dif_media_peor']} · {resumen['segundos_por_imagen']} s/imagen · VRAM pico {resumen['vram_pico_gib']} GiB")
    print(f"Informe: {salida}")
    todo_ok = resumen["correctas"] == resumen["comparadas"] and det_libre and det_guiada is not False
    return 0 if todo_ok else 2


if __name__ == "__main__":
    sys.exit(main())
