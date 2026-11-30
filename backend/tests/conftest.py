import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from backend.app.config import Ajustes  # noqa: E402
from backend.app.main import create_app  # noqa: E402


@pytest.fixture
def ajustes(tmp_path):
    frontend = tmp_path / "frontend"
    frontend.mkdir()
    (frontend / "index.html").write_text("<!doctype html><title>Kantu</title>", encoding="utf-8")
    return Ajustes(modo="prueba", carpeta_datos=tmp_path / "datos", carpeta_referencias=tmp_path / "referencias",
                   carpeta_frontend=frontend, retraso_prueba=0, max_imagenes=50)


@pytest.fixture
def cliente(ajustes):
    with TestClient(create_app(ajustes)) as c:
        yield c
