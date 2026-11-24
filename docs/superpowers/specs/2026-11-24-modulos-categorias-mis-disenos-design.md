# Módulos Categorías y Mis diseños — diseño corto

Fecha: 2026-11-24 · Repo: KantuTextiles (front estático en `frontend/`)

## Intención
Ahora todo está en Inicio. Explorar categorías y Mis diseños pasan a ser módulos propios en el menú lateral. Inicio se queda con lo central: crear una propuesta y ver los resultados. Las categorías dejan de ser las 8 genéricas y pasan a ser las 3 reales con las que se entrena el modelo: Chaska, Churu y ChiliChili.

## Objetivos
- Menú lateral: Inicio · Categorías · Mis diseños · Configuración.
- Categorías: una ficha por iconografía con nombre, significado, número de muestras del dataset, ejemplos reales y un botón "Crear con esta categoría".
- Mis diseños: todos los diseños guardados en cuadrícula, con filtro por categoría.
- El selector de "Crear propuesta" ofrece solo las 3 categorías reales.

## Fuera de alcance
- Conectar el modelo: sigue en modo de demostración.
- Guardar datos entre recargas (localStorage o backend).
- El contenido de Configuración.

## Enfoques considerados
- **A · Una sola página que cambia de vista (elegido).** El menú cambia la vista visible y el hash (#inicio, #categorias, #mis-disenos), y los botones atrás y adelante funcionan. El estado es compartido, así que lo que se guarda aparece al instante y "Crear con X" llega a Inicio con X ya elegida.
- B · Un HTML por módulo. Se descartó porque repite el menú y la cabecera, y obliga a guardar el estado en el navegador.

## Diseño
- **Vistas:** `index.html` tiene tres `<section class="view">` y solo se ve la del hash actual. Sin hash, se abre Inicio.
- **Inicio:** hero + Crear propuesta + Resultados. Se quitan el carrusel de categorías y la sección Mis diseños.
- **Categorías:** 3 fichas grandes. Cada una lleva su nombre, su significado (Chaska = estrella, Churu = caracol, ChiliChili: sin significado por ahora, la línea se omite hasta que el usuario lo confirme), el número de muestras (4,206 · 5,879 · 2,754), una tira de 5–6 recortes reales y el botón "Crear con esta categoría", que lleva a #inicio con la categoría ya elegida.
- **Mis diseños:** cuadrícula completa con chips de filtro (Todas · Chaska · Churu · ChiliChili). Cada tarjeta muestra la categoría y el menú de opciones (ver, descargar, eliminar).
- **Buscador superior:** en Categorías y Mis diseños filtra lo visible. En Inicio, al escribir, lleva a Categorías.
- **Imágenes:** los 17 recortes de `Proyecto Modelos/web/muestras/` se copian a `frontend/assets/img/muestras/<Categoria>/` y se muestran con `image-rendering: pixelated`. Mientras no haya modelo, los resultados de demostración usan recortes reales de la categoría elegida.

## Decisiones de Claude (revisables)
- Filtro por categoría en Mis diseños; el buscador cambia de comportamiento según la vista.
- Los resultados de demostración pasan a usar recortes reales en lugar de las imágenes genéricas `res-*.jpg`.
