import csv
import hashlib
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from backend.app.config import Ajustes  # noqa: E402
from backend.app.main import create_app  # noqa: E402
from backend.app.modelos.registro import cargar_registro  # noqa: E402

PLANTILLAS_PRUEBA = [("medeng_talin", "A"), ("medeng_talin", "B"), ("sese_weor", "A")]


def crear_plantillas(raiz: Path, casos=PLANTILLAS_PRUEBA) -> Path:
    """Estructura como la del experimento 24: plantillas/*.png + tablas/plantillas.csv con sha256."""
    carpeta, tablas = raiz / "plantillas", raiz / "tablas"
    carpeta.mkdir(parents=True)
    tablas.mkdir()
    filas = []
    for i, (clase, variante) in enumerate(casos):
        im = Image.new("L", (128, 128), 40)
        ImageDraw.Draw(im).ellipse([20 + i * 5, 20, 100, 100], outline=225, width=3)
        ruta = carpeta / f"{clase}_{variante}.png"
        im.resize((512, 512), Image.Resampling.NEAREST).convert("RGB").save(ruta)
        filas.append({"clase": clase, "plantilla": variante, "descripcion": f"plantilla {variante} de {clase}",
                      "rasgo_documentado": "", "archivo": f"/ruta/original/{ruta.name}",
                      "sha256": hashlib.sha256(ruta.read_bytes()).hexdigest()})
    with (tablas / "plantillas.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(filas[0]))
        w.writeheader()
        w.writerows(filas)
    return carpeta


@pytest.fixture
def ajustes(tmp_path):
    frontend = tmp_path / "frontend"
    frontend.mkdir()
    (frontend / "index.html").write_text("<!doctype html><title>Kantu</title>", encoding="utf-8")
    return Ajustes(modo="prueba", carpeta_datos=tmp_path / "datos", carpeta_referencias=tmp_path / "referencias",
                   carpeta_frontend=frontend, retraso_prueba=0, max_imagenes=50,
                   plantillas=crear_plantillas(tmp_path / "exp24"))


@pytest.fixture
def espec(ajustes):
    return cargar_registro(ajustes.archivo_modelos)["c_v3"]


@pytest.fixture
def cliente(ajustes):
    with TestClient(create_app(ajustes)) as c:
        yield c
