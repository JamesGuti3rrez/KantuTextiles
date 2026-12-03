# Integración del modelo generativo en Kantu Textiles

Documento técnico: arquitectura, contrato de la API, límites, cómo cambiar de modelo, despliegue y seguridad.

Para levantar el sistema paso a paso, ver [GUIA_COMPANERO.md](GUIA_COMPANERO.md).

## 1. Arquitectura

```
Navegador ──(HTTPS en producción / HTTP en 127.0.0.1)──► FastAPI (backend/app)
  frontend/ (estático)                                     ├─ api/v1.py         contrato /api/v1
  · Vercel o FastAPI en local                              ├─ api/legado.py     rutas antiguas /api/* (transición)
                                                           ├─ seguridad.py      clave, límite por IP, propietario
                                                           ├─ servicios/generacion.py  valida → turno GPU → motor → almacén
                                                           ├─ modelos/          registro + motores (inferencia, sin FastAPI)
                                                           ├─ plantillas.py     plantillas con sha256 verificado
                                                           └─ almacen.py        PNG + metadatos + Mis diseños
```

- **El frontend no sabe qué modelo hay detrás.** Lee las capacidades, los valores validados y los rangos en `GET /api/v1/modelo`, y las categorías y plantillas en sus endpoints.
- **Los motores** (`modelos/`) no dependen de FastAPI. Reciben una `PeticionMotor` y devuelven una imagen PIL más sus detalles. Se pueden usar desde la CLI (`probar_modelo.py`), desde la API o desde otra plataforma.
- **Las rutas locales** solo están en `backend/.env`. `modelos.json` las usa como `${KANTU_RAIZ_MODELOS}`.

## 2. Modelo activo: MotifLoRA-Sikka C_v3

| | |
|---|---|
| Base | SD 1.5 `stable-diffusion-v1-5/stable-diffusion-v1-5` @ `451f4fe1…` (VAE y CLIP) |
| UNet | Diffusion-DPO `mhdang/dpo-sd1.5-text2image-v1` @ `66867e75…` |
| Adaptador | LoRA r=8, alpha=8, en `to_q`, `to_k`, `to_v`, `to_out.0`: `lora/linea_base_c_v3/20261129_201632/mejor` |
| Scheduler | DPMSolverMultistep (DPM-Solver++), uno nuevo por petición |
| Validado | 30 pasos, CFG 7,5, 512×512. Guiada: strength 0,80 |
| Prompts | Los de `prompts.json` del adaptador. Al arrancar se comprueba que `categorias.json` es idéntico; si no, el motor queda en error |

**Procedimiento.** Es un port literal de `MotifLoRA` (app del proyecto) y de `img2img` del notebook 24:
- El ruido inicial se genera en la CPU con `torch.Generator().manual_seed(semilla)`.
- La CFG usa como embedding incondicional el de `""`.
- La UNet corre en autocast fp16.
- El VAE corre en fp16, con respaldo a fp32 si aparecen NaN.

**Modalidad guiada:**
1. `z0 = vae.encode(plantilla).latent_dist.mean · SF`.
2. Se empieza en `t_start = pasos − int(pasos·strength)` con `add_noise` y `set_begin_index`.
3. Con 30 pasos y strength 0,80 se ejecutan 24 pasos.

### Verificación (RTX 5060 Laptop 8 GB, WSL2)

| Prueba | Resultado |
|---|---|
| Lotes iguales a los notebooks (`probar_modelo --lote`, 42 imágenes) | Diferencia **0,00**: reproducción exacta, bit a bit |
| Una imagen por llamada frente a las referencias (`--comparar`, 57 imágenes) | Guiada: 0,14–0,79/255. Libre: media 1,4/255 (máximo 10,5 en medeng_talin) |
| Determinismo (misma semilla, dos veces) | Idéntico, en libre y en guiada |
| Tiempo por imagen | Unos 3,3 s en libre y 2,8 s en guiada. Carga inicial: 13–17 s |
| VRAM (PyTorch) | 1,8 GiB tras cargar y 2,4 GiB de pico |

**Por qué difiere una imagen suelta.** La diferencia de una imagen sola frente a las referencias viene de la aritmética fp16 por lotes: el notebook generaba de 3 en 3 o de 10 en 10, y la web genera de 1 en 1. Las referencias del notebook 19 y del 24 difieren entre sí en la misma magnitud.

## 3. Contrato de la API v1

Todas las respuestas de error tienen la forma `{"detail": "texto para personas", "codigo": "…", "campos": […]?}`.

| Método | Ruta | Entrada → Salida |
|---|---|---|
| GET | `/api/v1/salud` | → `{estado: cargando\|listo\|error, modo, entorno, gpu, modelo_activo, requiere_clave, mensaje, plantillas, ocupacion}` |
| GET | `/api/v1/modelo` | → `{id, nombre, version, capacidades, validado, rangos, modo, limites}` (sin rutas) |
| GET | `/api/v1/categorias` | → `[{id, nombre, descripcion, tipo, fotos, modalidades, plantillas}]` |
| GET | `/api/v1/plantillas?categoria=` | → `[{id, categoria, variante, descripcion, url}]` |
| GET | `/api/v1/plantillas/{id}.png` | → PNG (los ids van en lista blanca; nunca se exponen rutas) |
| POST | `/api/v1/generaciones/libre` | `{categoria, semilla?, pasos?, cfg?}` → `Generacion` (201) |
| POST | `/api/v1/generaciones/guiada` | `{categoria, plantilla, semilla?, pasos?, cfg?, strength?}` → `Generacion` (201) |
| GET | `/api/v1/generaciones/{id}` | → `Generacion` (solo la ve su propietario) |
| GET | `/api/v1/disenos` | → `[Generacion]` del propietario |
| POST | `/api/v1/disenos` | `{id}` → `Generacion` (201) |
| DELETE | `/api/v1/disenos/{id}` | → 204 (404 si es de otra persona) |

**Objeto `Generacion`:**

```json
{ "id": "32 hex", "creado": "ISO-8601", "modelo": {"id": "c_v3", "nombre": "MotifLoRA-Sikka C_v3", "version": "…"},
  "modo": "real", "categoria": "medeng_talin", "categoria_nombre": "Medeng Talin", "modalidad": "guiada",
  "prompt": "…", "semilla": 1000, "pasos": 30, "cfg": 7.5, "strength": 0.8, "plantilla": "medeng_talin_B",
  "plantilla_sha256": "…", "scheduler": "DPMSolverMultistep", "ancho": 512, "alto": 512,
  "parametros_validados": true, "duracion_s": 2.9, "detalles_motor": {…}, "url_imagen": "/generadas/imagenes/<id>.png" }
```

- Los parámetros que se omiten toman el valor validado. Si se omite `semilla`, el servidor elige una aleatoria y la devuelve.
- `parametros_validados` es `false` si pasos, CFG o strength difieren de lo validado.

### Códigos de estado

| HTTP | `codigo` | Cuándo | Qué hace la web |
|---|---|---|---|
| 422 | `solicitud_invalida` | Campo desconocido, tipo incorrecto, plantilla con formato inválido | Muestra el mensaje y detiene la tanda |
| 422 | `categoria_desconocida`, `modalidad_no_disponible`, `plantilla_no_disponible`, `plantilla_otra_categoria`, `fuera_de_rango` | Validación según el modelo activo | Igual que la fila anterior |
| 401 | — | Falta la clave o es incorrecta (si `KANTU_CLAVE` está definida) | Pide la clave |
| 429 | — | Más de `KANTU_MAX_POR_MINUTO` imágenes por minuto desde una IP, o 10 claves fallidas | Detiene la tanda |
| 503 | `ocupado` + `Retry-After` | La GPU está ocupada y la cola corta está llena | Reintenta la misma imagen hasta 3 veces |
| 503 | `cargando` / `no_disponible` | El modelo está cargando o falló al cargar | Muestra «no disponible» o «Preparando…» |
| 500 | `generacion_fallida` | Error en la inferencia (p. ej. falta de memoria en la GPU) | Marca ese hueco como fallido y sigue con la tanda |

**Rutas antiguas** (`/api/health`, `/api/categories`, `/api/models`, `/api/generate`, `/api/designs`): se mantienen durante la transición con la forma de respuesta anterior. «Estilo» se traduce a CFG (fiel 10, equilibrado 7,5, creativo 5). Están **deprecadas**: se pueden quitar cuando ningún cliente las use.

## 4. Generación múltiple, concurrencia y tiempos

- **Una imagen por petición; la web pide la tanda (4–16) en secuencia**, nunca en paralelo.
  - Cada imagen tiene un tiempo máximo de 120 s (`window.KANTU_TIEMPO_MAX_IMAGEN_MS`).
  - El botón **Detener** cancela en el navegador la petición en curso y no lanza las siguientes. La imagen que ya estaba en la GPU no se interrumpe: termina (unos 3 s), se guarda en el servidor como una más y la web no la muestra. El servidor sigue atendiendo con normalidad (comprobado).
  - Si el tiempo máximo se agota, ocurre lo mismo: el navegador deja de esperar, pero la inferencia termina en el servidor.
  - Si una imagen falla, la tanda sigue y al final aparece **Reintentar fallidas**.
- **En la GPU hay un solo turno** (`TurnosGPU`): una inferencia a la vez.
  - Como mucho `KANTU_MAX_EN_ESPERA=2` peticiones esperan turno, y cada una espera como mucho `KANTU_ESPERA_MAX_S=60` segundos.
  - Pasado ese límite: 503 `ocupado` sin tocar la GPU.
- **Medido con el modelo real:**
  - Tanda de 16 (mezcla de libre y guiada): 53,7–58,4 s en total, unos 3,3–3,8 s/imagen. Pico de VRAM en `nvidia-smi` (toda la GPU, incluido el escritorio): 3,4–3,8 GiB de 8 GiB.
  - Ráfaga de 6 peticiones simultáneas: 3 × 201 y 3 × 503 `ocupado`, sin errores de memoria. El servidor sigue listo.

## 5. Persistencia

En `KANTU_CARPETA_DATOS` (recomendado fuera del repo):
- `imagenes/<id>.png` + `<id>.json`. Se conservan las últimas `KANTU_MAX_IMAGENES`.
- `guardadas/<id>.png` + `guardados.json` para Mis diseños. Estos no se borran solos.
- `registro.jsonl`: una línea por imagen.

El PNG lleva los metadatos públicos en un fragmento de texto `kantu`. El propietario se guarda **solo como hash SHA-256** y nunca sale en las respuestas.

## 6. Cambiar de modelo

El cambio se hace por configuración y reiniciando el servidor; no hay intercambio en caliente.

1. **Otro LoRA de SD 1.5 compatible:**
   - Añade una entrada a `backend/modelos.json` con el mismo `tipo` (`sd15_lora_dpm`), su carpeta `lora`, `validado` y `rangos`.
   - Pon `categorias.json` en coherencia con su `prompts.json`.
   - Cambia `KANTU_MODELO_ACTIVO` y reinicia.
2. **Otra arquitectura:**
   - Crea una clase que herede de `Motor` (`modelos/base.py`) e implemente `cargar()` y `_generar(PeticionMotor) → Resultado`.
   - Regístrala en `TIPOS` (`modelos/registro.py`) y añade su entrada a `modelos.json`.
3. **El frontend no cambia.** Si el motor no declara la capacidad `guiada`, la web desactiva esa modalidad y la API responde 422 `modalidad_no_disponible`.

Al cargar el registro se comprueba que cada valor validado está dentro de su rango y que el tipo y las capacidades son conocidos.

## 7. Despliegue del frontend en Vercel

| Ajuste | Valor (ya está en `vercel.json`) |
|---|---|
| Root Directory | raíz del repositorio |
| Framework | Other |
| Install Command | vacío (no hay dependencias) |
| Build Command | `python3 scripts/construir_frontend.py` |
| Output Directory | `dist` |
| Variable de entorno | `KANTU_API_URL=https://<backend>` (opcional; no es un secreto) |

`construir_frontend.py` hace lo siguiente:
1. Copia `frontend/` a `dist/`.
2. Escribe `dist/js/config.js` con la URL, o con `null` si falta.
3. Exige `https://` salvo en localhost.
4. Comprueba que todas las referencias `src`/`href`/`url()` existen.
5. **Falla** si `dist/` contiene pesos, `.env`, rutas locales, tokens o el nombre de la variable de la clave.

**Sin `KANTU_API_URL`**, la web se publica igual y muestra «La generación está temporalmente no disponible» sin hacer ninguna petición. Esto es lo esperado mientras el backend solo exista en la laptop: **un sitio público no puede usar la GPU local** y no se debe exponer.

`.vercelignore` deja fuera `backend/`, `docs/`, los pesos y `.env*`. No hay carpeta `api/` en la raíz, así que Vercel no crea funciones.

**Comprobado en local:**
- El build con y sin URL funciona.
- Una URL http no local y una URL con ruta se rechazan.
- El escaneo detecta archivos prohibidos.
- `dist/` ocupa 0,37 MB en 10 archivos.

**Pendiente:** un despliegue *Preview* real en Vercel, que lo hace quien tenga acceso al proyecto.

## 8. Seguridad

- **Ningún secreto en el frontend.** `KANTU_API_URL` es pública. La clave de acceso (si existe) la escribe cada persona y se guarda en su navegador.
- **CORS no es autenticación.** Solo limita qué páginas pueden leer las respuestas en un navegador; `curl` o un script lo ignoran. `KANTU_ORIGENES` no admite `*`.
- **En desarrollo**, el backend escucha solo en `127.0.0.1`.
- **Validación:** los esquemas usan `extra="forbid"`, hay rangos por modelo, los ids de plantilla van en lista blanca y las plantillas se verifican por sha256. Los errores nunca muestran rutas ni trazas.
- **Mis diseños por navegador:**
  - Cada navegador crea un identificador aleatorio (`localStorage kantu.usuario`) y lo envía en `X-Kantu-Usuario`.
  - El servidor guarda su hash y solo lista, lee o borra los diseños de ese identificador.
  - **Esto separa a las personas, pero no las autentica**: quien copie el identificador ve esos diseños.
  - Los diseños antiguos sin propietario solo se ven con `KANTU_ENTORNO=local`.

### No está listo para producción pública

Antes de abrir el backend a internet hace falta:
1. Autenticación real por usuario (cuentas u OAuth, o tokens firmados) en lugar de `X-Kantu-Usuario`.
2. Límites por usuario además de por IP, y una cuota diaria.
3. HTTPS obligatorio (una página de Vercel no puede llamar a una API HTTP).
4. Servir las imágenes de `/generadas/` solo a su propietario. Hoy son públicas para quien conozca su id aleatorio de 128 bits.

Con `KANTU_ENTORNO=produccion` el backend **se niega a arrancar** sin modo real, sin `KANTU_CLAVE` y sin orígenes https.

## 9. Migración futura a Modal (Fase 2, no implementada)

La estructura ya la permite sin tocar el frontend ni el contrato:

- **Imagen:** `modal.Image.debian_slim().pip_install_from_requirements("backend/requirements-modelo.txt")`, con el código de `backend/`.
- **Pesos:** un `modal.Volume` con la carpeta del adaptador, la caché de Hugging Face y las plantillas, montado en la ruta que indiquen `KANTU_RAIZ_MODELOS`, `KANTU_HF_HOME` y `KANTU_PLANTILLAS`. Nada de eso se copia al repositorio.
- **Carga una sola vez:** una clase con `@modal.enter()` que llame a `create_app()` (o a `crear_motor(...).cargar()`), y `@modal.asgi_app()` que devuelva la app FastAPI.
- **Concurrencia:** 1 petición por contenedor (la GPU sigue siendo un turno único); escalar con varios contenedores y un `max_containers` acotado.
- **Persistencia:** `KANTU_CARPETA_DATOS` en otro volumen o en almacenamiento de objetos.
- **Configuración:** `KANTU_ENTORNO=produccion`, `KANTU_ORIGENES=https://<proyecto>.vercel.app`, y la clave en un `modal.Secret`. Es un recurso de pago: requiere autorización explícita.
- **Frontend:** basta con definir `KANTU_API_URL` en Vercel con la URL https de Modal.
