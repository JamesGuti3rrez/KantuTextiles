// Kantu Textiles — web del generador de motivos de Sikka.
// Habla con el backend FastAPI (contrato /api/v1, ver docs/INTEGRACION_MODELO.md).
(() => {
  'use strict';

  // URL del backend: '' = el mismo servidor que entrega la página; null = no configurado (p. ej. Vercel sin backend)
  const API = window.KANTU_API === null ? null : String(window.KANTU_API ?? '').replace(/\/+$/, '');
  const TIEMPO_MAX_IMAGEN_MS = Number(window.KANTU_TIEMPO_MAX_IMAGEN_MS) || 120000;
  const REINTENTOS_OCUPADO = 3;
  const SEMILLA_MAX = 4294967295;
  // Respaldo por si la API no responde al abrir la página (la lista real viene de /api/v1/categorias)
  const CATEGORIAS_RESPALDO = [
    { id: 'burung', nombre: 'Burung', descripcion: 'Aves estilizadas de cola larga posadas entre ramas con hojas y flores.', tipo: 'Figurativo' },
    { id: 'manu_ata_bian', nombre: 'Manu Ata Bian', descripcion: 'Filas de figuras humanas altas y estilizadas con los brazos levantados.', tipo: 'Figurativo' },
    { id: 'ruha', nombre: 'Ruha', descripcion: 'Ciervos estilizados con astas ramificadas entre flores y ramas con hojas.', tipo: 'Figurativo' },
    { id: 'medeng_laa_waler', nombre: 'Medeng Laa Waler', descripcion: 'Columnas verticales de grandes medallones ovalados rellenos de pequeños ornamentos geométricos.', tipo: 'Geométrico' },
    { id: 'medeng_talin', nombre: 'Medeng Talin', descripcion: 'Celosía densa de rombos de líneas finas que encierran pequeñas flores cruciformes.', tipo: 'Geométrico' },
    { id: 'medeng_turan_rua', nombre: 'Medeng Turan Rua', descripcion: 'Un gran medallón romboidal central, simétrico, relleno de ornamentos florales con ganchos.', tipo: 'Geométrico' },
    { id: 'sese_weor', nombre: 'Sese Weor', descripcion: 'Grandes figuras angulares con estrellas radiales, ganchos y espirales en S.', tipo: 'Geométrico' },
  ].map((c) => ({ ...c, fotos: [], modalidades: ['libre'], plantillas: [] }));
  const MODALIDADES = { libre: 'Libre (texto)', guiada: 'Guiada por plantilla' };
  const CANTIDADES = [4, 8, 12, 16];
  // Tiempo estimado por imagen (s) hasta medir el real; sirve para que la barra del botón avance de forma pareja
  const ESTIMADO_INICIAL = { prueba: 1, real: 4 };
  // Valores por defecto hasta recibir los del modelo activo (/api/v1/modelo)
  const MODELO_RESPALDO = {
    nombre: '', capacidades: ['libre'],
    validado: { pasos: 30, cfg: 7.5, strength: 0.8 },
    rangos: { pasos: [10, 60], cfg: [1, 15], strength: [0.25, 0.95] },
  };

  let CATEGORIAS = CATEGORIAS_RESPALDO;
  const catPor = (id) => CATEGORIAS.find((c) => c.id === id) || { id, nombre: id, descripcion: '', tipo: '', fotos: [], modalidades: [], plantillas: [] };

  const estado = {
    categoria: CATEGORIAS[0].id,
    cantidad: 4,
    modalidad: 'libre',
    plantilla: null,
    plantillas: [],          // todas las plantillas íntegras que ofrece el backend
    modelo: MODELO_RESPALDO,
    adv: { ...MODELO_RESPALDO.validado },
    servidor: { estado: 'cargando', modo: null },
    resultados: [],
    seleccionado: null,
    favoritos: new Set(),
    misDisenos: [],
    misCargados: null, // null: cargando · true: listo · false: no se pudo
    filtroMis: 'todas',
    busquedaMis: '',
    generando: false,
    detener: false,
    controlador: null,
    segundosPorImagen: null,
  };
  let seq = 0;

  /* ---------- utilidades ---------- */
  const $ = (s, el = document) => el.querySelector(s);
  const icon = (id) => '<svg><use href="#' + id + '"/></svg>';
  const esc = (t) => String(t ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const espera = (ms) => new Promise((r) => setTimeout(r, ms));
  const url = (ruta) => (/^https?:/i.test(ruta) ? ruta : (API || '') + ruta);
  const toastEl = $('#toast');
  let toastT;
  function toast(msg) {
    toastEl.textContent = msg;
    toastEl.classList.add('is-on');
    clearTimeout(toastT);
    toastT = setTimeout(() => toastEl.classList.remove('is-on'), 3200);
  }
  const fechaCorta = (d) => d.toLocaleDateString('es-PE', { day: 'numeric', month: 'short' });
  const fechaLarga = (d) => d.toLocaleString('es-PE', { dateStyle: 'medium', timeStyle: 'short' });
  const numero = (v) => Number(String(v).replace(',', '.'));
  const desdeApi = (d) => ({
    id: d.id, src: url(d.url_imagen), categoria: d.categoria, modalidad: d.modalidad || 'libre', plantilla: d.plantilla,
    semilla: d.semilla, pasos: d.pasos, cfg: d.cfg, strength: d.strength, validados: d.parametros_validados,
    modelo: d.modelo ? d.modelo.nombre : '', duracion: d.duracion_s, fecha: new Date(d.creado),
  });
  const plantillaPor = (id) => estado.plantillas.find((p) => p.id === id);
  const almacen = {
    leer(k) { try { return localStorage.getItem(k) || ''; } catch { return ''; } },
    poner(k, v) { try { localStorage.setItem(k, v); } catch { /* navegación privada */ } },
    quitar(k) { try { localStorage.removeItem(k); } catch { /* idem */ } },
  };
  // Identificador anónimo de este navegador: separa Mis diseños entre personas (no es una contraseña)
  function idNavegador() {
    let v = almacen.leer('kantu.usuario');
    if (!/^[A-Za-z0-9-]{16,64}$/.test(v)) {
      v = crypto.randomUUID ? crypto.randomUUID()
        : Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, '0')).join('');
      almacen.poner('kantu.usuario', v);
    }
    return v;
  }
  const semillaAlAzar = () => crypto.getRandomValues(new Uint32Array(1))[0];

  /* ---------- cliente de la API ---------- */
  class ErrorApi extends Error {
    constructor(tipo, status, mensaje, codigo = '', reintentar = 5) {
      super(mensaje);
      Object.assign(this, { tipo, status, codigo, reintentar });
    }
  }
  const claveGuardada = () => almacen.leer('kantu.clave');

  async function api(ruta, opciones = {}, intento = 0) {
    if (API === null) throw new ErrorApi('no-configurado', 0, 'El generador no está configurado en esta web.');
    const headers = { 'X-Kantu-Usuario': idNavegador() };
    if (opciones.body) headers['Content-Type'] = 'application/json';
    if (claveGuardada()) headers['X-Kantu-Clave'] = claveGuardada();
    let r;
    try {
      r = await fetch(API + ruta, { ...opciones, headers });
    } catch (e) {
      if (e && e.name === 'AbortError') throw new ErrorApi('abortado', 0, 'Solicitud cancelada.');
      throw new ErrorApi('sin-conexion', 0, 'No se pudo conectar con el generador.');
    }
    if (r.status === 401 && intento < 3) {
      const habiaClave = Boolean(claveGuardada());
      if (habiaClave) almacen.quitar('kantu.clave');
      if (await pedirClave(habiaClave)) return api(ruta, opciones, intento + 1);
      throw new ErrorApi('clave', 401, 'Se necesita la clave de acceso.');
    }
    if (!r.ok) {
      let cuerpo = {};
      try { cuerpo = await r.json(); } catch { /* respuesta sin JSON */ }
      const detalle = typeof cuerpo.detail === 'string' ? cuerpo.detail : '';
      throw new ErrorApi('http', r.status, detalle, cuerpo.codigo || '', Number(r.headers.get('Retry-After')) || 5);
    }
    return r.status === 204 ? null : r.json();
  }

  // Clave de acceso: solo aparece si el servidor la exige (responde 401)
  let promesaClave = null;
  function pedirClave(huboError) {
    if (promesaClave) return promesaClave;
    const dlg = $('#clave'), form = $('#claveForm'), input = $('#claveInput');
    $('#claveError').textContent = huboError ? 'La clave no es correcta.' : '';
    input.value = '';
    promesaClave = new Promise((resolver) => {
      const enviar = (e) => {
        e.preventDefault();
        const valor = input.value.trim();
        if (!valor) { $('#claveError').textContent = 'Escribe la clave.'; return; }
        almacen.poner('kantu.clave', valor);
        cerrar(true);
      };
      const cancelar = () => cerrar(false);
      function cerrar(ok) {
        form.removeEventListener('submit', enviar);
        dlg.removeEventListener('cancel', cancelar);
        if (dlg.open) dlg.close();
        promesaClave = null;
        resolver(ok);
      }
      form.addEventListener('submit', enviar);
      dlg.addEventListener('cancel', cancelar);
      dlg.showModal();
      input.focus();
    });
    return promesaClave;
  }

  /* ---------- estado del generador ---------- */
  const DISPONIBLE = ['listo', 'cargando'];
  let revisionPendiente = null;
  let modeloCargado = false;
  async function revisarServidor() {
    clearTimeout(revisionPendiente);
    try {
      estado.servidor = await api('/api/v1/salud');
    } catch (e) {
      estado.servidor = { estado: e.tipo === 'no-configurado' ? 'no-configurado' : 'sin-conexion', modo: null };
    }
    $('#avisoPrueba').hidden = estado.servidor.modo !== 'prueba';
    if (DISPONIBLE.includes(estado.servidor.estado) && !modeloCargado) await cargarModelo();
    actualizarInfoModelo();
    actualizarBoton();
    if (!DISPONIBLE.includes(estado.servidor.estado) && !estado.resultados.length) mostrarError();
    else if (!errorPanel.hidden && DISPONIBLE.includes(estado.servidor.estado)) renderResultados();
    // Mientras el modelo carga (unos segundos en la GPU), se vuelve a preguntar
    if (estado.servidor.estado === 'cargando') revisionPendiente = setTimeout(revisarServidor, 2500);
  }
  async function cargarModelo() {
    try {
      const m = await api('/api/v1/modelo');
      estado.modelo = { ...MODELO_RESPALDO, ...m, validado: { ...MODELO_RESPALDO.validado, ...m.validado },
        rangos: { ...MODELO_RESPALDO.rangos, ...m.rangos } };
      estado.adv = { pasos: estado.modelo.validado.pasos, cfg: estado.modelo.validado.cfg, strength: estado.modelo.validado.strength };
      modeloCargado = true;
      const [cats, plantillas] = await Promise.all([api('/api/v1/categorias'), api('/api/v1/plantillas')]);
      if (Array.isArray(cats) && cats.length) CATEGORIAS = cats;
      estado.plantillas = Array.isArray(plantillas) ? plantillas : [];
      renderCatalogo();
      aplicarAvanzadas();
    } catch { /* se mantienen los respaldos */ }
  }
  function actualizarInfoModelo() {
    const el = $('#infoModelo');
    const s = estado.servidor;
    el.hidden = !(s.estado === 'listo' && s.modo === 'real' && estado.modelo.nombre);
    el.textContent = estado.modelo.nombre + (s.gpu ? ' · GPU' : '');
  }

  /* ---------- Categorías ---------- */
  const fichas = $('#fichas');
  const refPlaceholder = (c, n = '') => '<div class="ref-ph"><span>' + esc(c.nombre + n) + '</span><small>Foto real del tejido<br>(pendiente)</small></div>';
  const refFoto = (c, i = 0, n = '') => (c.fotos && c.fotos[i])
    ? '<img class="ref-img" src="' + esc(url(c.fotos[i])) + '" alt="Tejido real ' + esc(c.nombre) + '" loading="lazy">'
    : refPlaceholder(c, n);

  function renderFichas() {
    fichas.innerHTML = CATEGORIAS.map((c) => `
      <article class="card ficha" data-id="${esc(c.id)}">
        <div class="ficha__info">
          <h2 class="ficha__nombre">${esc(c.nombre)}</h2>
          <p class="ficha__significado">${esc(c.descripcion)}</p>
          <p class="ficha__tags"><span class="tag">${esc(c.tipo)}</span>${(c.modalidades || []).includes('guiada') ? '<span class="tag">Con plantillas</span>' : ''}</p>
          <button type="button" class="btn btn--primary ficha__crear" data-crear="${esc(c.id)}">${icon('i-sparkles')}Crear con ${esc(c.nombre)}${icon('i-arrow')}</button>
        </div>
        <div class="ficha__tira">${[1, 2, 3, 4].map((n) => '<div class="ref">' + refFoto(c, n - 1, ' · ' + n) + '</div>').join('')}</div>
      </article>`).join('');
  }
  function filtrarFichas(texto = '') {
    const t = texto.trim().toLowerCase();
    let visibles = 0;
    fichas.querySelectorAll('.ficha').forEach((el) => {
      const c = catPor(el.dataset.id);
      const ok = !t || (c.nombre + ' ' + c.descripcion).toLowerCase().includes(t);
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

  /* ---------- Formulario ---------- */
  const sel = $('#selCategoria');
  const menu = $('.select__menu', sel);
  function renderMenu() {
    menu.innerHTML = CATEGORIAS.map((c) => '<li role="option" data-id="' + esc(c.id) + '"><b>' + esc(c.nombre) + '</b><small>' + esc(c.descripcion) + '</small></li>').join('');
  }
  function elegirCategoria(id) {
    if (!CATEGORIAS.some((c) => c.id === id)) return;
    const c = catPor(id);
    estado.categoria = id;
    $('.select__value', sel).textContent = c.nombre;
    menu.querySelectorAll('li').forEach((li) => li.setAttribute('aria-selected', String(li.dataset.id === id)));
    $('#catDesc').textContent = c.descripcion;
    renderModalidad();
  }
  sel.addEventListener('click', (e) => {
    const li = e.target.closest('li');
    if (li) elegirCategoria(li.dataset.id);
    sel.classList.toggle('is-open', !li && !sel.classList.contains('is-open'));
  });
  sel.addEventListener('keydown', (e) => {
    const items = [...menu.querySelectorAll('li')];
    const i = items.findIndex((li) => li.dataset.id === estado.categoria);
    if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); sel.classList.toggle('is-open'); }
    if (e.key === 'Escape') sel.classList.remove('is-open');
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      const siguiente = items[(i + (e.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length];
      if (siguiente) elegirCategoria(siguiente.dataset.id);
    }
  });
  document.addEventListener('click', (e) => { if (!sel.contains(e.target)) sel.classList.remove('is-open'); });

  const cantEl = $('#cantidad');
  cantEl.innerHTML = CANTIDADES.map((n) => '<button type="button" class="cant" role="radio" data-v="' + n + '" aria-label="' + n + ' propuestas"><b>' + n + '</b></button>').join('');
  function renderCantidad() {
    cantEl.querySelectorAll('.cant').forEach((b) => {
      const on = Number(b.dataset.v) === estado.cantidad;
      b.classList.toggle('is-on', on);
      b.setAttribute('aria-checked', String(on));
    });
  }
  cantEl.addEventListener('click', (e) => {
    const b = e.target.closest('.cant');
    if (!b || estado.generando) return;
    estado.cantidad = Number(b.dataset.v);
    renderCantidad();
  });

  // Modalidad: libre (texto) o guiada por plantilla (img2img). La guiada solo existe si el modelo la ofrece
  // y la categoría tiene plantillas íntegras.
  const modEl = $('#modalidad');
  const guiadaPosible = (c) => (estado.modelo.capacidades || []).includes('guiada') && (c.plantillas || []).length > 0;
  function renderModalidad() {
    const c = catPor(estado.categoria);
    const posible = guiadaPosible(c);
    if (estado.modalidad === 'guiada' && !posible) estado.modalidad = 'libre';
    modEl.querySelectorAll('.seg__btn').forEach((b) => {
      const on = b.dataset.v === estado.modalidad;
      b.classList.toggle('is-on', on);
      b.setAttribute('aria-checked', String(on));
      if (b.dataset.v === 'guiada') b.disabled = !posible;
    });
    const nota = $('#notaModalidad');
    const geometrica = /^geom/i.test(c.tipo || '');
    let texto = '';
    if (!posible && !(estado.modelo.capacidades || []).includes('guiada')) texto = 'La generación guiada no está disponible en este momento.';
    else if (!posible) texto = 'La generación guiada está disponible para los motivos geométricos con plantilla.';
    else if (estado.modalidad === 'libre' && geometrica) texto = 'Los motivos geométricos se reproducen mejor con la modalidad guiada por plantilla.';
    else if (estado.modalidad === 'guiada') texto = 'La estructura viene de la plantilla; el modelo aporta la apariencia de tejido.';
    nota.textContent = texto;
    nota.hidden = !texto;
    renderPlantillas();
    $('#advStrengthCampo').hidden = estado.modalidad !== 'guiada';
    actualizarAvisoAvanzadas();
    renderFoto();
  }
  modEl.addEventListener('click', (e) => {
    const b = e.target.closest('.seg__btn');
    if (!b || b.disabled || estado.generando) return;
    estado.modalidad = b.dataset.v;
    renderModalidad();
  });

  function renderPlantillas() {
    const campo = $('#campoPlantilla');
    const c = catPor(estado.categoria);
    const lista = (c.plantillas || []).map(plantillaPor).filter(Boolean);
    campo.hidden = estado.modalidad !== 'guiada' || !lista.length;
    if (campo.hidden) return;
    if (!lista.some((p) => p.id === estado.plantilla)) estado.plantilla = lista[0].id;
    $('#plantillas').innerHTML = lista.map((p) => `
      <button type="button" class="plantilla ${p.id === estado.plantilla ? 'is-on' : ''}" role="radio" aria-checked="${p.id === estado.plantilla}"
              data-id="${esc(p.id)}" title="${esc(p.descripcion)}">
        <img src="${esc(url(p.url))}" alt="Plantilla ${esc(p.variante)}" loading="lazy"><span>${esc(p.variante)}</span>
      </button>`).join('');
    $('#plantillaDesc').textContent = (plantillaPor(estado.plantilla) || {}).descripcion || '';
  }
  $('#plantillas').addEventListener('click', (e) => {
    const b = e.target.closest('.plantilla');
    if (!b || estado.generando) return;
    estado.plantilla = b.dataset.id;
    renderPlantillas();
    renderFoto();
  });

  // Recuadro de la izquierda: foto real del tejido o, en modalidad guiada, la plantilla elegida
  function renderFoto() {
    const c = catPor(estado.categoria);
    const p = estado.modalidad === 'guiada' ? plantillaPor(estado.plantilla) : null;
    $('#refFoto').innerHTML = p
      ? '<img class="ref-img" src="' + esc(url(p.url)) + '" alt="Plantilla ' + esc(p.variante) + '"><span class="etq etq--real">Plantilla ' + esc(p.variante) + '</span>'
      : refFoto(c) + '<span class="etq etq--real">Tejido real</span>';
  }

  // Semilla: vacía = aleatoria (la elige el servidor); con varias propuestas se usa semilla, semilla+1…
  const semillaEl = $('#semilla');
  $('#btnSemilla').addEventListener('click', () => { semillaEl.value = String(semillaAlAzar()); });

  // Opciones avanzadas: por defecto los valores validados del modelo activo
  const advEl = { pasos: $('#advPasos'), cfg: $('#advCfg'), strength: $('#advStrength') };
  function aplicarAvanzadas() {
    const { rangos } = estado.modelo;
    for (const k of Object.keys(advEl)) {
      advEl[k].min = rangos[k][0];
      advEl[k].max = rangos[k][1];
      advEl[k].value = estado.adv[k];
    }
    actualizarAvisoAvanzadas();
  }
  function leerAvanzadas() {
    const v = { pasos: numero(advEl.pasos.value), cfg: numero(advEl.cfg.value), strength: numero(advEl.strength.value) };
    const { rangos } = estado.modelo;
    const malos = Object.keys(v).filter((k) => (k !== 'strength' || estado.modalidad === 'guiada') &&
      (!Number.isFinite(v[k]) || v[k] < rangos[k][0] || v[k] > rangos[k][1] || (k === 'pasos' && !Number.isInteger(v[k]))));
    return { v, malos };
  }
  const noValidados = (p) => {
    const val = estado.modelo.validado;
    return p.pasos !== val.pasos || p.cfg !== val.cfg || (p.modalidad === 'guiada' && p.strength !== val.strength);
  };
  function actualizarAvisoAvanzadas() {
    const { v } = leerAvanzadas();
    $('#avisoNoValidado').hidden = !noValidados({ ...v, modalidad: estado.modalidad });
  }
  Object.values(advEl).forEach((el) => el.addEventListener('input', actualizarAvisoAvanzadas));
  $('#btnRestablecer').addEventListener('click', () => {
    estado.adv = { ...estado.modelo.validado };
    aplicarAvanzadas();
  });

  /* ---------- Resultados ---------- */
  const results = $('#results');
  const errorPanel = $('#errorPanel');
  const DIBUJO = '<svg class="dibujo" viewBox="0 0 100 100" aria-hidden="true">' +
    '<path class="t1" pathLength="1" d="M50 12 88 50 50 88 12 50Z"/>' +
    '<path class="t2" pathLength="1" d="M50 28 72 50 50 72 28 50Z"/>' +
    '<path class="t3" pathLength="1" d="M50 41 59 50 50 59 41 50Z"/>' +
    '<path class="t4" pathLength="1" d="M50 0v8M50 92v8M0 50h8M92 50h8"/>' +
    '<path class="t5" pathLength="1" d="M31 31 37 37M69 31 63 37M31 69 37 63M69 69 63 63"/></svg>';
  const actual = () => estado.resultados.find((r) => r.id === estado.seleccionado && !r.pendiente && !r.fallida);
  const resumenParams = (r) => (r.modalidad === 'guiada' ? 'Guiada ' + ((plantillaPor(r.plantilla) || {}).variante || '') : 'Libre') +
    (r.semilla != null ? ' · semilla ' + r.semilla : '');

  function renderResultados() {
    errorPanel.hidden = true;
    results.hidden = false;
    if (!estado.resultados.length) {
      results.innerHTML = '<p class="vacio vacio--resultados">Aún no hay propuestas. Elige un motivo y pulsa «Generar propuestas».</p>';
    } else {
      results.innerHTML = estado.resultados.map((r, i) => {
        if (r.fallida) {
          return '<div class="result result--fallida" data-slot="' + esc(r.id) + '">' + icon('i-alert') +
            '<b>No se pudo crear</b><small>' + esc(r.motivo || '') + (r.peticion.semilla != null ? ' · semilla ' + r.peticion.semilla : '') + '</small></div>';
        }
        if (r.pendiente) {
          // --t: tiempo que lleva dibujándose, para que la animación continúe (y no se reinicie) al volver a pintar
          const t = r.creando ? ' style="--t:-' + ((performance.now() - r.inicio) / 1000).toFixed(2) + 's"' : '';
          return '<div class="result result--cargando' + (r.creando ? ' is-creando' : '') + '" data-slot="' + esc(r.id) + '"' + t + '>' +
            (r.creando ? DIBUJO + '<small>' + esc(r.texto || ('Tejiendo ' + r.n + ' de ' + r.total + '…')) + '</small>' : '<small>En espera</small>') + '</div>';
        }
        const nombre = esc(catPor(r.categoria).nombre);
        return `
        <div class="result ${r.id === estado.seleccionado ? 'is-selected' : ''} ${r.nuevo ? 'is-nuevo' : ''}" data-id="${esc(r.id)}" data-slot="${esc(r.id)}" role="button" tabindex="0" aria-label="Propuesta ${i + 1} de ${nombre}">
          <img src="${esc(r.src)}" alt="Propuesta ${i + 1} de ${nombre}">
          <span class="result__info"><b>${nombre}</b><small>${esc(resumenParams(r))}</small></span>
          <button type="button" class="fav ${estado.favoritos.has(r.id) ? 'is-on' : ''}" data-fav="${esc(r.id)}" aria-label="Favorito">${icon('i-heart')}</button>
          <span class="badge">${icon('i-check')}</span>
        </div>`;
      }).join('');
    }
    actualizarAcciones();
  }
  function actualizarAcciones() {
    const hay = Boolean(actual());
    ['#btnDetalle', '#btnGuardar', '#btnPng'].forEach((s) => { $(s).disabled = !hay; });
    const fallidas = estado.resultados.filter((r) => r.fallida).length;
    const btn = $('#btnReintentar');
    btn.hidden = !fallidas || estado.generando;
    $('span', btn).textContent = 'Reintentar fallidas (' + fallidas + ')';
  }
  // Lleva la caja de Resultados hasta la propuesta indicada (solo se mueve la caja, no la página)
  function mostrarEnResultados(id) {
    const el = results.querySelector('[data-slot="' + id + '"]');
    if (!el) return;
    const rc = results.getBoundingClientRect(), re = el.getBoundingClientRect();
    if (re.top < rc.top || re.bottom > rc.bottom) results.scrollBy({ top: re.top - rc.top - 8, behavior: 'smooth' });
  }
  function seleccionar(id) {
    if (id === estado.seleccionado) return abrirDetalle();
    estado.seleccionado = id;
    renderResultados();
    mostrarEnResultados(id);
  }
  results.addEventListener('click', (e) => {
    if (e.target.closest('.fav')) return;
    const r = e.target.closest('.result[data-id]');
    if (r) seleccionar(r.dataset.id);
  });
  results.addEventListener('keydown', (e) => {
    const r = e.target.closest('.result[data-id]');
    if (r && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); seleccionar(r.dataset.id); }
  });
  document.querySelectorAll('.toggle__btn').forEach((b) => b.addEventListener('click', () => {
    document.querySelectorAll('.toggle__btn').forEach((x) => x.classList.toggle('is-active', x === b));
    results.classList.toggle('is-list', b.dataset.vista === 'lista');
  }));
  document.addEventListener('click', (e) => {
    const f = e.target.closest('.fav');
    if (!f) return;
    e.stopPropagation();
    const id = f.dataset.fav;
    estado.favoritos.has(id) ? estado.favoritos.delete(id) : estado.favoritos.add(id);
    f.classList.toggle('is-on');
  });

  /* ---------- Descargar, guardar, ver en grande ---------- */
  async function descargar(r) {
    if (!r) return;
    const nombre = 'kantu-' + r.categoria + '-' + r.modalidad + (r.semilla != null ? '-s' + r.semilla : '') + '-' + r.id.slice(0, 8) + '.png';
    try {
      const resp = await fetch(r.src);
      if (!resp.ok) throw new Error();
      const enlace = URL.createObjectURL(await resp.blob());
      const a = Object.assign(document.createElement('a'), { href: enlace, download: nombre });
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(enlace), 2000);
    } catch {
      toast('No se pudo descargar la imagen.');
    }
  }
  async function guardar(r) {
    if (!r) return;
    if (estado.misDisenos.some((d) => d.id === r.id)) { toast('Ya está en Mis diseños'); return; }
    try {
      const d = await api('/api/v1/disenos', { method: 'POST', body: JSON.stringify({ id: r.id }) });
      estado.misDisenos.unshift(desdeApi(d));
      renderMis();
      toast('Guardado en Mis diseños');
    } catch (e) {
      toast(e.status === 404 ? 'Esa imagen ya no está disponible.' : (e.tipo === 'clave' ? e.message : 'No se pudo guardar. Inténtalo de nuevo.'));
    }
  }
  $('#btnDetalle').addEventListener('click', () => abrirDetalle());
  $('#btnGuardar').addEventListener('click', () => guardar(actual()));
  $('#btnPng').addEventListener('click', () => descargar(actual()));

  const dlg = $('#detalle');
  function abrirDetalle(r = actual()) {
    if (!r) return;
    const c = catPor(r.categoria);
    const p = plantillaPor(r.plantilla);
    dlg.dataset.id = r.id;
    $('#detImg').src = r.src;
    $('#detImg').alt = 'Propuesta de ' + c.nombre;
    $('#detTitulo').textContent = c.nombre;
    $('#detDesc').textContent = c.descripcion;
    const filas = [
      ['Modalidad', MODALIDADES[r.modalidad] || r.modalidad],
      ...(r.modalidad === 'guiada' ? [['Plantilla', p ? 'Plantilla ' + p.variante : (r.plantilla || '')], ['Strength', r.strength]] : []),
      ['Semilla', r.semilla], ['Pasos', r.pasos], ['CFG', r.cfg],
      ['Parámetros', r.validados === false ? 'No validados experimentalmente' : (r.validados ? 'Validados' : '—')],
      ['Modelo', r.modelo || '—'],
      ['Creada', fechaLarga(r.fecha) + (r.duracion ? ' · ' + r.duracion + ' s' : '')],
    ];
    $('#detParams').innerHTML = filas.map(([k, v]) => '<dt>' + esc(k) + '</dt><dd>' + esc(v ?? '—') + '</dd>').join('');
    if (!dlg.open) dlg.showModal();
  }
  const detActual = () => estado.resultados.find((r) => r.id === dlg.dataset.id) || estado.misDisenos.find((r) => r.id === dlg.dataset.id);
  $('#detCerrar').addEventListener('click', () => dlg.close());
  dlg.addEventListener('click', (e) => { if (e.target === dlg) dlg.close(); });
  $('#detPng').addEventListener('click', () => descargar(detActual()));
  $('#detGuardar').addEventListener('click', () => guardar(detActual()));
  $('#detVariante').addEventListener('click', () => {
    const r = detActual();
    if (!r) return;
    dlg.close();
    elegirCategoria(r.categoria);
    irA('inicio');
    // Mismos ajustes (modalidad, plantilla, pasos, CFG, strength) con una semilla nueva
    generar(1, { categoria: r.categoria, modalidad: r.modalidad, plantilla: r.plantilla, base: null,
      pasos: r.pasos, cfg: r.cfg, strength: r.strength });
  });

  /* ---------- Generar ---------- */
  const btnGenerar = $('#btnGenerar');
  const btnDetener = $('#btnDetener');
  function actualizarBoton(texto) {
    const s = estado.servidor.estado;
    const preparando = s === 'cargando';
    const noDisponible = !DISPONIBLE.includes(s);
    btnGenerar.disabled = estado.generando || preparando || noDisponible;
    btnDetener.hidden = !estado.generando;
    $('#btnGenerarTxt').textContent = texto ||
      (preparando ? 'Preparando el generador…' : noDisponible ? 'Generación no disponible' : 'Generar propuestas');
  }
  function mostrarError() {
    results.hidden = true;
    errorPanel.hidden = false;
    ['#btnDetalle', '#btnGuardar', '#btnPng'].forEach((s) => { $(s).disabled = true; });
    const sinConfigurar = estado.servidor.estado === 'no-configurado';
    errorPanel.innerHTML = icon('i-alert') + '<h3>La generación está temporalmente no disponible</h3>' +
      '<p>' + (sinConfigurar
        ? 'Esta versión de la web todavía no está conectada a un servidor de generación con GPU. Mientras tanto puedes explorar las categorías de motivos.'
        : 'No se pudo conectar con el generador. Si estás en el equipo con la GPU, comprueba que el backend esté encendido; si no, inténtalo más tarde.') + '</p>' +
      (sinConfigurar ? '' : '<button type="button" class="btn btn--ghost" id="reintentar">' + icon('i-refresh') + 'Reintentar</button>');
    const b = $('#reintentar');
    if (b) b.addEventListener('click', async () => {
      await revisarServidor();
      if (DISPONIBLE.includes(estado.servidor.estado)) renderResultados();
      else toast('El generador sigue sin responder.');
    });
  }
  function segundosEstimados() {
    return estado.segundosPorImagen || ESTIMADO_INICIAL[estado.servidor.modo] || ESTIMADO_INICIAL.real;
  }

  // Lee el formulario y devuelve los ajustes de la tanda, o null si algo no es válido
  function leerFormulario() {
    const base = semillaEl.value.trim() === '' ? null : numero(semillaEl.value);
    if (base !== null && (!Number.isInteger(base) || base < 0 || base > SEMILLA_MAX)) {
      toast('La semilla debe ser un número entero entre 0 y ' + SEMILLA_MAX + '.');
      semillaEl.focus();
      return null;
    }
    const { v, malos } = leerAvanzadas();
    if (malos.length) {
      $('#avanzadas').open = true;
      toast('Revisa las opciones avanzadas: ' + malos.join(', ') + ' fuera del rango permitido.');
      return null;
    }
    if (estado.modalidad === 'guiada' && !estado.plantilla) { toast('Elige una plantilla.'); return null; }
    return { categoria: estado.categoria, modalidad: estado.modalidad, plantilla: estado.modalidad === 'guiada' ? estado.plantilla : null,
      base, pasos: v.pasos, cfg: v.cfg, strength: estado.modalidad === 'guiada' ? v.strength : null };
  }

  function cuerpo(p) {
    const datos = { categoria: p.categoria, pasos: p.pasos, cfg: p.cfg };
    if (p.semilla != null) datos.semilla = p.semilla;
    if (p.modalidad === 'guiada') Object.assign(datos, { plantilla: p.plantilla, strength: p.strength });
    return JSON.stringify(datos);
  }
  // Una imagen: con tiempo máximo, cancelable con «Detener», y reintento si la GPU está ocupada
  async function pedirImagen(hueco) {
    for (let intento = 0; ; intento++) {
      const ctrl = new AbortController();
      estado.controlador = ctrl;
      let agotado = false;
      const reloj = setTimeout(() => { agotado = true; ctrl.abort(); }, TIEMPO_MAX_IMAGEN_MS);
      try {
        return await api('/api/v1/generaciones/' + hueco.peticion.modalidad, { method: 'POST', body: cuerpo(hueco.peticion), signal: ctrl.signal });
      } catch (e) {
        if (e.tipo === 'abortado' && agotado) throw new ErrorApi('tiempo', 0, 'Tardó demasiado.');
        if (e.status === 503 && e.codigo === 'ocupado' && intento < REINTENTOS_OCUPADO && !estado.detener) {
          hueco.texto = 'Generador ocupado, reintentando…';
          renderResultados();
          await espera(e.reintentar * 1000);
          continue;
        }
        throw e;
      } finally {
        clearTimeout(reloj);
        estado.controlador = null;
      }
    }
  }

  // Procesa los huecos uno a uno (nunca hay más de una solicitud en curso desde esta pestaña)
  async function procesar(huecos) {
    estado.generando = true;
    estado.detener = false;
    cantEl.classList.add('is-bloqueada');
    btnGenerar.classList.add('is-progreso');
    btnGenerar.style.setProperty('--p', '0%');
    results.scrollTo({ top: 0 });
    let hechas = 0, fallidas = 0, fallo = null;
    for (let i = 0; i < huecos.length; i++) {
      if (estado.detener) break;
      const hueco = huecos[i];
      Object.assign(hueco, { creando: true, fallida: false, pendiente: true, inicio: performance.now(), texto: '' });
      actualizarBoton('Tejiendo ' + (i + 1) + ' de ' + huecos.length + '…');
      // La barra avanza hasta esta propuesta durante el tiempo que suele tardar una imagen
      btnGenerar.style.setProperty('--dur', Math.round(segundosEstimados() * 1000) + 'ms');
      void btnGenerar.offsetWidth;
      btnGenerar.style.setProperty('--p', Math.round(((i + 1) / huecos.length) * 100) + '%');
      renderResultados();
      mostrarEnResultados(hueco.id);
      const inicio = performance.now();
      try {
        const d = await pedirImagen(hueco);
        const seg = (performance.now() - inicio) / 1000;
        estado.segundosPorImagen = estado.segundosPorImagen ? (estado.segundosPorImagen * 0.6 + seg * 0.4) : seg;
        estado.resultados.forEach((r) => { r.nuevo = false; }); // solo la recién terminada aparece con animación
        Object.assign(hueco, desdeApi(d), { pendiente: false, creando: false, nuevo: true });
        estado.seleccionado = hueco.id;
        hechas++;
      } catch (e) {
        if (e.tipo === 'abortado' && estado.detener) break;
        // Errores de una sola imagen: se marca y la tanda sigue
        if (e.tipo === 'tiempo' || e.status === 500 || (e.status === 503 && e.codigo === 'ocupado')) {
          Object.assign(hueco, { pendiente: false, creando: false, fallida: true,
            motivo: e.tipo === 'tiempo' ? 'Tardó demasiado' : e.status === 500 ? 'Error al generar' : 'Generador ocupado' });
          fallidas++;
        } else {
          fallo = e;   // sin conexión, generador caído, clave, límite o solicitud inválida: se detiene la tanda
          break;
        }
      }
      renderResultados();
      mostrarEnResultados(hueco.id);
    }
    // Lo que no llegó a pedirse se quita (las fallidas se quedan para poder reintentarlas)
    estado.resultados = estado.resultados.filter((r) => !r.pendiente);
    btnGenerar.classList.remove('is-progreso');
    btnGenerar.style.setProperty('--p', '0%');
    estado.generando = false;
    cantEl.classList.remove('is-bloqueada');
    actualizarBoton();
    renderResultados();
    return { hechas, fallidas, fallo, detenida: estado.detener };
  }

  function informar({ hechas, fallidas, fallo, detenida }, total) {
    if (detenida) { toast('Generación detenida. ' + hechas + ' de ' + total + ' creadas.'); return; }
    if (!fallo) {
      if (!fallidas) toast(total === 1 ? 'Propuesta lista' : total + ' propuestas listas');
      else toast('Se crearon ' + hechas + ' de ' + total + '. Puedes reintentar las que fallaron.');
      return;
    }
    if (fallo.tipo === 'sin-conexion' || fallo.tipo === 'no-configurado' || fallo.status === 503 || fallo.status === 404) {
      revisarServidor().then(() => {
        if (!hechas && !estado.resultados.length) mostrarError();
        else toast('Se crearon ' + hechas + ' de ' + total + '. El generador dejó de responder.');
      });
    } else if (fallo.status === 429) {
      toast(fallo.message || 'Demasiadas solicitudes seguidas. Espera un momento.');
    } else if (fallo.tipo === 'clave') {
      toast(fallo.message);
    } else if (fallo.status === 422) {
      toast(fallo.message || 'Hay un ajuste no válido.');
    } else {
      toast(hechas ? 'Se crearon ' + hechas + ' de ' + total + '.' : 'No se pudo crear la propuesta. Inténtalo de nuevo.');
    }
  }

  async function generar(cantidad, ajustes) {
    if (estado.generando || !ajustes) return;
    if (estado.servidor.estado === 'cargando') { toast('El generador se está preparando. Inténtalo en unos segundos.'); return; }
    const n = Math.min(Math.max(1, cantidad), Math.max(...CANTIDADES));
    const tanda = Array.from({ length: n }, (_, i) => ({
      id: 'p' + (seq++), pendiente: true, n: i + 1, total: n,
      peticion: { ...ajustes, semilla: ajustes.base == null ? null : (ajustes.base + i) % (SEMILLA_MAX + 1) },
    }));
    estado.resultados.forEach((r) => { r.nuevo = false; });
    estado.resultados.unshift(...tanda);
    informar(await procesar(tanda), n);
  }
  async function reintentarFallidas() {
    if (estado.generando) return;
    const fallidas = estado.resultados.filter((r) => r.fallida);
    if (!fallidas.length) return;
    fallidas.forEach((h, i) => Object.assign(h, { n: i + 1, total: fallidas.length }));
    informar(await procesar(fallidas), fallidas.length);
  }
  $('#btnReintentar').addEventListener('click', reintentarFallidas);
  btnDetener.addEventListener('click', () => {
    estado.detener = true;
    if (estado.controlador) estado.controlador.abort();
    actualizarBoton('Deteniendo…');
  });
  $('#formPropuesta').addEventListener('submit', (e) => {
    e.preventDefault();
    generar(estado.cantidad, leerFormulario());
  });

  /* ---------- Mis diseños ---------- */
  const misGrid = $('#misGrid');
  const misVacio = $('#misVacio');
  const chips = $('#misChips');
  function renderChips() {
    chips.innerHTML = [{ id: 'todas', nombre: 'Todas' }, ...CATEGORIAS].map((c) =>
      '<button type="button" class="chip" role="tab" data-filtro="' + esc(c.id) + '">' + esc(c.nombre) + '</button>').join('');
  }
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
      const nombre = esc(catPor(d.categoria).nombre);
      return `
      <div class="design" data-id="${esc(d.id)}">
        <div class="design__img"><img src="${esc(d.src)}" alt="Diseño de ${nombre}" loading="lazy"></div>
        <div class="design__foot">
          <span class="design__cat">${nombre}<small>${fechaCorta(d.fecha)} · ${esc(d.modalidad === 'guiada' ? 'Guiada' : 'Libre')}</small></span>
          <button type="button" class="design__more" aria-label="Opciones" aria-haspopup="menu" aria-expanded="false">${icon('i-more')}</button>
        </div>
        <div class="design__menu" role="menu" hidden>
          <button type="button" role="menuitem" data-accion="ver">${icon('i-eye')}Ver en grande</button>
          <button type="button" role="menuitem" data-accion="png">${icon('i-download')}Descargar imagen</button>
          <button type="button" role="menuitem" data-accion="eliminar">${icon('i-plus')}Eliminar</button>
        </div>
      </div>`;
    }).join('');
    misVacio.hidden = lista.length > 0;
    misVacio.textContent = estado.misCargados === null ? 'Cargando tus diseños…'
      : estado.misCargados === false ? 'Tus diseños se guardan en el servidor de generación, que ahora no está disponible.'
        : estado.misDisenos.length ? 'No hay diseños que coincidan' : 'Aún no tienes diseños guardados';
  }
  async function cargarMisDisenos() {
    try {
      estado.misDisenos = (await api('/api/v1/disenos')).map(desdeApi);
      estado.misCargados = true;
    } catch {
      estado.misCargados = false;
    }
    renderMis();
  }
  async function eliminar(d) {
    try {
      await api('/api/v1/disenos/' + encodeURIComponent(d.id), { method: 'DELETE' });
    } catch (e) {
      if (e.status !== 404) { toast('No se pudo eliminar. Inténtalo de nuevo.'); return; }
    }
    estado.misDisenos = estado.misDisenos.filter((x) => x.id !== d.id);
    renderMis();
    toast('Diseño eliminado');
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
    const card = e.target.closest('.design[data-id]');
    if (!card) return;
    const more = e.target.closest('.design__more');
    if (more) {
      const m = $('.design__menu', card);
      const abrir = m.hidden;
      cerrarMenus();
      m.hidden = !abrir;
      more.setAttribute('aria-expanded', String(abrir));
      return;
    }
    const d = estado.misDisenos.find((x) => x.id === card.dataset.id);
    if (!d) return;
    const accion = e.target.closest('[data-accion]')?.dataset.accion;
    if (!accion) { if (e.target.closest('.design__img')) abrirDetalle(d); return; }
    cerrarMenus();
    if (accion === 'ver') abrirDetalle(d);
    if (accion === 'png') descargar(d);
    if (accion === 'eliminar') eliminar(d);
  });
  document.addEventListener('click', (e) => { if (!e.target.closest('.design')) cerrarMenus(); });

  /* ---------- Vistas (enrutador por hash) y buscador ---------- */
  const VISTAS = ['inicio', 'categorias', 'mis-disenos'];
  const vistaActual = () => { const h = location.hash.slice(1); return VISTAS.includes(h) ? h : 'inicio'; };
  const irA = (vista) => { location.hash = vista; };
  const buscar = $('#buscar');
  const PLACEHOLDER = {
    inicio: 'Buscar motivos o diseños...',
    categorias: 'Buscar motivos (p. ej. ciervos, rombo)...',
    'mis-disenos': 'Buscar en mis diseños por motivo...',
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

  /* ---------- Arranque ---------- */
  function renderCatalogo() {
    renderFichas();
    renderMenu();
    renderChips();
    elegirCategoria(CATEGORIAS.some((c) => c.id === estado.categoria) ? estado.categoria : CATEGORIAS[0].id);
    filtrarFichas(vistaActual() === 'categorias' ? buscar.value : '');
    renderMis();
  }

  renderCatalogo();
  renderCantidad();
  aplicarAvanzadas();
  actualizarBoton();
  renderResultados();
  mostrarVista();
  revisarServidor().then(() => { if (API !== null) cargarMisDisenos(); else { estado.misCargados = false; renderMis(); } });
})();
