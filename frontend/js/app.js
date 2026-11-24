// Kantu Textiles — interfaz (datos de demostración hasta conectar el modelo entrenado)
(() => {
  const IMG = 'assets/img/';
  // Iconografías con las que se entrena el modelo (dataset CHINTEXDB-PERU28)
  const CATEGORIAS = [
    { id: 'chaska', nombre: 'Chaska', significado: 'Estrella', muestras: 4206, carpeta: 'Chaska', fotos: [1, 2, 3, 4, 5, 6] },
    { id: 'churu', nombre: 'Churu', significado: 'Caracol', muestras: 5879, carpeta: 'Churu', fotos: [1, 2, 3, 4, 5, 6] },
    { id: 'chilichili', nombre: 'ChiliChili', significado: null, muestras: 2754, carpeta: 'ChiliChili', fotos: [1, 2, 3, 4, 5, 6] },
  ];
  const catPor = (id) => CATEGORIAS.find((c) => c.id === id);
  // Recortes de las fotos originales del dataset (720 px), en assets/img/categorias/
  const muestrasDe = (id) => { const c = catPor(id); return c ? c.fotos.map((n) => IMG + 'categorias/' + c.carpeta + '/' + c.id + '-' + n + '.jpg') : []; };

  // Imágenes de referencia para ver cómo quedaría la web: reemplazar por lo que genere el modelo
  function demoResultados(cat) {
    return Array.from({ length: 8 }, (_, i) => ({ id: 'res-' + i, src: IMG + 'res-' + (i + 1) + '.jpg', categoria: cat }));
  }
  const MIS_DISENOS = ['chaska', 'churu', 'chilichili', 'chaska', 'churu', 'chilichili']
    .map((cat, n) => ({ id: 'mis-' + n, src: IMG + 'mis-' + (n + 1) + '.jpg', categoria: cat }));

  const estado = {
    categoria: 'chaska',
    resultados: demoResultados('chaska'),
    seleccionado: 'res-0',
    favoritos: new Set(),
    colores: new Set(),
    misDisenos: MIS_DISENOS.slice(),
  };

  const $ = (s, el = document) => el.querySelector(s);
  const icon = (id) => '<svg><use href="#' + id + '"/></svg>';
  const toastEl = $('#toast');
  let toastT;
  const toast = (msg) => {
    toastEl.textContent = msg;
    toastEl.classList.add('is-on');
    clearTimeout(toastT);
    toastT = setTimeout(() => toastEl.classList.remove('is-on'), 2200);
  };

  /* ---- Vista Categorías ---- */
  const fichas = $('#fichas');
  fichas.innerHTML = CATEGORIAS.map((c) => `
    <article class="card ficha" data-id="${c.id}">
      <div class="ficha__info">
        <h2 class="ficha__nombre">${c.nombre}</h2>
        ${c.significado ? `<p class="ficha__significado">Significa <b>${c.significado}</b></p>` : ''}
        <p class="ficha__muestras">${c.muestras.toLocaleString('en-US')} muestras</p>
        <button type="button" class="btn btn--primary ficha__crear" data-crear="${c.id}">${icon('i-sparkles')}Crear con ${c.nombre}${icon('i-arrow')}</button>
      </div>
      <div class="ficha__tira">${muestrasDe(c.id).map((src) => `<img src="${src}" alt="Tejido con iconografía ${c.nombre}" loading="lazy">`).join('')}</div>
    </article>`).join('');
  function filtrarFichas(texto = '') {
    const t = texto.trim().toLowerCase();
    let visibles = 0;
    fichas.querySelectorAll('.ficha').forEach((el) => {
      const ok = !t || catPor(el.dataset.id).nombre.toLowerCase().includes(t);
      el.hidden = !ok;
      if (ok) visibles++;
    });
    $('#catsVacio').hidden = visibles > 0;
  }
  fichas.addEventListener('click', (e) => {
    const b = e.target.closest('[data-crear]');
    if (!b) return;
    elegirCategoria(b.dataset.crear);
    irA('inicio');
  });

  /* ---- Selector de categoría ---- */
  const sel = $('#selCategoria');
  const menu = $('.select__menu', sel);
  menu.innerHTML = CATEGORIAS.map((c) => `
    <li role="option" data-id="${c.id}">${c.nombre}</li>`).join('');
  function elegirCategoria(id) {
    const c = catPor(id);
    if (!c) return;
    estado.categoria = id;
    $('.select__value', sel).textContent = c.nombre;    menu.querySelectorAll('li').forEach((li) => li.setAttribute('aria-selected', String(li.dataset.id === id)));
  }
  sel.addEventListener('click', (e) => {
    const li = e.target.closest('li');
    if (li) elegirCategoria(li.dataset.id);
    sel.classList.toggle('is-open', !li && !sel.classList.contains('is-open'));
  });
  sel.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); sel.classList.toggle('is-open'); }
    if (e.key === 'Escape') sel.classList.remove('is-open');
  });
  document.addEventListener('click', (e) => { if (!sel.contains(e.target)) sel.classList.remove('is-open'); });

  /* ---- Paleta ----
     Clic en un color: lo marca o desmarca para la propuesta. La × lo quita de la paleta.
     El selector nativo vive dentro del botón + para que el navegador lo abra junto a él. */
  const MAX_COLORES = 8;
  estado.paleta = [
    { c: '#7b0f20', nombre: 'Granate' },
    { c: '#233050', nombre: 'Azul índigo' },
    { c: '#f1dccb', nombre: 'Crudo' },
    { c: '#d98a2c', nombre: 'Ocre' },
    { c: '#5e5b33', nombre: 'Oliva' },
  ];
  const paleta = $('#paleta');
  function renderPaleta() {
    paleta.innerHTML = estado.paleta.map((p) => {
      const on = estado.colores.has(p.c);
      return `
      <span class="swatch-wrap">
        <button type="button" class="swatch ${on ? 'is-on' : ''}" style="--c:${p.c}" data-c="${p.c}" aria-pressed="${on}" aria-label="${p.nombre}" title="${p.nombre}"></button>
        <button type="button" class="swatch__quitar" data-quitar="${p.c}" aria-label="Quitar ${p.nombre}">${icon('i-plus')}</button>
      </span>`;
    }).join('') + `
      <label class="swatch swatch--add" aria-label="Agregar color" title="Agregar color" ${estado.paleta.length >= MAX_COLORES ? 'hidden' : ''}>
        ${icon('i-plus')}<input type="color" class="swatch__input" value="#b5651d" aria-label="Elegir color">
      </label>`;
  }
  paleta.addEventListener('click', (e) => {
    const quitar = e.target.closest('[data-quitar]');
    if (quitar) {
      estado.paleta = estado.paleta.filter((p) => p.c !== quitar.dataset.quitar);
      estado.colores.delete(quitar.dataset.quitar);
      renderPaleta();
      return;
    }
    const b = e.target.closest('.swatch[data-c]');
    if (!b) return;
    const c = b.dataset.c;
    estado.colores.has(c) ? estado.colores.delete(c) : estado.colores.add(c);
    b.classList.toggle('is-on', estado.colores.has(c));
    b.setAttribute('aria-pressed', String(estado.colores.has(c)));
  });
  // 'change' llega una sola vez, al cerrar el selector; 'input' llega en cada arrastre
  paleta.addEventListener('change', (e) => {
    if (!e.target.matches('.swatch__input')) return;
    const c = e.target.value.toLowerCase();
    if (!/^#[0-9a-f]{6}$/.test(c)) return;
    if (!estado.paleta.some((p) => p.c === c)) {
      if (estado.paleta.length >= MAX_COLORES) return;
      estado.paleta.push({ c, nombre: 'Color ' + c });
    }
    estado.colores.add(c);
    renderPaleta();
  });
  renderPaleta();

  /* ---- Resultados ---- */
  const results = $('#results');
  function renderResultados() {
    results.innerHTML = estado.resultados.map((r, i) => `
      <div class="result ${r.id === estado.seleccionado ? 'is-selected' : ''}" data-id="${r.id}" role="button" tabindex="0">
        <img src="${r.src}" alt="Propuesta ${i + 1}">
        <span class="result__info"><b>Propuesta ${i + 1}</b><small>${catPor(r.categoria).nombre}</small></span>
        <button type="button" class="fav ${estado.favoritos.has(r.id) ? 'is-on' : ''}" data-fav="${r.id}" aria-label="Favorito">${icon('i-heart')}</button>
        <span class="badge">${icon('i-check')}</span>
      </div>`).join('');
    const idx = estado.resultados.findIndex((r) => r.id === estado.seleccionado);
    $('#selInfo').textContent = idx >= 0 ? 'Propuesta ' + (idx + 1) + ' seleccionada' : 'Ninguna propuesta seleccionada';
  }
  results.addEventListener('click', (e) => {
    if (e.target.closest('.fav')) return;
    const r = e.target.closest('.result');
    if (!r) return;
    estado.seleccionado = r.dataset.id;
    renderResultados();
  });
  document.querySelectorAll('.toggle__btn').forEach((b) => b.addEventListener('click', () => {
    document.querySelectorAll('.toggle__btn').forEach((x) => x.classList.toggle('is-active', x === b));
    results.classList.toggle('is-list', b.dataset.vista === 'lista');
  }));

  // Favoritos (categorías y resultados)
  document.addEventListener('click', (e) => {
    const f = e.target.closest('.fav');
    if (!f) return;
    e.stopPropagation();
    const id = f.dataset.fav;
    estado.favoritos.has(id) ? estado.favoritos.delete(id) : estado.favoritos.add(id);
    f.classList.toggle('is-on');
  });

  const actual = () => estado.resultados.find((r) => r.id === estado.seleccionado);
  $('#btnDetalle').addEventListener('click', () => { const r = actual(); if (r) window.open(r.src, '_blank'); });
  $('#btnGuardar').addEventListener('click', () => guardar(actual()));
  $('#btnSeleccionar').addEventListener('click', () => { if (actual()) toast('Diseño seleccionado'); });

  /* ---- Generar propuesta ----
     TODO: cuando el modelo esté entrenado, reemplazar por una llamada al backend, p. ej.:
       fetch('/api/generar', { method: 'POST', body: JSON.stringify({ categoria, idea, colores }) })
     y pintar las imágenes que devuelva. Por ahora se muestran propuestas de demostración. */
  $('#formPropuesta').addEventListener('submit', (e) => {
    e.preventDefault();
    const btn = e.submitter || $('#formPropuesta .btn');
    btn.disabled = true;
    results.style.opacity = '.45';
    setTimeout(() => {
      estado.resultados = demoResultados(estado.categoria).sort(() => Math.random() - 0.5);
      estado.seleccionado = estado.resultados[0].id;
      renderResultados();
      results.style.opacity = '';
      btn.disabled = false;
      toast('Propuestas de demostración (el modelo aún no está conectado)');
    }, 700);
  });

  /* ---- Mis diseños ---- */
  const misGrid = $('#misGrid');
  const misVacio = $('#misVacio');
  const chips = $('#misChips');
  estado.filtroMis = 'todas';
  estado.busquedaMis = '';
  chips.innerHTML = [{ id: 'todas', nombre: 'Todas' }, ...CATEGORIAS].map((c) =>
    `<button type="button" class="chip" role="tab" data-filtro="${c.id}">${c.nombre}</button>`).join('');
  function renderMis() {
    chips.querySelectorAll('.chip').forEach((b) => {
      const on = b.dataset.filtro === estado.filtroMis;
      b.classList.toggle('is-active', on);
      b.setAttribute('aria-selected', String(on));
    });
    const t = estado.busquedaMis.trim().toLowerCase();
    const lista = estado.misDisenos.filter((d) =>
      (estado.filtroMis === 'todas' || d.categoria === estado.filtroMis) &&
      (!t || catPor(d.categoria).nombre.toLowerCase().includes(t)));
    misGrid.innerHTML = lista.map((d) => {
      const nombre = catPor(d.categoria).nombre;
      return `
      <div class="design" data-id="${d.id}" data-cat="${d.categoria}">
        <img src="${d.src}" alt="Diseño de ${nombre}">
        <div class="design__foot">
          <span class="design__cat">${nombre}</span>
          <button type="button" class="design__more" aria-label="Opciones" aria-haspopup="menu" aria-expanded="false">${icon('i-more')}</button>
        </div>
        <div class="design__menu" role="menu" hidden>
          <button type="button" role="menuitem" data-accion="ver">${icon('i-eye')}Ver</button>
          <a role="menuitem" data-accion="descargar" href="${d.src}" download="kantu-${d.categoria}-${d.id}.${d.src.split('.').pop()}">${icon('i-arrow')}Descargar</a>
          <button type="button" role="menuitem" data-accion="eliminar">${icon('i-plus')}Eliminar</button>
        </div>
      </div>`;
    }).join('') + `
      <button type="button" class="design design--new" id="btnNuevo">${icon('i-plus')}Guardar nuevo diseño</button>`;
    misVacio.hidden = lista.length > 0;
    misVacio.textContent = estado.misDisenos.length ? 'No hay diseños que coincidan' : 'Aún no tienes diseños guardados';
  }
  function guardar(r) {
    if (!r) return;
    estado.misDisenos.unshift({ id: 'mis-' + Date.now(), src: r.src, categoria: r.categoria || estado.categoria });
    renderMis();
    toast('Guardado en Mis diseños');
  }
  const cerrarMenus = () => misGrid.querySelectorAll('.design__menu').forEach((m) => {
    m.hidden = true;
    m.previousElementSibling.querySelector('.design__more').setAttribute('aria-expanded', 'false');
  });
  chips.addEventListener('click', (e) => {
    const b = e.target.closest('.chip');
    if (!b) return;
    estado.filtroMis = b.dataset.filtro;
    renderMis();
  });
  misGrid.addEventListener('click', (e) => {
    if (e.target.closest('#btnNuevo')) return guardar(actual());
    const card = e.target.closest('.design[data-id]');
    if (!card) return;
    const more = e.target.closest('.design__more');
    if (more) {
      const menu = $('.design__menu', card);
      const abrir = menu.hidden;
      cerrarMenus();
      menu.hidden = !abrir;
      more.setAttribute('aria-expanded', String(abrir));
      return;
    }
    const accion = e.target.closest('[data-accion]')?.dataset.accion;
    if (!accion) return;
    const d = estado.misDisenos.find((x) => x.id === card.dataset.id);
    if (accion === 'ver') window.open(d.src, '_blank');
    if (accion === 'eliminar') {
      estado.misDisenos = estado.misDisenos.filter((x) => x !== d);
      renderMis();
      toast('Diseño eliminado');
      return;
    }
    cerrarMenus();
  });
  document.addEventListener('click', (e) => { if (!e.target.closest('.design')) cerrarMenus(); });

  /* ---- Vistas (enrutador por hash) ---- */
  const VISTAS = ['inicio', 'categorias', 'mis-disenos'];
  const vistaActual = () => { const h = location.hash.slice(1); return VISTAS.includes(h) ? h : 'inicio'; };
  const irA = (vista) => { location.hash = vista; };
  /* El buscador filtra la vista visible; en Inicio lleva a Categorías con el texto escrito. */
  const buscar = $('#buscar');
  const PLACEHOLDER = {
    inicio: 'Buscar categorías o diseños...',
    categorias: 'Buscar categorías...',
    'mis-disenos': 'Buscar en mis diseños por categoría...',
  };
  let llevarBusqueda = null;
  function aplicarBusqueda(v, texto) {
    filtrarFichas(v === 'categorias' ? texto : '');
    estado.busquedaMis = v === 'mis-disenos' ? texto : '';
    renderMis();
  }
  buscar.addEventListener('input', () => {
    const v = vistaActual();
    if (v === 'inicio') {
      if (buscar.value.trim()) { llevarBusqueda = buscar.value; irA('categorias'); }
      return;
    }
    aplicarBusqueda(v, buscar.value);
  });

  function mostrarVista() {
    const v = vistaActual();
    document.querySelectorAll('.view').forEach((s) => { s.hidden = s.dataset.view !== v; });
    document.querySelectorAll('.nav__item').forEach((a) => a.classList.toggle('is-active', a.getAttribute('href') === '#' + v));
    const texto = llevarBusqueda ?? '';
    llevarBusqueda = null;
    buscar.value = texto;
    buscar.placeholder = PLACEHOLDER[v];
    document.body.dataset.vista = v;
    aplicarBusqueda(v, texto);
    if (texto) buscar.focus();
    window.scrollTo(0, 0);
  }
  window.addEventListener('hashchange', mostrarVista);
  document.querySelectorAll('.nav__item[data-pronto]').forEach((a) => a.addEventListener('click', (e) => {
    e.preventDefault();
    toast('Configuración estará disponible pronto');
  }));

  elegirCategoria(estado.categoria);
  renderResultados();
  renderMis();
  mostrarVista();
})();
