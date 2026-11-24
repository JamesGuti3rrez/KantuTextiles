# Módulos Categorías y Mis diseños — Plan de implementación

> **Para agentes:** SUB-SKILL REQUERIDA: superpowers:executing-plans (nativo). Los pasos usan casillas (`- [ ]`).

**Objetivo:** convertir Explorar categorías y Mis diseños en vistas propias del menú lateral, con las 3 categorías reales (Chaska, Churu, ChiliChili).

**Arquitectura:** sigue siendo una sola página (`frontend/index.html`) con tres `<section class="view" data-view="...">`. Un pequeño enrutador en `app.js` muestra la vista que indica `location.hash`. El estado (categoría elegida, resultados, favoritos, diseños guardados) es un único objeto compartido en memoria.

**Tecnología:** HTML, CSS y JS sin dependencias, servidos con `python -m http.server 3001` desde `frontend/`.

**Spec:** `docs/superpowers/specs/2026-11-24-modulos-categorias-mis-disenos-design.md`

## Restricciones globales
- Las únicas categorías son `chaska` (Chaska · Estrella · 4,206 muestras), `churu` (Churu · Caracol · 5,879 muestras) y `chilichili` (ChiliChili · sin significado · 2,754 muestras). El significado de ChiliChili no se inventa: esa línea se omite.
- Hashes de las vistas: `#inicio` (por defecto), `#categorias` y `#mis-disenos`. `#configuracion` sigue siendo un enlace sin vista.
- Los recortes se muestran con `image-rendering: pixelated` y `object-fit: cover`.
- Se mantienen la estética, las fuentes y los íconos actuales. No se agregan dependencias.
- Sin commits por tarea: el usuario prefiere un único commit al final, y solo cuando lo pida.

## Foco de revisión
1. Un hash desconocido o vacío abre Inicio y marca Inicio en el menú.
2. Al recargar en `#mis-disenos` o `#categorias` se abre esa vista, no Inicio.
3. "Crear con X" seguido de "atrás" en el navegador vuelve a Categorías.
4. Un filtro o búsqueda sin coincidencias en Mis diseños muestra el mensaje "No hay diseños que coincidan" en lugar de una cuadrícula vacía.
5. Al eliminar el último diseño se muestra el estado vacío y el botón "Guardar nuevo diseño" sigue funcionando.

## Verificación (sin instalar nada)
`check.mjs` va en el scratchpad, fuera del repo. Abre Chrome en modo headless con `--remote-debugging-port`, se conecta por CDP con el `WebSocket` global de Node 24 y, para cada caso `{url, pasos: [js...], espera: js}`, carga la URL, ejecuta los pasos y evalúa `espera`, que debe dar `true`. Imprime `PASS/FAIL nombre` y termina con código 1 si algo falla. Uso: `node check.mjs casos-tN.mjs`. Los casos de cada tarea se acumulan, así que cada corrida vuelve a probar los anteriores.

---

### Tarea 1: Muestras reales y datos de categorías

**Archivos:**
- Crear: `frontend/assets/img/muestras/{Chaska,Churu,ChiliChili}/*.png` (copia de `Proyecto Modelos/web/muestras/`)
- Modificar: `frontend/js/app.js` (la constante `CATEGORIAS`, el selector, los resultados de demostración y `MIS_DISENOS`)
- Modificar: `frontend/css/styles.css` (agregar la clase `.px`)
- Borrar: `frontend/assets/img/cat-*.jpg` y `res-*.jpg` (dejan de usarse)

**Interfaces:**
- Produce: `CATEGORIAS: {id, nombre, significado|null, muestras:number, carpeta, imgs:string[]}[]`; `muestrasDe(id) -> string[]` (rutas); `estado.misDisenos: {id, src, categoria}[]`.

- [ ] Paso 1: escribir `casos-t1.mjs`: el selector tiene exactamente 3 `li` con los textos Chaska, Churu y ChiliChili; después de "Generar propuesta" (esperar 900 ms), todos los `.result img` tienen un `src` que contiene `muestras/Chaska/` (la categoría por defecto es `chaska`).
- [ ] Paso 2: ejecutarlo → FAIL (todavía hay 8 categorías).
- [ ] Paso 3: copiar los PNG, redefinir `CATEGORIAS` y hacer que los resultados de demostración sean 8 tarjetas que repiten en ciclo `muestrasDe(estado.categoria)`. Los diseños iniciales de `MIS_DISENOS` pasan a ser 6 recortes repartidos entre las 3 categorías. Aplicar `.px` a toda imagen de muestra.
- [ ] Paso 4: ejecutarlo → PASS.

### Tarea 2: Enrutador de vistas y menú

**Archivos:** `frontend/index.html` (menú y envoltorio de las vistas), `frontend/js/app.js` (enrutador), `frontend/css/styles.css` (`.view[hidden]`)

**Interfaces:**
- Produce: `irA(vista: 'inicio'|'categorias'|'mis-disenos')`, que cambia `location.hash`; `mostrarVista()`, que se ejecuta con `hashchange` y al cargar.

- [ ] Paso 1: escribir `casos-t2.mjs`, con los puntos 1, 2 y 3 del foco de revisión más: `#categorias` → solo es visible `[data-view=categorias]` y `.nav__item[href="#categorias"]` tiene `is-active`; en `#inicio` no existen `#catsTrack` ni `#misGrid` dentro de la vista de Inicio.
- [ ] Paso 2: ejecutarlo → FAIL.
- [ ] Paso 3: el menú queda en este orden: Inicio (`i-home`), Categorías (`i-grid`), Mis diseños (`i-bookmark`), Configuración (`i-gear`). Inicio contiene el hero, Crear propuesta y Resultados. Cada vista tiene su propio encabezado; el hero solo aparece en Inicio. Las secciones antiguas `.cats` y `.mis` se eliminan del HTML y del CSS.
- [ ] Paso 4: ejecutarlo → PASS.

### Tarea 3: Vista Categorías

**Archivos:** `frontend/index.html`, `frontend/js/app.js` (`renderCategorias(filtro)`), `frontend/css/styles.css` (`.ficha`)

**Interfaces:**
- Consume: `CATEGORIAS`, `irA` y `elegirCategoria(id)`, que ya existe.

- [ ] Paso 1: escribir `casos-t3.mjs`: en `#categorias` hay 3 `.ficha`; la de Churu contiene "Caracol" y "5,879 muestras" y tiene 6 `img`; la de ChiliChili no tiene línea de significado; al hacer clic en `[data-crear=churu]` → `location.hash === '#inicio'` y `.select__value` dice "Churu"; al escribir "chas" en `#buscar` queda visible 1 ficha.
- [ ] Paso 2: ejecutarlo → FAIL.
- [ ] Paso 3: cada `.ficha` muestra el nombre, el significado (si existe), las muestras (formato `toLocaleString('en-US')`), una tira con todas sus imágenes y el botón `[data-crear=id]` "Crear con {nombre}". Las fichas van apiladas a lo ancho de la vista.
- [ ] Paso 4: ejecutarlo → PASS.

### Tarea 4: Vista Mis diseños

**Archivos:** `frontend/index.html`, `frontend/js/app.js` (`renderMis()`, `guardar(r)`), `frontend/css/styles.css` (`.chips`, `.design__menu`)

**Interfaces:**
- Consume: `estado.misDisenos` (Tarea 1) y `irA`.
- Produce: `estado.filtroMis: 'todas'|id`; `guardar(r)` guarda `{id, src, categoria: estado.categoria}`.

- [ ] Paso 1: escribir `casos-t4.mjs`, con los puntos 4 y 5 del foco de revisión más: hay 4 chips (Todas, Chaska, Churu, ChiliChili); el chip Churu deja solo tarjetas con `data-cat=churu`; cada tarjeta muestra el nombre de su categoría; Guardar en Inicio → en `#mis-disenos` hay una tarjeta más; Eliminar en el menú ⋮ → hay una menos; Descargar es un `<a download>` cuyo `href` es el `src`.
- [ ] Paso 2: ejecutarlo → FAIL.
- [ ] Paso 3: cuadrícula completa (sin `slice(0, 6)`), con chips de filtro encima y un menú ⋮ por tarjeta (Ver → abre la imagen en otra pestaña; Descargar; Eliminar). La tarjeta "Guardar nuevo diseño" se mantiene al final.
- [ ] Paso 4: ejecutarlo → PASS.

### Tarea 5: Buscador por vista y revisión visual

**Archivos:** `frontend/js/app.js` (el listener de `#buscar`)

- [ ] Paso 1: escribir `casos-t5.mjs`: en `#mis-disenos`, escribir "churu" deja solo las tarjetas de Churu; en `#inicio`, escribir "ch" lleva a `#categorias` con el texto conservado y el filtro aplicado; al cambiar de vista, el buscador se vacía.
- [ ] Paso 2: ejecutarlo → FAIL.
- [ ] Paso 3: implementar según el spec.
- [ ] Paso 4: ejecutar `casos-t1` a `casos-t5` → todo PASS.
- [ ] Paso 5: capturar con Chrome headless las 3 vistas a 1440×900 y revisarlas a ojo (sin desbordes, recortes nítidos, menú activo correcto). Mostrárselas al usuario.
