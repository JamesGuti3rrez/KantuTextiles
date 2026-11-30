# Kantu Textiles · Generador de motivos de Sikka

Web para que **Kantu Textiles** (empresa ficticia, Gamarra, Lima) genere propuestas de motivos textiles inspirados en los tejidos de **Sikka (Indonesia)** con el modelo **MotifLoRA-Sikka C** (Stable Diffusion 1.5 Diffusion-DPO + adaptador LoRA C).

> Son propuestas preliminares generadas por IA, no piezas tradicionales auténticas ni diseños listos para producción.

## Estructura

```
frontend/              La web (HTML, CSS y JavaScript, sin dependencias)
backend/
  app/
    main.py            API FastAPI y servidor de la web
    generador.py       Modo prueba (sin GPU) y modo real (Stable Diffusion + LoRA C)
    almacen.py         Imágenes generadas, registro de parámetros y Mis diseños
    catalogo.py        Lectura de categorias.json
    config.py          Ajustes (backend/.env)
  categorias.json      Las 7 categorías y sus prompts
  .env.example         Plantilla de configuración
  probar_modelo.py     Prueba el modelo desde la terminal, sin la web
  tests/               Pruebas automáticas (pytest)
docs/
  GUIA_COMPANERO.md    Paso a paso para levantar el modelo real en la laptop con GPU
```

## Arranque rápido (modo prueba, sin GPU)

Sirve para trabajar la web en cualquier PC: el backend dibuja imágenes de ejemplo.

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate     ·     Linux/WSL: source .venv/bin/activate
pip install -r backend/requirements.txt
python -m uvicorn backend.app.main:app --port 8000
```

Abre http://127.0.0.1:8000. En modo prueba, Resultados muestra el aviso «Modo de prueba: imágenes de ejemplo».

## Modo real (con el modelo)

Se usa en el equipo con GPU NVIDIA donde está el LoRA C. Los pasos completos, incluido cómo abrir la web desde otra PC con un túnel gratuito, están en **[docs/GUIA_COMPANERO.md](docs/GUIA_COMPANERO.md)**.

Resumen: copiar `backend/.env.example` a `backend/.env`, poner `KANTU_MODO=real` y la ruta del LoRA en `KANTU_LORA`, y arrancar igual que arriba.

## API

| Método | Ruta | Uso |
|---|---|---|
| GET | `/api/health` | Estado del generador: `cargando`, `listo` o `error` |
| GET | `/api/categories` | Las 7 categorías (nombre, descripción, tipo y fotos de referencia) |
| GET | `/api/models` | Modelo y ajustes de inferencia activos |
| POST | `/api/generate` | Genera **una** imagen 512×512 |
| GET | `/api/designs` | Mis diseños |
| POST | `/api/designs` | Guarda una imagen en Mis diseños |
| DELETE | `/api/designs/{id}` | Quita un diseño |

Documentación interactiva: `/api/docs`.

Ejemplo de solicitud:

```json
POST /api/generate
{ "category": "ruha", "style": "equilibrado" }
```

`style` puede ser `fiel`, `equilibrado` o `creativo`. Para uso técnico también se aceptan `seed`, `steps` (10–60) y `guidance_scale` (1–15). La web pide las propuestas una por una para mostrar el avance real.

Respuesta:

```json
{ "id": "…", "category": "ruha", "category_name": "Ruha", "style": "equilibrado", "seed": 1000,
  "width": 512, "height": 512, "model": "MotifLoRA-Sikka-C",
  "image_url": "/generadas/imagenes/….png", "created_at": "2026-11-29T22:10:00+00:00" }
```

## Decisiones respecto al documento de especificaciones

- **Parámetros reproducibles (RF-05):** la empresa no ve archivos técnicos. El servidor guarda automáticamente en `backend/datos/registro.jsonl` una línea por imagen con categoría, prompt, semilla, pasos, CFG, modelo y fecha.
- **Estilo en lugar de CFG:** la web ofrece «Fiel al motivo», «Equilibrado» y «Más creativo», que corresponden a CFG 10, 7,5 y 5. Solo 7,5 está validado: los otros dos se ajustan en `backend/.env`.
- **Prompts:** el de *burung* es el del experimento 07. Los otros seis son **provisionales** hasta copiar los exactos en `backend/categorias.json`.
- **Retención:** se conservan las últimas 300 imágenes generadas (`KANTU_MAX_IMAGENES`). Los diseños guardados no se borran.
- **Seguridad:** se genera una imagen a la vez, hay un límite de solicitudes por minuto y una clave de acceso opcional (`KANTU_CLAVE`). Los errores nunca muestran rutas ni detalles internos.

## Fotos de referencia

Coloca hasta 4 fotos reales por motivo en `backend/referencias/<id>/`, por ejemplo `backend/referencias/ruha/1.jpg`. Se muestran en Categorías y en Crear propuesta con la etiqueta «Tejido real». Sin fotos, se ve un recuadro de «pendiente».

## Pruebas

```bash
pip install -r backend/requirements-dev.txt
python -m pytest
```

Cubren la API en modo prueba (validación, errores, límites, retención, Mis diseños y clave) y la carga del modo real con módulos simulados, así que no necesitan GPU.
