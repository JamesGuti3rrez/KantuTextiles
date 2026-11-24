// Kantu Textiles — interfaz (datos de demostración hasta conectar el modelo entrenado)
(() => {
  const IMG = 'assets/img/';
  const CATEGORIAS = [
    { id: 'geometrico', nombre: 'Geométrico' },
    { id: 'floral', nombre: 'Floral' },
    { id: 'ikat', nombre: 'Ikat' },
    { id: 'abstracto', nombre: 'Abstracto' },
    { id: 'tribal', nombre: 'Tribal' },
    { id: 'ornamental', nombre: 'Ornamental' },
    { id: 'tradicional', nombre: 'Tradicional' },
    { id: 'moderno', nombre: 'Moderno' },
  ];
  const RESULTADOS = [1, 2, 3, 4, 5, 6, 7, 8].map((n) => ({ id: 'res-' + n, src: IMG + 'res-' + n + '.jpg' }));
  const MIS_DISENOS = [1, 2, 3, 4, 5, 6].map((n) => ({ id: 'mis-' + n, src: IMG + 'mis-' + n + '.jpg' }));

  const estado = {
    categoria: 'geometrico',
    resultados: RESULTADOS.slice(),
    seleccionado: 'res-1',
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

  /* ---- Categorías ---- */
  const track = $('#catsTrack');
  function renderCategorias(filtro = '') {
    const f = filtro.trim().toLowerCase();
    track.innerHTML = CATEGORIAS.filter((c) => !f || c.nombre.toLowerCase().includes(f))
      .map((c) => `
        <div class="cat" data-id="${c.id}" role="button" tabindex="0">
          <span class="cat__img">
            <img src="${IMG}cat-${c.id}.jpg" alt="${c.nombre}">
            <button type="button" class="fav ${estado.favoritos.has('cat-' + c.id) ? 'is-on' : ''}" data-fav="cat-${c.id}" aria-label="Favorito">${icon('i-heart')}</button>
          </span>
          <span class="cat__name">${c.nombre}</span>
        </div>`).join('');
  }
  track.addEventListener('click', (e) => {
    if (e.target.closest('.fav')) return;
    const cat = e.target.closest('.cat');
    if (!cat) return;
    elegirCategoria(cat.dataset.id);
    $('#crear').scrollIntoView({ behavior: 'smooth', block: 'center' });
  });
  $('.cats__arrow--prev').addEventListener('click', () => track.scrollBy({ left: -300 }));
  $('.cats__arrow--next').addEventListener('click', () => track.scrollBy({ left: 300 }));
  $('#buscar').addEventListener('input', (e) => renderCategorias(e.target.value));

  /* ---- Selector de categoría ---- */
  const sel = $('#selCategoria');
  const menu = $('.select__menu', sel);
  menu.innerHTML = CATEGORIAS.map((c) => `
    <li role="option" data-id="${c.id}"><img src="${IMG}cat-${c.id}.jpg" alt="">${c.nombre}</li>`).join('');
  function elegirCategoria(id) {
    const c = CATEGORIAS.find((x) => x.id === id);
    if (!c) return;
    estado.categoria = id;
    $('.select__thumb', sel).src = IMG + 'cat-' + id + '.jpg';
    $('.select__value', sel).textContent = c.nombre;
    menu.querySelectorAll('li').forEach((li) => li.setAttribute('aria-selected', String(li.dataset.id === id)));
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

  /* ---- Paleta ---- */
  $('#paleta').addEventListener('click', (e) => {
    const b = e.target.closest('.swatch');
    if (!b) return;
    if (b.classList.contains('swatch--add')) {
      const inp = document.createElement('input');
      inp.type = 'color';
      inp.addEventListener('input', () => {
        const nuevo = document.createElement('button');
        nuevo.type = 'button';
        nuevo.className = 'swatch is-on';
        nuevo.style.setProperty('--c', inp.value);
        b.before(nuevo);
        estado.colores.add(inp.value);
      }, { once: true });
      inp.click();
      return;
    }
    b.classList.toggle('is-on');
    const c = b.style.getPropertyValue('--c');
    b.classList.contains('is-on') ? estado.colores.add(c) : estado.colores.delete(c);
  });

  /* ---- Resultados ---- */
  const results = $('#results');
  function renderResultados() {
    results.innerHTML = estado.resultados.map((r) => `
      <div class="result ${r.id === estado.seleccionado ? 'is-selected' : ''}" data-id="${r.id}" role="button" tabindex="0">
        <img src="${r.src}" alt="Propuesta de diseño">
        <button type="button" class="fav ${estado.favoritos.has(r.id) ? 'is-on' : ''}" data-fav="${r.id}" aria-label="Favorito">${icon('i-heart')}</button>
        <span class="badge">${icon('i-check')}</span>
      </div>`).join('');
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
      estado.resultados = RESULTADOS.slice().sort(() => Math.random() - 0.5);
      estado.seleccionado = estado.resultados[0].id;
      renderResultados();
      results.style.opacity = '';
      btn.disabled = false;
      toast('Propuestas de demostración (el modelo aún no está conectado)');
    }, 700);
  });

  /* ---- Mis diseños ---- */
  const misGrid = $('#misGrid');
  function renderMis() {
    const items = estado.misDisenos.slice(0, 6).map((d) => `
      <div class="design" data-id="${d.id}">
        <img src="${d.src}" alt="Mi diseño">
        <button type="button" class="design__more" aria-label="Opciones">${icon('i-more')}</button>
      </div>`).join('');
    misGrid.innerHTML = items + `
      <button type="button" class="design design--new" id="btnNuevo">${icon('i-plus')}Guardar nuevo diseño</button>`;
  }
  function guardar(r) {
    if (!r) return;
    estado.misDisenos.unshift({ id: 'mis-' + Date.now(), src: r.src });
    renderMis();
    toast('Guardado en Mis diseños');
  }
  misGrid.addEventListener('click', (e) => {
    if (e.target.closest('#btnNuevo')) guardar(actual());
    else if (e.target.closest('.design__more')) toast('Opciones del diseño');
  });

  /* ---- Navegación lateral ---- */
  document.querySelectorAll('.nav__item').forEach((a) => a.addEventListener('click', () => {
    document.querySelectorAll('.nav__item').forEach((x) => x.classList.toggle('is-active', x === a));
  }));

  renderCategorias();
  elegirCategoria(estado.categoria);
  renderResultados();
  renderMis();
})();
