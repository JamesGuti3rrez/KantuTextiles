// Kantu Textiles — web del generador de motivos de Sikka.
// Habla con el backend FastAPI (contrato /api/v1, ver docs/INTEGRACION_MODELO.md).
(() => {
  'use strict';

  // URL del backend: '' = el mismo servidor que entrega la página; null = no configurado (p. ej. Vercel sin backend)
  const API = window.KANTU_API === null ? null : String(window.KANTU_API ?? '').replace(/\/+$/, '');
  // Fotos reales de cada motivo incluidas en la propia web (colección Motif-Sikka-ROI v2, CC BY 4.0),
  // para que se vean aunque el servidor del modelo no esté disponible
  const fotosLocales = (id) => [1, 2, 3, 4].map((n) => 'assets/img/referencias/' + id + '-' + n + '.jpg');
  // Respaldo por si la API no responde al abrir la página (la lista real viene de /api/v1/categorias)
  const CATEGORIAS_RESPALDO = [
    { id: 'burung', nombre: 'Burung', descripcion: 'Aves estilizadas, ramas y flores.', tipo: 'Figurativo', fotos: [] },
    { id: 'manu_ata_bian', nombre: 'Manu Ata Bian', descripcion: 'Figuras humanas estilizadas, con brazos extendidos.', tipo: 'Figurativo', fotos: [] },
    { id: 'ruha', nombre: 'Ruha', descripcion: 'Ciervos con cornamenta y elementos florales.', tipo: 'Figurativo', fotos: [] },
    { id: 'medeng_laa_waler', nombre: 'Medeng Laa Waler', descripcion: 'Columnas y medallones ovalados.', tipo: 'Geométrico', fotos: [] },
    { id: 'medeng_talin', nombre: 'Medeng Talin', descripcion: 'Retícula densa de flores, cruces y rosetas.', tipo: 'Geométrico', fotos: [] },
    { id: 'medeng_turan_rua', nombre: 'Medeng Turan Rua', descripcion: 'Rombo o diamante central con ornamentos geométricos.', tipo: 'Geométrico', fotos: [] },
    { id: 'sese_weor', nombre: 'Sese Weor', descripcion: 'Figuras angulares con ganchos, peines y zigzags.', tipo: 'Geométrico', fotos: [] },
  ].map((c) => ({ ...c, fotos: fotosLocales(c.id) }));
  const ESTILOS = { fiel: 'Fiel al motivo', equilibrado: 'Equilibrado', creativo: 'Más creativo' };
  // Cada estilo se traduce en el servidor a cuánto se ciñe la imagen a la descripción del motivo
  const CFG_ESTILO = { fiel: 10, equilibrado: 7.5, creativo: 5 };
  const estiloDeCfg = (cfg) => (cfg >= 9 ? 'fiel' : cfg != null && cfg <= 6 ? 'creativo' : 'equilibrado');
  const REINTENTOS_OCUPADO = 3;
  const CANTIDADES = [4, 8, 12, 16];
  // Tiempo estimado por imagen (s) hasta medir el real; sirve para que la barra del botón avance de forma pareja
  const ESTIMADO_INICIAL = { prueba: 1, real: 4 };

  let CATEGORIAS = CATEGORIAS_RESPALDO;
  const catPor = (id) => CATEGORIAS.find((c) => c.id === id) || { id, nombre: id, descripcion: '', tipo: '', fotos: [] };

  const estado = {
    categoria: CATEGORIAS[0].id,
    cantidad: 4,
    estilo: 'equilibrado',
    servidor: { estado: 'cargando', modo: null },
    resultados: [],
    seleccionado: null,
    favoritos: new Set(),
    misDisenos: [],
    misCargados: null, // null: cargando · true: listo · false: no se pudo
    filtroMis: 'todas',
    busquedaMis: '',
    generando: false,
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
    toastT = setTimeout(() => toastEl.classList.remove('is-on'), 2800);
  }
  const fechaCorta = (d) => d.toLocaleDateString('es-PE', { day: 'numeric', month: 'short' });
  const fechaLarga = (d) => d.toLocaleString('es-PE', { dateStyle: 'medium', timeStyle: 'short' });
  const desdeApi = (d) => ({ id: d.id, src: url(d.url_imagen), categoria: d.categoria, estilo: estiloDeCfg(d.cfg), semilla: d.semilla, fecha: new Date(d.creado) });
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

  /* ---------- cliente de la API ---------- */
  class ErrorApi extends Error {
    constructor(tipo, status, mensaje, codigo = '', reintentar = 5) { super(mensaje); Object.assign(this, { tipo, status, codigo, reintentar }); }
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
    } catch {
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
  let revisionPendiente = null;
  async function revisarServidor() {
    clearTimeout(revisionPendiente);
    try {
      estado.servidor = await api('/api/v1/salud');
    } catch {
      estado.servidor = { estado: 'sin-conexion', modo: null };
    }
    $('#avisoPrueba').hidden = estado.servidor.modo !== 'prueba';
    actualizarBoton();
    // Mientras el modelo carga (unos segundos en la GPU), se vuelve a preguntar
    if (estado.servidor.estado === 'cargando') revisionPendiente = setTimeout(revisarServidor, 2500);
  }

  /* ---------- Categorías ---------- */
  const fichas = $('#fichas');
  const refPlaceholder = (c, n = '') => '<div class="ref-ph"><span>' + esc(c.nombre + n) + '</span><small>Foto real del tejido<br>(pendiente)</small></div>';
  // Las fotos propias de la web se piden a ella misma; las que envía el servidor, al servidor
  const fotoUrl = (ruta) => (ruta.startsWith('assets/') ? ruta : url(ruta));
  const refFoto = (c, i = 0, n = '') => (c.fotos && c.fotos[i])
    ? '<img class="ref-img" src="' + esc(fotoUrl(c.fotos[i])) + '" alt="Tejido real ' + esc(c.nombre) + '" loading="lazy">'
    : refPlaceholder(c, n);

  function renderFichas() {
    fichas.innerHTML = CATEGORIAS.map((c) => `
      <article class="card ficha" data-id="${esc(c.id)}">
        <div class="ficha__info">
          <h2 class="ficha__nombre">${esc(c.nombre)}</h2>
          <p class="ficha__significado">${esc(c.descripcion)}</p>
          <p class="ficha__tags"><span class="tag">${esc(c.tipo)}</span></p>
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
    $('#refFoto').innerHTML = refFoto(c) + '<span class="etq etq--real">Tejido real</span>';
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
  $('#estilo').addEventListener('click', (e) => {
    const b = e.target.closest('.seg__btn');
    if (!b) return;
    estado.estilo = b.dataset.v;
    $('#estilo').querySelectorAll('.seg__btn').forEach((x) => x.classList.toggle('is-on', x === b));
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
  const actual = () => estado.resultados.find((r) => r.id === estado.seleccionado && !r.pendiente);

  function renderResultados() {
    errorPanel.hidden = true;
    results.hidden = false;
    if (!estado.resultados.length) {
      results.innerHTML = '<p class="vacio vacio--resultados">Aún no hay propuestas. Elige un motivo y pulsa «Generar propuestas».</p>';
    } else {
      results.innerHTML = estado.resultados.map((r, i) => {
        if (r.pendiente) {
          // --t: tiempo que lleva dibujándose, para que la animación continúe (y no se reinicie) al volver a pintar
          const t = r.creando ? ' style="--t:-' + ((performance.now() - r.inicio) / 1000).toFixed(2) + 's"' : '';
          return '<div class="result result--cargando' + (r.creando ? ' is-creando' : '') + '" data-slot="' + esc(r.id) + '"' + t + '>' +
            (r.creando ? DIBUJO + '<small>Tejiendo ' + r.n + ' de ' + r.total + '…</small>' : '<small>En espera</small>') + '</div>';
        }
        const nombre = esc(catPor(r.categoria).nombre);
        return `
        <div class="result ${r.id === estado.seleccionado ? 'is-selected' : ''} ${r.nuevo ? 'is-nuevo' : ''}" data-id="${esc(r.id)}" data-slot="${esc(r.id)}" role="button" tabindex="0" aria-label="Propuesta ${i + 1} de ${nombre}">
          <img src="${esc(r.src)}" alt="Propuesta ${i + 1} de ${nombre}">
          <span class="result__info"><b>${nombre}</b><small>${esc(ESTILOS[r.estilo] || '')}</small></span>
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
    const nombre = 'kantu-' + r.categoria + '-' + r.id.slice(0, 8) + '.png';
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
    dlg.dataset.id = r.id;
    $('#detImg').src = r.src;
    $('#detImg').alt = 'Propuesta de ' + c.nombre;
    $('#detTitulo').textContent = c.nombre;
    $('#detDesc').textContent = c.descripcion;
    $('#detParams').innerHTML = [['Estilo', ESTILOS[r.estilo] || ''], ['Creada', fechaLarga(r.fecha)]]
      .map(([k, v]) => '<dt>' + k + '</dt><dd>' + esc(v) + '</dd>').join('');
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
    generar(1, r.estilo);
  });

  /* ---------- Generar ---------- */
  const btnGenerar = $('#btnGenerar');
  function actualizarBoton(texto) {
    const preparando = estado.servidor.estado === 'cargando';
    btnGenerar.disabled = estado.generando || preparando;
    $('#btnGenerarTxt').textContent = texto || (preparando ? 'Preparando el generador…' : 'Generar propuestas');
  }
  function mostrarError() {
    results.hidden = true;
    errorPanel.hidden = false;
    ['#btnDetalle', '#btnGuardar', '#btnPng'].forEach((s) => { $(s).disabled = true; });
    errorPanel.innerHTML = icon('i-alert') + '<h3>El generador no está disponible en este momento</h3>' +
      '<p>No es un problema de tu diseño. Vuelve a intentarlo en unos minutos; si continúa, avisa al equipo técnico.</p>' +
      '<button type="button" class="btn btn--ghost" id="reintentar">' + icon('i-refresh') + 'Reintentar</button>';
    $('#reintentar').addEventListener('click', async () => {
      await revisarServidor();
      if (['listo', 'cargando'].includes(estado.servidor.estado)) renderResultados();
      else toast('El generador sigue sin responder.');
    });
  }
  function segundosEstimados() {
    return estado.segundosPorImagen || ESTIMADO_INICIAL[estado.servidor.modo] || ESTIMADO_INICIAL.real;
  }

  // Una imagen; si el generador está ocupado con otra persona, espera y lo vuelve a intentar
  async function pedirImagen(categoria, estilo, intento = 0) {
    try {
      return await api('/api/v1/generaciones/libre', { method: 'POST',
        body: JSON.stringify({ categoria, cfg: CFG_ESTILO[estilo] ?? CFG_ESTILO.equilibrado }) });
    } catch (e) {
      if (e.status === 503 && e.codigo === 'ocupado' && intento < REINTENTOS_OCUPADO) {
        await espera(Math.min(e.reintentar, 15) * 1000);
        return pedirImagen(categoria, estilo, intento + 1);
      }
      throw e;
    }
  }

  async function generar(cantidad, estilo) {
    if (estado.generando) return;
    if (estado.servidor.estado === 'cargando') { toast('El generador se está preparando. Inténtalo en unos segundos.'); return; }
    estado.generando = true;
    cantEl.classList.add('is-bloqueada');
    const categoria = estado.categoria;
    const tanda = Array.from({ length: cantidad }, (_, i) => ({ id: 'p' + (seq++), pendiente: true, n: i + 1, total: cantidad }));
    estado.resultados.forEach((r) => { r.nuevo = false; });
    estado.resultados.unshift(...tanda);
    btnGenerar.classList.add('is-progreso');
    btnGenerar.style.setProperty('--p', '0%');
    results.scrollTo({ top: 0 });
    let hechas = 0;
    let fallo = null;
    for (let i = 0; i < cantidad; i++) {
      const hueco = tanda[i];
      hueco.creando = true;
      hueco.inicio = performance.now();
      actualizarBoton('Tejiendo ' + (i + 1) + ' de ' + cantidad + '…');
      // La barra avanza hasta esta propuesta durante el tiempo que suele tardar una imagen
      btnGenerar.style.setProperty('--dur', Math.round(segundosEstimados() * 1000) + 'ms');
      void btnGenerar.offsetWidth;
      btnGenerar.style.setProperty('--p', Math.round(((i + 1) / cantidad) * 100) + '%');
      renderResultados();
      mostrarEnResultados(hueco.id);
      const inicio = performance.now();
      try {
        const d = await pedirImagen(categoria, estilo);
        const seg = (performance.now() - inicio) / 1000;
        estado.segundosPorImagen = estado.segundosPorImagen ? (estado.segundosPorImagen * 0.6 + seg * 0.4) : seg;
        estado.resultados.forEach((r) => { r.nuevo = false; }); // solo la recién terminada aparece con animación
        Object.assign(hueco, desdeApi(d), { pendiente: false, creando: false, nuevo: true });
        estado.seleccionado = hueco.id;
        hechas++;
      } catch (e) {
        fallo = e;
        break;
      }
      renderResultados();
      mostrarEnResultados(hueco.id);
    }
    if (fallo) estado.resultados = estado.resultados.filter((r) => !r.pendiente);
    btnGenerar.classList.remove('is-progreso');
    btnGenerar.style.setProperty('--p', '0%');
    estado.generando = false;
    cantEl.classList.remove('is-bloqueada');
    actualizarBoton();
    renderResultados();
    if (!fallo) {
      toast(cantidad === 1 ? 'Propuesta lista' : cantidad + ' propuestas listas');
      return;
    }
    // ¿Qué pasó?
    if (fallo.tipo === 'sin-conexion' || fallo.tipo === 'no-configurado' || fallo.status === 503) {
      await revisarServidor();
      if (hechas === 0) mostrarError();
      else toast('Se crearon ' + hechas + ' de ' + cantidad + '. El generador dejó de responder.');
    } else if (fallo.status === 429) {
      toast(fallo.message || 'Demasiadas solicitudes seguidas. Espera un momento.');
    } else if (fallo.tipo === 'clave') {
      toast(fallo.message);
    } else {
      toast(hechas ? 'Se crearon ' + hechas + ' de ' + cantidad + '. Una propuesta no se pudo crear.' : 'No se pudo crear la propuesta. Inténtalo de nuevo.');
    }
  }
  $('#formPropuesta').addEventListener('submit', (e) => {
    e.preventDefault();
    generar(estado.cantidad, estado.estilo);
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
          <span class="design__cat">${nombre}<small>${fechaCorta(d.fecha)}</small></span>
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
      : estado.misCargados === false ? 'No se pudieron cargar tus diseños.'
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
  async function cargarCategorias() {
    try {
      const lista = await api('/api/v1/categorias');
      if (Array.isArray(lista) && lista.length) {
        CATEGORIAS = lista.map((c) => ({ ...c, fotos: c.fotos && c.fotos.length ? c.fotos : fotosLocales(c.id) }));
      }
    } catch { /* se queda la lista de respaldo */ }
    renderCatalogo();
  }

  renderCatalogo();
  renderCantidad();
  actualizarBoton();
  renderResultados();
  mostrarVista();
  cargarCategorias();
  revisarServidor();
  cargarMisDisenos();
})();
