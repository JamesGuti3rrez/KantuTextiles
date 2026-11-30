# Guía para levantar la web con el modelo real

Esta guía es para quien tiene el modelo **MotifLoRA-Sikka C** y la GPU: la laptop con WSL2 Ubuntu, RTX 5060 y el proyecto `ModelosGenerativos`.

Al terminar, la web de Kantu genera imágenes reales con el LoRA C, y se puede abrir desde la misma laptop o, con un enlace temporal, desde otra PC.

---

## 1. Descargar el proyecto (en WSL)

```bash
cd ~/proyectos
git clone https://github.com/JamesGuti3rrez/KantuTextiles.git
cd KantuTextiles
```

## 2. Usar tu entorno de Python actual

Ese entorno ya tiene `torch`, `diffusers`, `peft` y `transformers`. Solo hay que agregar el servidor web, que no toca esas librerías:

```bash
source ~/proyectos/ModelosGenerativos/.venv/bin/activate
pip install -r backend/requirements.txt
```

> Si prefieres un entorno nuevo: `python -m venv .venv && source .venv/bin/activate`, luego `pip install -r backend/requirements.txt -r backend/requirements-modelo.txt`. Instala `torch` con CUDA según https://pytorch.org.

## 3. Configurar

```bash
cp backend/.env.example backend/.env
nano backend/.env
```

Cambia como mínimo:

```ini
KANTU_MODO=real
KANTU_LORA=/home/ronaldo/modelos/generativos/lora/piloto_prompts_descriptivos/20261127_144344/mejor
```

Revisa también que **el modelo base y la UNet DPO sean exactamente los del entrenamiento**:

```ini
KANTU_MODELO_BASE=stable-diffusion-v1-5/stable-diffusion-v1-5
KANTU_UNET_DPO=mhdang/dpo-sd1.5-text2image-v1
```

- Aceptan un id de Hugging Face o una **carpeta local**.
- Si en el entrenamiento cargaste los pesos de `/home/ronaldo/modelos/generativos/` sin internet, puedes:
  - Poner aquí esas carpetas.
  - O usar la caché de Hugging Face sin conexión, agregando antes de arrancar: `export HF_HOME=<tu carpeta de caché>` y `export HF_HUB_OFFLINE=1`.
- Si no usaste la UNet de Diffusion-DPO por separado, deja `KANTU_UNET_DPO=` vacío.

## 4. Poner los prompts exactos del experimento 07

Abre `backend/categorias.json`:

- El prompt de **burung** es el del notebook 07, el que aparece en la imagen de resultados.
- Los otros 6 son **provisionales**: reemplázalos por los exactos y cambia `"prompt_confirmado": false` a `true`.

Si no se cambian, el servidor lo recuerda al arrancar en modo real.

> Si en la inferencia usabas un prompt negativo, ponlo en `KANTU_NEGATIVO` dentro de `backend/.env`.

## 5. Probar el modelo sin la web

```bash
python -m backend.probar_modelo --semilla 1000
```

Genera una imagen por motivo en `backend/datos/prueba_modelo/` e indica cuánto tarda cada una.

**Compáralas con tu app Gradio usando la misma semilla (1000), 30 pasos y CFG 7,5.** Deberían ser iguales o muy parecidas.

Si no lo son, la diferencia está en cómo se carga el pipeline: scheduler, tipo de datos, escala del LoRA u otra opción. Todo eso está en una sola función, `_cargar_pipeline`, dentro de `backend/app/generador.py`. Cópiale lo que haga tu `app/motiflora_app.py`.

La función ya reconoce los dos formatos de LoRA:
- Carpeta con `adapter_config.json` (guardado con PEFT): se aplica a la UNet y se fusiona.
- Formato de diffusers (`pipe.save_lora_weights`): se carga con `load_lora_weights`.

## 6. Arrancar la web

```bash
python -m uvicorn backend.app.main:app --host 0.0.0.0 --port 8000
```

- Abre **http://localhost:8000** en el navegador de Windows (WSL2 comparte `localhost`).
- Mientras el modelo carga (unos 11 s), el botón dice «Preparando el generador…».
- La terminal muestra cada imagen generada y cuánto tardó.
- Para detenerlo: `Ctrl + C`.

## 7. Abrir la web desde otra PC (opcional, gratis)

Se usa un **túnel rápido de Cloudflare**: no requiere cuenta ni dominio. La dirección cambia cada vez que lo arrancas.

1. Instala `cloudflared` (solo la primera vez):
   ```bash
   wget -q https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64.deb
   sudo dpkg -i cloudflared-linux-amd64.deb
   ```
2. **Pon una clave** de al menos 8 caracteres en `backend/.env`, para que solo el equipo pueda generar, y reinicia el servidor:
   ```ini
   KANTU_CLAVE=una-clave-que-elijan
   ```
3. Con el servidor corriendo, en **otra terminal**:
   ```bash
   cloudflared tunnel --url http://localhost:8000
   ```
4. Aparecerá una dirección como `https://palabras-al-azar.trycloudflare.com`. Compártela: al abrirla, la web pide la clave una sola vez.

La web funciona mientras la laptop esté encendida y las dos terminales (servidor y túnel) sigan abiertas.

## 8. Fotos de referencia (opcional)

Copia hasta 4 fotos reales de cada motivo en `backend/referencias/<id>/`, por ejemplo `backend/referencias/burung/1.jpg`. Aparecen en Categorías y en Crear propuesta con la etiqueta «Tejido real».

## 9. Dónde queda cada cosa

| Qué | Dónde |
|---|---|
| Imágenes generadas (se conservan las últimas 300) | `backend/datos/imagenes/` |
| Diseños que la empresa guardó | `backend/datos/guardadas/` |
| **Registro de parámetros de cada imagen** (categoría, prompt, semilla, pasos, CFG, modelo, fecha, duración) | `backend/datos/registro.jsonl` |

Para repetir una imagen exacta, busca su línea en `registro.jsonl` y usa la misma semilla, pasos y CFG.

## 10. Cómo se traduce lo que elige la empresa

| En la web | Al modelo |
|---|---|
| Motivo | prompt de `categorias.json` |
| ¿Cuántas propuestas? 4 / 8 / 12 / 16 | Esa cantidad de imágenes, una tras otra, con semillas aleatorias |
| Estilo **Equilibrado** | CFG 7,5 (validado) |
| Estilo **Fiel al motivo** | CFG 10 (**por validar**: `KANTU_CFG_FIEL`) |
| Estilo **Más creativo** | CFG 5 (**por validar**: `KANTU_CFG_CREATIVO`) |
| — | 30 pasos y 512×512 (`KANTU_PASOS`) |

Si con 10 o 5 los resultados no salen bien, cambia esos valores en `backend/.env` y reinicia el servidor.

## 11. Problemas frecuentes

| Síntoma | Qué revisar |
|---|---|
| La web dice «El generador no está disponible» | Mira la terminal del servidor: ahí está el error real, por ejemplo una ruta de LoRA mal escrita o un modelo que no encuentra sin internet. |
| `CUDA out of memory` | Cierra otros procesos que usen la GPU, como notebooks o la app Gradio. El servidor genera una imagen a la vez. |
| `Address already in use` | El puerto 8000 está ocupado: usa `--port 8001` y abre esa dirección. |
| Cambié prompts o `.env` y no se nota | Reinicia el servidor con `Ctrl + C` y vuelve a arrancarlo. |
| La dirección del túnel dejó de funcionar | Cambia cada vez que se reinicia `cloudflared`: comparte la nueva. |

## 12. Pruebas automáticas (opcional)

```bash
pip install -r backend/requirements-dev.txt
python -m pytest
```

No necesitan GPU. Comprueban la API y la carga del modelo con módulos simulados.
