# Guía para levantar la web con el modelo real (C_v3)

Esta guía es para quien tiene el modelo **MotifLoRA-Sikka C_v3** y la GPU: la laptop con WSL2 Ubuntu 24.04, una RTX 5060 de 8 GB y el entorno del proyecto `ModelosGenerativos`.

Al terminar, la web de Kantu genera imágenes reales en tu laptop, en las dos modalidades:
- **Libre:** desde el texto de la categoría.
- **Guiada por plantilla:** img2img sobre las plantillas del experimento 24.

Todo funciona **solo en tu equipo**, en `127.0.0.1`. Esta guía no abre puertos ni expone la GPU a internet.

> Los detalles técnicos (contrato de la API, cómo cambiar de modelo, seguridad y migración futura) están en [INTEGRACION_MODELO.md](INTEGRACION_MODELO.md).

---

## 1. Descargar el proyecto (en WSL)

```bash
cd ~/proyectos
git clone https://github.com/JamesGuti3rrez/KantuTextiles.git
cd KantuTextiles
```

## 2. Usar el entorno de Python que ya tienes

El `.venv` de `ModelosGenerativos` ya trae todo lo necesario: torch con CUDA, diffusers, transformers, peft, fastapi y uvicorn. **No instales ni actualices nada.**

```bash
source ~/proyectos/ModelosGenerativos/.venv/bin/activate
```

> **En otro equipo:** crea un entorno nuevo con `pip install -r backend/requirements-modelo.txt`. Ahí están las versiones exactas con las que se verificó C_v3.

## 3. Configurar

```bash
cp backend/.env.example backend/.env
nano backend/.env
```

Cambia `<usuario>` por el tuyo:

```ini
KANTU_MODO=real
KANTU_MODELO_ACTIVO=c_v3
KANTU_RAIZ_MODELOS=/home/<usuario>/modelos/generativos
KANTU_HF_HOME=/home/<usuario>/modelos/generativos/huggingface
KANTU_PLANTILLAS=/home/<usuario>/modelos/generativos/resultados/img2img_plantillas/20261202_225046/plantillas
KANTU_CARPETA_DATOS=/home/<usuario>/datos/kantu
```

Qué hace cada línea:
- **`KANTU_RAIZ_MODELOS`:** desde aquí `backend/modelos.json` encuentra el adaptador: `lora/linea_base_c_v3/20261129_201632/mejor`.
- **`KANTU_HF_HOME`:** caché de Hugging Face con SD 1.5 y la UNet Diffusion-DPO, en las revisiones fijadas. Se usa **sin conexión**: nunca descarga nada.
- **`KANTU_PLANTILLAS`:** las 8 plantillas PNG. Su sha256 se comprueba al arrancar con `../tablas/plantillas.csv`.
  - Si una plantilla está alterada, se descarta.
  - Si falta la carpeta, solo queda disponible la modalidad libre.
- **`KANTU_CARPETA_DATOS`:** dónde se guardan las imágenes generadas. Mejor fuera del repositorio.

`backend/.env` está en `.gitignore`. Es el **único** archivo con rutas de tu equipo.

## 4. Probar el modelo sin la web

```bash
python -m backend.probar_modelo --comparar
```

- Carga C_v3.
- Genera las mismas semillas que los notebooks 19 y 24, en libre y en guiada.
- Las compara con las imágenes de referencia, comprueba que la misma semilla da la misma imagen y mide tiempos y VRAM.
- Deja mosaicos y un `resumen.json` en `KANTU_CARPETA_DATOS/verificacion/<fecha>/`.

**Cómo leer el resultado:**
- La web genera **una imagen por llamada**. Los notebooks generaban **por lotes en fp16**, y eso cambia algún píxel.
- La diferencia media suele quedar por debajo de 3/255. En `medeng_talin` puede subir hasta unos 10/255.
- No es un error: las propias referencias del notebook 19 y del 24 difieren entre sí en esa misma magnitud.

Para comprobar que la implementación es **exactamente** la del notebook:

```bash
python -m backend.probar_modelo --lote
```

Repite los lotes con el mismo tamaño que los notebooks. Las 42 imágenes deben dar diferencia 0.

Otras opciones:

```bash
python -m backend.probar_modelo --categoria ruha --semilla 1000
python -m backend.probar_modelo --modalidad guiada --plantilla medeng_talin_B --semilla 1000
```

## 5. Arrancar la web

```bash
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

- Usa siempre `--host 127.0.0.1`, **nunca `0.0.0.0`**: así solo tu equipo puede llamar al servidor.
- Abre **http://127.0.0.1:8000** en el navegador de Windows (WSL2 reenvía `localhost`).
- Mientras el modelo carga (unos 15 s), el botón dice «Preparando el generador…».
- Para detenerlo: `Ctrl + C`.

### Probar la web como se publicará en Vercel (opcional)

En otra terminal:

```bash
KANTU_API_URL=http://127.0.0.1:8000 python3 scripts/construir_frontend.py
python3 -m http.server 5500 --bind 127.0.0.1 -d dist
```

Luego:
- Pon `KANTU_ORIGENES=http://127.0.0.1:5500,http://localhost:5500` en `backend/.env` y reinicia el backend.
- Abre http://127.0.0.1:5500.

## 6. Qué ve la empresa y qué recibe el modelo

| En la web | Al modelo |
|---|---|
| Motivo | Prompt exacto de C_v3 (`categorias.json`, comprobado al arrancar contra `prompts.json` del adaptador) |
| ¿Cuántas propuestas? 4 / 8 / 12 / 16 | Esa cantidad de imágenes, **una tras otra** (nunca en paralelo) |
| Modalidad **Libre** | Texto → imagen, DPM-Solver++, 30 pasos, CFG 7,5 |
| Modalidad **Guiada por plantilla** (solo los 4 motivos geométricos) | img2img sobre la plantilla A o B, strength 0,80 (24 pasos efectivos) |
| Semilla (vacía = aleatoria) | La imagen *i* de la tanda usa semilla + *i* |
| Opciones avanzadas: pasos, CFG, strength | Rango permitido: pasos 10–60, CFG 1–15, strength 0,25–0,95. Fuera de los valores validados, la web muestra «Parámetros no validados experimentalmente» |

Los motivos figurativos (burung, manu_ata_bian, ruha) no tienen plantillas validadas, así que solo admiten la modalidad libre.

## 7. Dónde queda cada cosa

| Qué | Dónde |
|---|---|
| Imágenes generadas (se conservan las últimas 300), con sus metadatos `.json` | `KANTU_CARPETA_DATOS/imagenes/` |
| Diseños guardados en «Mis diseños» | `KANTU_CARPETA_DATOS/guardadas/` |
| Registro de cada imagen (modelo y versión, modalidad, prompt, semilla, pasos, CFG, strength, plantilla y su sha256, duración) | `KANTU_CARPETA_DATOS/registro.jsonl` |
| Metadatos dentro del PNG descargado | Fragmento de texto `kantu` del PNG |

Para repetir una imagen exacta, usa la misma modalidad, plantilla, semilla, pasos, CFG y strength.

## 8. Fotos de referencia (opcional)

Copia hasta 4 fotos reales de cada motivo en `backend/referencias/<id>/`, por ejemplo `backend/referencias/burung/1.jpg`. Aparecen en Categorías y en Crear propuesta con la etiqueta «Tejido real».

## 9. Problemas frecuentes

| Síntoma | Qué revisar |
|---|---|
| La web dice «La generación está temporalmente no disponible» | ¿Está encendido el backend? Mira su terminal: ahí aparece el error real (ruta mal escrita, caché de Hugging Face incompleta, prompts distintos a los del adaptador…). |
| «El generador está ocupado» | Otra pestaña o persona está generando. La web reintenta sola hasta 3 veces. |
| `CUDA out of memory` | Cierra otros procesos que usen la GPU (notebooks, Gradio). El servidor responde con un error claro y sigue funcionando. |
| `Address already in use` | El puerto 8000 está ocupado: usa `--port 8001` y abre esa dirección. |
| Cambié `.env`, `modelos.json` o `categorias.json` y no se nota | Reinicia el servidor. El modelo se carga solo al arrancar. |
| No aparece «Guiada por plantilla» | `KANTU_PLANTILLAS` está vacío, o la terminal avisa que alguna plantilla no coincide con su sha256. |

## 10. Pruebas automáticas

```bash
pip install -r backend/requirements-dev.txt   # instala pytest; pídelo antes si usas un entorno compartido
python -m pytest                              # sin GPU: API, validaciones, seguridad, registro de modelos
python -m pytest -m gpu                       # con GPU: carga C_v3 de verdad y genera
```
