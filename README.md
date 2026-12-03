# Kantu Textiles · Generador de motivos de Sikka

Web para que **Kantu Textiles** (empresa ficticia, Gamarra, Lima) genere propuestas de motivos textiles inspirados en los tejidos de **Sikka (Indonesia)** con el modelo **MotifLoRA-Sikka C_v3**: Stable Diffusion 1.5 Diffusion-DPO más un adaptador LoRA.

Tiene dos modalidades:
- **Libre**, a partir del texto de cada motivo.
- **Guiada por plantilla** (img2img), para los motivos geométricos.

> Son propuestas preliminares generadas por IA, no piezas tradicionales auténticas ni diseños listos para producción.

## Estructura

```
frontend/                  La web (HTML, CSS y JavaScript, sin dependencias)
  js/config.js             URL del backend ('' = mismo servidor; Vercel lo regenera)
backend/
  app/
    main.py                Crea la app FastAPI: middlewares, errores, rutas y web estática
    config.py              Ajustes KANTU_* (backend/.env)
    seguridad.py           Clave opcional, límite por IP, propietario de Mis diseños
    api/                   v1.py (contrato /api/v1), legado.py (/api/* antiguo), esquemas.py
    servicios/generacion.py  Valida → turno de GPU → motor → almacén
    modelos/               base.py (interfaz Motor), registro.py, sd15_lora_dpm.py (C_v3), prueba.py
    plantillas.py          Plantillas de la modalidad guiada (sha256 verificado)
    almacen.py             Imágenes, metadatos, registro y Mis diseños
    catalogo.py            categorias.json
  modelos.json             Registro de modelos (sin rutas absolutas)
  categorias.json          Las 7 categorías y sus prompts exactos de C_v3
  .env.example             Plantilla de configuración
  probar_modelo.py         Verifica el modelo desde la terminal (--comparar, --lote)
  tests/                   Pruebas automáticas
scripts/construir_frontend.py  Build estático para Vercel (dist/)
docs/
  GUIA_COMPANERO.md        Paso a paso para levantar el modelo real en la laptop con GPU
  INTEGRACION_MODELO.md    Arquitectura, API, límites, cambio de modelo, Vercel, seguridad, Modal
vercel.json  .vercelignore
```

## Arranque rápido (modo prueba, sin GPU)

Sirve para trabajar la web en cualquier PC: el backend dibuja imágenes de ejemplo.

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate     ·     Linux/WSL: source .venv/bin/activate
pip install -r backend/requirements.txt
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

Abre http://127.0.0.1:8000. En modo prueba, Resultados muestra el aviso «Modo de prueba: imágenes de ejemplo».

## Modo real (con el modelo)

Se usa en el equipo con GPU NVIDIA donde están los pesos de C_v3. Los pasos completos están en **[docs/GUIA_COMPANERO.md](docs/GUIA_COMPANERO.md)**.

Resumen:
1. Copiar `backend/.env.example` a `backend/.env`.
2. Poner `KANTU_MODO=real`, `KANTU_RAIZ_MODELOS`, `KANTU_HF_HOME` y `KANTU_PLANTILLAS`.
3. Arrancar como arriba, siempre en `127.0.0.1`.

## Despliegue de la web (Vercel)

`vercel.json` ya define el build, que no instala nada: `python3 scripts/construir_frontend.py` → `dist/`.

- La variable `KANTU_API_URL` indica la URL https del backend.
- Sin ella, la web se publica y muestra «La generación está temporalmente no disponible».
- Ver [docs/INTEGRACION_MODELO.md §7](docs/INTEGRACION_MODELO.md).

## API

Contrato versionado en `/api/v1`: salud, modelo, categorías, plantillas, `generaciones/libre`, `generaciones/guiada` y diseños. Está documentado en [docs/INTEGRACION_MODELO.md §3](docs/INTEGRACION_MODELO.md) y de forma interactiva en `/api/docs`.

Las rutas antiguas `/api/*` se mantienen temporalmente por compatibilidad.

```json
POST /api/v1/generaciones/guiada
{ "categoria": "medeng_talin", "plantilla": "medeng_talin_B", "semilla": 1000 }
```

## Decisiones

- **Parámetros reproducibles (RF-05):**
  - Cada imagen guarda sus metadatos completos (modelo y versión, modalidad, prompt, semilla, pasos, CFG, strength, plantilla y su sha256) en un `.json`, en `registro.jsonl` y dentro del propio PNG.
  - La web los muestra en «Ver en grande».
- **Valores validados por defecto** (30 pasos, CFG 7,5, strength 0,80). Las opciones avanzadas permiten cambiarlos dentro de un rango; si se cambian, la web avisa «Parámetros no validados experimentalmente».
- **Guiada solo en motivos geométricos:** son los únicos con plantillas validadas en el experimento 24.
- **Seguridad:**
  - Una imagen a la vez en la GPU y una cola corta (503 «ocupado»).
  - Límite por IP y clave opcional (`KANTU_CLAVE`).
  - Mis diseños separados por navegador.
  - Los errores nunca muestran rutas internas.
  - **No está listo para producción pública:** ver [docs/INTEGRACION_MODELO.md §8](docs/INTEGRACION_MODELO.md).

## Fotos de referencia

Coloca hasta 4 fotos reales por motivo en `backend/referencias/<id>/`, por ejemplo `backend/referencias/ruha/1.jpg`. Se muestran en Categorías y en Crear propuesta con la etiqueta «Tejido real». Sin fotos, se ve un recuadro de «pendiente».

## Pruebas

```bash
pip install -r backend/requirements-dev.txt
python -m pytest          # sin GPU: contrato v1, validaciones, seguridad, registro, compatibilidad
python -m pytest -m gpu   # con GPU y backend/.env en modo real: carga C_v3 y genera
```
