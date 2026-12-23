'use strict';

/* DesDiBot — cliente PWA sin frameworks. Toda cifra mostrada es DEMO/PAPER. */

const $ = (id) => document.getElementById(id);
const clone = (value) => JSON.parse(JSON.stringify(value));
const APP_TIMEZONE = 'America/Caracas';
const APP_TZ_LABEL = 'Caracas, GMT-4';
const nf2 = new Intl.NumberFormat('es-ES', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const nfRisk = new Intl.NumberFormat('es-ES', { minimumFractionDigits: 2, maximumFractionDigits: 2, useGrouping: 'always' });
const USERNAME_RE = /^[a-z0-9](?:[a-z0-9._-]{1,30}[a-z0-9])$/;
// Única fuente de los títulos de cabecera para las seis vistas. Tanto setView
// como renderChrome (que corre con cada evento SSE) deben conocerlas todas.
const VIEW_TITLES = {
  dashboard: ['CENTRO DE CONTROL', 'Resumen'],
  config: ['ESTRATEGIA Y RIESGO', 'Parámetros'],
  activity: ['REGISTRO Y OPERACIONES', 'Actividad'],
  backtest: ['LABORATORIO HISTÓRICO · SIN ÓRDENES', 'Backtesting'],
  okx: ['TRADING MULTICUENTA · OKX', 'OKX'],
  testnet: ['TRADING MULTICUENTA · BINANCE', 'Binance'],
};
const state = {
  meta: null, schema: null, defaults: null, current: null, savedConfig: null, draft: null,
  savedVersion: null, csrf: null, view: 'dashboard', sse: null, pollTimer: null,
  saveBusy: false, deferredPrompt: null, confirmResolver: null,
  fieldSpecs: new Map(), activitySeq: 0, authMode: 'login', booted: false, authReady: false, user: null, users: [], accessForced: false, resetUserId: null, realAccount: null, realBusy: false, okxReal: null, okxRealBusy: false,
  testnet: null, testnetBusy: false, testnetLoading: false, testnetTimer: null, backtestBusy: false, backtestDatasets: null,
  lastBacktest: null, backtestApplyBusy: false, backtestAppliedVersion: null,
  okx: null, okxBusy: false, okxLoading: false, okxLive: null, okxLiveBusy: false, okxLiveLoading: false, okxVenue: 'demo', binanceVenue: 'bt', binanceLive: null, binanceLiveBusy: false, binanceLiveLoading: false, provider: 'okx',
};
const snapshotViewer = { zoom: 1, fit: 1, naturalWidth: 1200, naturalHeight: 720, trigger: null };
const pushUi = { status: null, local: null, hash: null, checked: false, busy: false, error: '' };

class ApiError extends Error {
  constructor(message, status = 0, code = 'network', field = null) {
    super(message); this.name = 'ApiError'; this.status = status; this.code = code; this.field = field;
  }
}

function escapeHtml(value) {
  return String(value ?? '').replace(/[&<>"']/g, (char) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#039;' }[char]));
}

function normalizeSearch(value) {
  return String(value || '').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '');
}

function signed(value, formatter = nf2) {
  if (!Number.isFinite(Number(value))) return '—';
  return `${Number(value) > 0 ? '+' : ''}${formatter.format(Number(value))}`;
}

function fmtPrice(value) {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) return '—';
  const n = Number(value);
  const decimals = Math.abs(n) >= 1000 ? 2 : Math.abs(n) >= 1 ? 4 : 6;
  return new Intl.NumberFormat('es-ES', { minimumFractionDigits: 2, maximumFractionDigits: decimals }).format(n);
}

function fmtQty(value) {
  if (!Number.isFinite(Number(value))) return '—';
  return new Intl.NumberFormat('es-ES', { minimumFractionDigits: 0, maximumFractionDigits: 6 }).format(Number(value));
}

function fmtUsdt(value) { return nf2.format(Number(value) || 0); }

function riskPolicySummary(risk = {}, kind = 'ficticios') {
  const maxLosses = Number(risk.max_losing_trades_per_day ?? 5), losing = Number(risk.losing_trades_today || 0);
  const capital = Number(risk.capital_reference || 0), limitPct = Number(risk.daily_loss_limit_pct ?? 5);
  const money = (value) => nfRisk.format(Number(value) || 0);
  if (!(capital > 0)) return `Hoy (${APP_TZ_LABEL}): ${losing}/${maxLosses} operaciones perdedoras · capital de referencia pendiente de conexión · tope diario ${nf2.format(limitPct)} % del capital.`;
  const flags = `${risk.loss_limit_reached ? ' · LÍMITE DE PÉRDIDA ALCANZADO' : ''}${risk.losing_trades_limit_reached ? ' · MÁXIMO DE OPERACIONES PERDEDORAS ALCANZADO' : ''}`;
  return `Hoy (${APP_TZ_LABEL}): ${losing}/${maxLosses} operaciones perdedoras · pérdida diaria estimada ${money(risk.loss_used)} USDT ${kind} (${nf2.format(Number(risk.loss_pct_used || 0))} % del capital de referencia ${money(capital)} USDT) · tope ${nf2.format(limitPct)} % = ${money(risk.daily_loss_limit_usdt)} USDT · restante ${money(risk.remaining_loss_budget)} USDT${flags}.`;
}

function fmtTime(value) {
  if (value === null || value === undefined || value === '') return '—';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '—';
  return new Intl.DateTimeFormat('es-VE', { timeZone: APP_TIMEZONE, timeZoneName: 'shortOffset', day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23' }).format(date);
}

function setTone(element, value) {
  element.classList.remove('pos', 'neg', 'neutral');
  element.classList.add(value > 0 ? 'pos' : value < 0 ? 'neg' : 'neutral');
}

function toast(message, type = 'info') {
  const iconMap = { success: '✓', error: '!', warning: '△', info: 'i' };
  const node = document.createElement('div');
  node.className = `toast ${type}`;
  const icon = document.createElement('span'); icon.className = 'toast-symbol'; icon.textContent = iconMap[type] || 'i'; icon.setAttribute('aria-hidden', 'true');
  const text = document.createElement('span'); text.textContent = message;
  node.append(icon, text);
  $('toasts').appendChild(node);
  window.setTimeout(() => node.remove(), type === 'error' ? 6500 : 4300);
  $('sr-status').textContent = message;
}

function setBackendWarning(unavailable) {
  $('connection-warning').hidden = !unavailable;
}

async function api(path, options = {}) {
  const method = options.method || 'GET';
  const headers = { Accept: 'application/json' };
  if (options.body !== undefined) headers['Content-Type'] = 'application/json';
  if (method !== 'GET' && state.csrf) headers['X-CSRF-Token'] = state.csrf;
  let response;
  try {
    response = await fetch(path, {
      method, headers, credentials: 'same-origin', cache: 'no-store',
      body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
    });
  } catch (_) {
    setBackendWarning(true);
    throw new ApiError('No se puede conectar con el backend local. Comprueba que DesDiBot siga iniciado.', 0);
  }
  let data = {};
  const raw = await response.text();
  if (raw) { try { data = JSON.parse(raw); } catch (_) { data = {}; } }
  const errorCode = (data.error && data.error.code) || (data.detail && data.detail.code);
  if (response.status === 401 && errorCode === 'unauthorized' && !path.startsWith('/api/auth/')) {
    state.csrf = null;
    closeLive();
    closeAccessDialog(true);
    if (window.DesDiChart && typeof window.DesDiChart.pause === 'function') window.DesDiChart.pause();
    // Varias consultas pueden vencer a la vez. Solo la primera muestra el acceso;
    // las respuestas tardías no deben borrar lo que el usuario ya está escribiendo.
    if (!state.authReady) showAuth(false, 'Tu sesión expiró. Vuelve a iniciar sesión.');
    throw new ApiError('Sesión expirada.', 401, 'unauthorized');
  }
  if (response.status === 403 && errorCode === 'password_change_required' && !path.startsWith('/api/auth/')) {
    // Defensa adicional: el backend bloquea el resto de rutas mientras la
    // contraseña siga siendo temporal. La interfaz solo permite cambiarla.
    if (state.csrf) openAccessDialog({ forced: true });
    throw new ApiError((data.detail && data.detail.message) || 'Debes cambiar tu contraseña temporal.', 403, errorCode);
  }
  if (!response.ok) {
    let detail = data.error || data.detail;
    if (Array.isArray(detail)) detail = detail[0] || {};
    if (typeof detail === 'string') detail = { message: detail };
    throw new ApiError((detail && detail.message) || `Error ${response.status}`, response.status, (detail && detail.code) || 'error', (detail && detail.field) || null);
  }
  setBackendWarning(false);
  return data;
}

/* ---------------------------------------------------------------- acceso */
function showAuth(setup, message = '') {
  const alreadyAsking = state.authReady && !$('auth-screen').hidden;
  closeLive();
  if (window.DesDiChart && typeof window.DesDiChart.pause === 'function') window.DesDiChart.pause();
  $('app-shell').hidden = true;
  $('auth-screen').hidden = false;
  $('auth-card').hidden = false;
  state.authMode = setup ? 'setup' : 'login';
  $('auth-eyebrow').textContent = setup ? 'PRIMER ACCESO · ADMINISTRADOR' : 'ACCESO LOCAL';
  $('auth-title').textContent = setup ? 'Crea la cuenta administradora' : 'Hola de nuevo';
  $('auth-copy').textContent = setup
    ? 'Esta cuenta administrará el acceso y podrá crear las demás. Tu contraseña se guarda cifrada con scrypt y nunca se envía a la interfaz ni a un exchange.'
    : 'Entra con tu usuario y contraseña. Cada cuenta tiene su propio espacio aislado: configuración, operaciones y credenciales no se comparten.';
  $('confirm-wrap').hidden = !setup;
  $('auth-confirmation').required = setup;
  $('auth-password').autocomplete = setup ? 'new-password' : 'current-password';
  $('auth-username').autocomplete = 'username';
  $('auth-username').placeholder = setup ? 'Elige un nombre de usuario' : 'Tu nombre de usuario';
  if (!alreadyAsking) {
    resetSecretFields(['auth-password', 'auth-confirmation']);
    let remembered = '';
    try { remembered = localStorage.getItem('desdibot_last_user') || ''; } catch (_) { /* almacenamiento no disponible */ }
    $('auth-username').value = setup ? 'admin' : remembered;
  }
  $('auth-submit-label').textContent = setup ? 'Crear administrador y entrar' : 'Entrar al panel';
  $('auth-hint').textContent = setup
    ? 'Usuario de 3 a 32 caracteres (letras, números, punto, guion o guion bajo). Contraseña de al menos 8, con letras y números.'
    : 'Tu contraseña nunca se guarda en el navegador. Si no la recuerdas, un administrador puede restablecerla.';
  $('auth-error').hidden = !message;
  $('auth-error').textContent = message;
  $('auth-submit').disabled = false;
  state.authReady = true;
  window.setTimeout(() => {
    if (!message && !alreadyAsking) {
      const hasUser = !!$('auth-username').value;
      $(hasUser ? 'auth-password' : 'auth-username').focus();
    }
  }, 40);
}

async function submitAuth(event) {
  event.preventDefault();
  const setup = state.authMode === 'setup';
  const username = $('auth-username').value.trim().toLowerCase();
  const password = $('auth-password').value.trim();
  const confirmation = $('auth-confirmation').value.trim();
  $('auth-error').hidden = true;
  if (!username) {
    $('auth-error').textContent = 'Escribe tu nombre de usuario.'; $('auth-error').hidden = false; $('auth-username').focus(); return;
  }
  if (setup && !USERNAME_RE.test(username)) {
    $('auth-error').textContent = 'El usuario debe tener entre 3 y 32 caracteres: letras minúsculas, números, punto, guion o guion bajo; empieza y termina con letra o número.';
    $('auth-error').hidden = false; $('auth-username').focus(); return;
  }
  if (setup && password !== confirmation) {
    $('auth-error').textContent = 'Las contraseñas no coinciden.'; $('auth-error').hidden = false; return;
  }
  $('auth-submit').disabled = true;
  $('auth-submit-label').textContent = setup ? 'Creando acceso…' : 'Comprobando…';
  try {
    const data = await api(setup ? '/api/auth/setup' : '/api/auth/login', {
      method: 'POST', body: setup ? { username, password, confirmation } : { username, password },
    });
    state.csrf = data.csrf_token;
    try { localStorage.setItem('desdibot_last_user', data.username); } catch (_) { /* almacenamiento no disponible */ }
    resetSecretFields(['auth-password', 'auth-confirmation']);
    // Recargar garantiza que ningún dato del usuario anterior quede en memoria,
    // en el gráfico ni en el DOM (incluido el cambio obligatorio de contraseña).
    window.location.reload();
  } catch (error) {
    $('auth-error').textContent = error.message;
    $('auth-error').hidden = false;
    $('auth-submit').disabled = false;
    $('auth-submit-label').textContent = setup ? 'Crear administrador y entrar' : 'Entrar al panel';
  }
}

async function enterApp() {
  const [meta, data, status] = await Promise.all([api('/api/meta'), api('/api/state'), api('/api/auth/status')]);
  state.authReady = false;
  setSessionUser(status);
  state.meta = meta; state.schema = meta.schema; state.defaults = clone(meta.schema.defaults);
  state.fieldSpecs = new Map();
  $('auth-screen').hidden = true; $('app-shell').hidden = false;
  renderSessionUser();
  renderParamGroups();
  state.savedConfig = clone(data.config.config); state.draft = clone(data.config.config);
  state.savedVersion = data.config.version;
  $('sidebar-version').textContent = `${meta.app.name} · v${meta.app.version}`;
  applyState(data);
  renderParamValues();
  refreshDraftUI();
  const requested = (location.hash || '').replace('#', '');
  setView(['dashboard', 'config', 'activity', 'backtest', 'okx', 'testnet'].includes(requested) ? requested : 'dashboard', false);
  if (window.DesDiChart && typeof window.DesDiChart.setUser === 'function') window.DesDiChart.setUser(state.user.username);
  if (window.DesDiChart) window.DesDiChart.init();
  loadRealAccount();
  loadOkxRealAccount();
  loadTestnetStatus();
  loadOkxStatus();
  loadOkxLiveStatus();
  loadBinanceLiveStatus();
  loadProviders();
  refreshPushStatus();
  startLive();
  state.testnetTimer = window.setInterval(() => { if (state.schema && !document.hidden) { loadTestnetStatus(); loadOkxStatus(); if (state.view === 'okx' || (state.okxLive && (state.okxLive.enabled || state.okxLive.position))) loadOkxLiveStatus(); if ((state.view === 'testnet' && state.binanceVenue === 'real') || (state.binanceLive && (state.binanceLive.enabled || state.binanceLive.connected))) loadBinanceLiveStatus(); } }, 3000);
}

async function logout() {
  await detachPushFromServer();
  closeAccessDialog(true);
  try { await api('/api/auth/logout', { method: 'POST' }); } catch (_) { /* la sesión local pudo expirar */ }
  try { sessionStorage.setItem('desdibot_flash', 'Sesión cerrada en este dispositivo.'); } catch (_) { /* almacenamiento no disponible */ }
  // La recarga limpia por completo datos, gráfico y DOM antes de otro inicio.
  window.location.reload();
}

/* ---------------------------------------------------------------- SSE/poll */
function startLive() {
  closeLive();
  try {
    const source = new EventSource('/api/stream', { withCredentials: true });
    state.sse = source;
    source.addEventListener('state', (event) => {
      try { applyState(JSON.parse(event.data)); } catch (error) { console.error('Estado SSE inválido', error); }
    });
    source.onopen = () => setBackendWarning(false);
    source.onerror = () => { if (state.current) setBackendWarning(true); };
  } catch (_) { /* polling queda como respaldo */ }
  state.pollTimer = window.setInterval(pollState, 5000);
}

function closeLive() {
  if (state.sse) { try { state.sse.close(); } catch (_) { /* nada */ } state.sse = null; }
  if (state.pollTimer) { window.clearInterval(state.pollTimer); state.pollTimer = null; }
  if (state.testnetTimer) { window.clearInterval(state.testnetTimer); state.testnetTimer = null; }
}

async function pollState() {
  if (!state.schema || document.hidden) return;
  try { applyState(await api('/api/state')); } catch (_) { /* api ya marca el aviso */ }
}

/* ---------------------------------------------------------------- estado */
function changedKeys() {
  if (!state.schema || !state.draft || !state.savedConfig) return [];
  const keys = [];
  for (const group of state.schema.groups) for (const spec of group.fields) {
    if (state.draft[spec.name] !== state.savedConfig[spec.name]) keys.push(spec.name);
  }
  return keys;
}

function applyState(data) {
  state.current = data;
  if (state.schema) {
    const dirtyBefore = changedKeys().length > 0;
    state.savedConfig = clone(data.config.config);
    state.savedVersion = data.config.version;
    if (!dirtyBefore && !state.saveBusy) {
      state.draft = clone(state.savedConfig);
      renderParamValues();
    }
    refreshDraftUI();
  }
  renderChrome(data);
  // El dashboard paper clásico fue retirado de la interfaz en v0.14.5.
  // Su motor y rutas siguen en el backend por compatibilidad; applyState ya
  // no actualiza ese DOM antiguo en cada SSE.
  renderConfigMeta(data);
  if (state.view === 'activity') scheduleActivityReload();
  syncBacktestApplyState();
}

function renderChrome(data) {
  const title = VIEW_TITLES[state.view] || VIEW_TITLES.dashboard;
  $('page-eyebrow').textContent = title[0]; $('page-title').textContent = title[1];
  const market = data.market;
  const live = !!market.connected;
  const label = live ? 'Datos en vivo' : market.connecting ? 'Conectando…' : 'Sin conexión';
  $('feed-label').textContent = label; $('sidebar-feed-label').textContent = live ? 'Mercado público activo' : market.connecting ? 'Conectando mercado…' : 'Mercado público sin conexión'; $('sidebar-feed-copy').textContent = live ? 'Solo precios · no opera' : market.connecting ? 'Estableciendo conexión pública…' : 'Solo precios · sin conexión';
  for (const id of ['feed-chip']) {
    const chip = $(id); chip.classList.toggle('offline', !live && !market.connecting); chip.classList.toggle('connecting', !live && !!market.connecting);
    const dot = chip.querySelector('.pulse-dot'); dot.classList.toggle('warn', !live && !!market.connecting); dot.classList.toggle('off', !live && !market.connecting);
  }
  const sideDot = $('sidebar-feed-dot'); sideDot.classList.toggle('warn', !live && !!market.connecting); sideDot.classList.toggle('off', !live && !market.connecting);
  $('top-symbol').textContent = market.symbol; $('top-price').textContent = fmtPrice(market.price);
  if (!(state.okx && (state.okx.enabled || state.okx.position)) && !(state.okxLive && (state.okxLive.enabled || state.okxLive.position)) && !(state.testnet && state.testnet.enabled && state.provider === 'binance')) { $('sidebar-mode-label').textContent = 'MULTICUENTA'; }
  renderOverview();
}

function renderLogs(logs, container) {
  if (!logs.length) { container.innerHTML = '<p class="log-empty">Todavía no hay eventos registrados.</p>'; return; }
  const icons = { 'trade.open': '↗', 'trade.close': '✓', 'control.start': '▶', 'control.stop': '■', 'control.close_all': '■', 'config.updated': '⚙', 'market.connected': '↗', 'market.error': '!', 'auth.setup': '◇', 'auth.login': '◇', 'account.reset': '↺', 'app.started': '●' };
  container.innerHTML = logs.map((entry) => {
    const level = ['success', 'warning', 'error', 'info'].includes(entry.level) ? entry.level : 'info';
    return `<div class="log-item ${level}"><span class="log-dot" aria-hidden="true">${icons[entry.event] || (level === 'error' ? '!' : '·')}</span><div class="log-copy"><p>${escapeHtml(entry.message)}</p><time datetime="${escapeHtml(new Date(entry.ts).toISOString())}">${fmtTime(entry.ts)}</time></div></div>`;
  }).join('');
}

/* ---------------------------------------------------------------- parámetros */
const GROUP_META = {
  'Mercado y temporalidad': ['01', 'Qué se negocia y qué velas se evalúan.'],
  'Estructura': ['02', 'Pivotes y Order Blocks de la temporalidad superior.'],
  'Order Blocks e ineficiencias': ['03', 'Requisitos para validar un OB.'],
  'Zona y sesiones': ['04', 'Premium, descuento, OTE y horarios.'],
  'Sesgo y confirmación': ['05', 'Cuándo un toque se convierte en señal.'],
  'Objetivo y protección': ['06', 'Stop, take profit, break-even y duración.'],
  'Riesgo y ejecución': ['07', 'Tamaño, apalancamiento máximo y costes paper.'],
};

function renderParamGroups() {
  const host = $('params-groups'); host.replaceChildren(); state.fieldSpecs = new Map();
  state.schema.groups.forEach((group) => {
    const meta = GROUP_META[group.name] || ['·', 'Parámetros del motor.'];
  const details = document.createElement('details'); details.className = 'param-group'; details.dataset.group = group.name; details.open = false;
    const summary = document.createElement('summary');
    const left = document.createElement('div'); left.className = 'param-group-title';
    const icon = document.createElement('span'); icon.className = 'param-group-icon'; icon.textContent = meta[0];
    const text = document.createElement('div'); const h = document.createElement('h3'); h.textContent = group.name; const sub = document.createElement('span'); sub.textContent = meta[1];
    text.append(h, sub); left.append(icon, text);
    const chevron = document.createElement('span'); chevron.className = 'param-group-chevron'; chevron.textContent = '⌄'; chevron.setAttribute('aria-hidden', 'true');
    summary.append(left, chevron); details.appendChild(summary);
    const body = document.createElement('div'); body.className = 'param-body';
    for (const spec of group.fields) {
      const field = document.createElement('div'); field.className = `param-field${spec.type === 'bool' ? ' toggle-field' : ''}`; field.dataset.field = spec.name;
      const inputId = `param-${spec.name}`;
      let input;
      if (spec.type === 'bool') {
        const copy = document.createElement('div'); copy.className = 'toggle-copy';
        const label = document.createElement('label'); label.htmlFor = inputId; label.textContent = spec.label;
        const key = document.createElement('span'); key.className = 'param-key'; key.textContent = spec.name;
        const help = document.createElement('p'); help.className = 'param-help'; help.textContent = spec.help || '';
        copy.append(label, key, help);
        const sw = document.createElement('label'); sw.className = 'switch';
        input = document.createElement('input'); input.type = 'checkbox'; input.id = inputId; input.setAttribute('role', 'switch');
        const track = document.createElement('span'); track.className = 'switch-track';
        sw.append(input, track); field.append(copy, sw);
      } else {
        const labelRow = document.createElement('div'); labelRow.className = 'param-label';
        const label = document.createElement('label'); label.htmlFor = inputId; label.textContent = spec.label;
        if (spec.reset_required) { const flag = document.createElement('span'); flag.className = 'param-reset-flag'; flag.textContent = 'Se define al reiniciar'; label.appendChild(flag); }
        const key = document.createElement('span'); key.className = 'param-key'; key.textContent = spec.name; labelRow.append(label, key);
        if (spec.type === 'select') {
          input = document.createElement('select'); input.className = 'param-control'; input.id = inputId;
          for (const option of spec.options || []) { const opt = document.createElement('option'); opt.value = option.value; opt.textContent = option.label; input.appendChild(opt); }
        } else {
          input = document.createElement('input'); input.className = 'param-control'; input.id = inputId;
          if (spec.type === 'int' || spec.type === 'float') {
            input.type = 'number'; input.inputMode = spec.type === 'int' ? 'numeric' : 'decimal'; input.step = String(spec.step ?? (spec.type === 'int' ? 1 : 0.01));
            if (spec.min !== undefined) input.min = String(spec.min); if (spec.max !== undefined) input.max = String(spec.max);
          } else { input.type = 'text'; input.inputMode = 'numeric'; input.maxLength = 9; input.placeholder = 'HHMM-HHMM'; input.spellcheck = false; }
        }
        const help = document.createElement('p'); help.className = 'param-help'; help.textContent = spec.help || '';
        field.append(labelRow, input, help);
        input.addEventListener(spec.type === 'select' ? 'change' : 'input', () => onFieldInput(spec));
      }
      if (spec.type === 'bool') input.addEventListener('change', () => onFieldInput(spec));
      input.autocomplete = 'off';
      field.dataset.specType = spec.type;
      body.appendChild(field); state.fieldSpecs.set(spec.name, { spec, field, input });
      details.appendChild(body);
    }
    host.appendChild(details);
  });
  const empty = document.createElement('p'); empty.className = 'empty-search'; empty.id = 'params-empty-search'; empty.textContent = 'No hay parámetros que coincidan con esa búsqueda.'; empty.hidden = true; host.appendChild(empty);
}

function onFieldInput(spec) {
  const record = state.fieldSpecs.get(spec.name); const input = record.input;
  let value;
  if (spec.type === 'bool') value = input.checked;
  else if (spec.type === 'int' || spec.type === 'float') value = input.value.trim() === '' ? '' : Number(input.value);
  else value = spec.type === 'session' ? input.value.trim().toUpperCase() : input.value;
  state.draft[spec.name] = value; record.field.classList.remove('invalid');
  refreshDraftUI();
}

function renderParamValues() {
  if (!state.schema || !state.draft) return;
  const locked = new Set((state.current && state.current.config.locked_fields) || []);
  for (const [name, record] of state.fieldSpecs) {
    const { spec, input } = record; const value = state.draft[name];
    if (spec.type === 'bool') input.checked = !!value; else input.value = value === null || value === undefined ? '' : String(value);
    const isLocked = Boolean(spec.reset_required || locked.has(name) || state.saveBusy);
    input.disabled = isLocked;
    record.field.classList.remove('invalid');
    if (locked.has(name)) input.title = 'Detén el bot y cierra la posición para cambiar este parámetro.';
    else if (spec.reset_required) input.title = 'Se cambia únicamente desde «Reiniciar cuenta paper».';
    else input.removeAttribute('title');
  }
}

function refreshDraftUI() {
  if (!state.schema || !state.draft || !state.savedConfig) return;
  const keys = changedKeys(); const count = keys.length;
  for (const [name, { field }] of state.fieldSpecs) field.classList.toggle('dirty', keys.includes(name));
  $('nav-unsaved').hidden = count === 0;
  const title = $('changed-title'), copy = $('changed-copy'), list = $('changed-list');
  if (count === 0) {
    title.textContent = 'Sin cambios pendientes'; copy.textContent = 'Ajusta los valores que quieras. Aún no se ha guardado nada nuevo.';
  } else {
    title.textContent = count === 1 ? '1 cambio por guardar' : `${count} cambios por guardar`;
    copy.textContent = state.current && state.current.position ? 'Se guardarán para la próxima operación. La posición abierta conserva su versión original.' : 'Se validarán en el backend y se aplicarán a la próxima señal que abra una operación.';
  }
  list.replaceChildren();
  for (const name of keys) { const chip = document.createElement('span'); chip.className = 'changed-chip'; chip.textContent = state.fieldSpecs.get(name)?.spec.label || name; list.appendChild(chip); }
  const save = $('btn-save-config');
  save.disabled = count === 0 || state.saveBusy;
  $('save-label').textContent = state.saveBusy ? 'Validando y guardando…' : count ? `Guardar cambios (${count})` : 'Guardar cambios';
  $('btn-discard-config').disabled = count === 0 || state.saveBusy;
  $('btn-defaults-config').disabled = state.saveBusy;
}

function renderConfigMeta(data) {
  $('params-version').textContent = `v${data.config.version}`;
  $('params-pending-banner').hidden = !data.config.pending_for_next_trade;
  if (state.fieldSpecs.size) renderParamValues();
}

function filterParams() {
  const query = normalizeSearch($('params-search').value); let matches = 0;
  for (const details of document.querySelectorAll('.param-group')) {
    let groupMatches = 0;
    for (const field of details.querySelectorAll('.param-field')) {
      const spec = state.fieldSpecs.get(field.dataset.field)?.spec;
      const haystack = normalizeSearch(`${spec?.label || ''} ${spec?.name || ''} ${spec?.help || ''}`);
      const show = !query || haystack.includes(query); field.classList.toggle('search-hidden', !show);
      if (show) { groupMatches += 1; matches += 1; }
    }
    details.classList.toggle('all-hidden', groupMatches === 0); if (query && groupMatches > 0) details.open = true;
  }
  $('params-empty-search').hidden = matches > 0;
  $('params-search-count').textContent = query ? `${matches} ${matches === 1 ? 'parámetro' : 'parámetros'}` : '';
}

function markInvalid(name, message) {
  const record = state.fieldSpecs.get(name); if (!record) return;
  record.field.classList.add('invalid'); record.input.setAttribute('aria-invalid', 'true'); record.input.focus();
  const details = record.field.closest('details'); if (details) details.open = true;
  record.field.scrollIntoView({ block: 'center', behavior: 'smooth' });
  toast(message, 'error');
}

function validateDraftForSave(keys) {
  for (const name of keys) {
    const spec = state.fieldSpecs.get(name).spec; const value = state.draft[name];
    if (spec.type === 'int' || spec.type === 'float') {
      if (value === '' || !Number.isFinite(value)) { markInvalid(name, `«${spec.label}» debe ser un número.`); return false; }
      if (spec.min !== undefined && value < spec.min || spec.max !== undefined && value > spec.max) { markInvalid(name, `«${spec.label}» debe estar entre ${spec.min} y ${spec.max}.`); return false; }
      if (spec.type === 'int' && !Number.isInteger(value)) { markInvalid(name, `«${spec.label}» debe ser entero.`); return false; }
    }
    if (spec.type === 'session' && !/^([01]\d|2[0-3])[0-5]\d-([01]\d|2[0-3])[0-5]\d$/.test(value)) { markInvalid(name, 'Usa el formato HHMM-HHMM, por ejemplo 0200-0500.'); return false; }
  }
  return true;
}

async function saveConfig() {
  if (state.saveBusy) return;
  const keys = changedKeys(); if (!keys.length) return;
  for (const { field, input } of state.fieldSpecs.values()) { field.classList.remove('invalid'); input.removeAttribute('aria-invalid'); }
  if (!validateDraftForSave(keys)) return;
  const changes = {}; for (const key of keys) changes[key] = state.draft[key];
  state.saveBusy = true; refreshDraftUI(); renderParamValues();
  try {
    const response = await api('/api/config', { method: 'PATCH', body: { changes } });
    state.savedConfig = clone(response.config); state.draft = clone(response.config); state.savedVersion = response.version;
    state.saveBusy = false; renderParamValues(); refreshDraftUI();
    toast(`Configuración v${response.version} guardada.`, 'success');
    if (response.pending_for_next_trade) toast('Hay una posición abierta: los cambios rigen desde la próxima operación.', 'info');
    applyState(await api('/api/state'));
    syncBacktestApplyState();
  } catch (error) {
    state.saveBusy = false; renderParamValues(); refreshDraftUI();
    if (error.field) markInvalid(error.field, error.message); else toast(error.message, 'error');
  }
}

function discardChanges() { state.draft = clone(state.savedConfig); renderParamValues(); refreshDraftUI(); toast('Cambios descartados.', 'info'); }

function loadBaseline() {
  const locked = new Set(state.current?.config.locked_fields || []);
  const resetOnly = new Set([...state.fieldSpecs.values()].filter(({ spec }) => spec.reset_required).map(({ spec }) => spec.name));
  for (const [name, record] of state.fieldSpecs) {
    if (locked.has(name) || resetOnly.has(name)) continue;
    state.draft[name] = clone(state.defaults[name]);
  }
  renderParamValues(); refreshDraftUI();
  toast(changedKeys().length ? 'Valores baseline cargados en el formulario. Revisa y guarda.' : 'Ya estabas usando los valores baseline.', 'info');
}

/* ---------------------------------------------------------------- confirmaciones */
function askConfirm({ title, message, confirmLabel = 'Confirmar', eyebrow = 'CONFIRMAR ACCIÓN' }) {
  const dialog = $('confirm-dialog'); if (dialog.open) dialog.close();
  $('confirm-eyebrow').textContent = eyebrow; $('confirm-title').textContent = title; $('confirm-message').textContent = message; $('confirm-ok').textContent = confirmLabel;
  return new Promise((resolve) => {
    state.confirmResolver = resolve; dialog.showModal();
    $('confirm-ok').focus();
  });
}

function settleConfirm(confirmed) {
  const dialog = $('confirm-dialog'); const resolver = state.confirmResolver; state.confirmResolver = null;
  if (dialog.open) dialog.close(); if (resolver) resolver(confirmed ? { confirmed: true } : null);
}

/* ------------------------------------------------ visor de capturas de OKX */
function snapshotAttrs(title, subtitle, alt = '', eyebrow = 'CAPTURA DE ENTRADA') {
  return `data-snapshot-title="${escapeHtml(title)}" data-snapshot-subtitle="${escapeHtml(subtitle)}" data-snapshot-alt="${escapeHtml(alt || title)}" data-snapshot-eyebrow="${escapeHtml(eyebrow)}"`;
}
function tradeCaptureLinks(t, venue, live = false) {
  const links = [];
  if (t.review_url) links.push(`<a class="okx-snapshot-open okx-review-open" href="${escapeHtml(t.review_url)}" ${snapshotAttrs(`Revisión al cierre · ${venue}`, `${t.side_label} · ${t.symbol} · ${fmtTime(t.entry_ts)}`, 'Revisión gráfica posterior al cierre de la operación', live ? 'CAPTURA POSTERIOR AL CIERRE REAL' : 'CAPTURA POSTERIOR AL CIERRE')}>Revisión al cierre</a>`);
  if (t.snapshot_url) links.push(`<a class="okx-snapshot-open okx-entry-open" href="${escapeHtml(t.snapshot_url)}" ${snapshotAttrs(`Captura de entrada · ${venue}`, `${t.side_label} · ${t.symbol} · ${fmtTime(t.entry_ts)}`, 'Captura inmutable del momento de la entrada', live ? 'CAPTURA DE ENTRADA REAL · OPERACIÓN CERRADA' : 'CAPTURA DE ENTRADA · OPERACIÓN CERRADA')}>Entrada</a>`);
  return links.length ? `<div class="trade-captures">${links.join('')}</div>` : '—';
}
function snapshotFit() {
  const viewport = $('snapshot-viewport'); if (!viewport) return 1;
  const w = Math.max(100, viewport.clientWidth - 20), h = Math.max(100, viewport.clientHeight - 20);
  return Math.max(0.05, Math.min(w / snapshotViewer.naturalWidth, h / snapshotViewer.naturalHeight));
}
function syncSnapshotControls() {
  const zoom = snapshotViewer.zoom;
  $('snapshot-zoom-label').textContent = `${Math.round(zoom * 100)}%`;
  $('snapshot-zoom-out').disabled = zoom <= 1.001;
  $('snapshot-zoom-in').disabled = zoom >= 3.999;
}
function setSnapshotZoom(value, anchor = null) {
  const dialog = $('snapshot-dialog'), viewport = $('snapshot-viewport'), img = $('snapshot-full');
  if (!dialog.open) return;
  const next = Math.min(4, Math.max(1, Math.round(value * 100) / 100));
  snapshotViewer.fit = snapshotFit();
  const ax = anchor && Number.isFinite(anchor.x) ? anchor.x : viewport.clientWidth / 2;
  const ay = anchor && Number.isFinite(anchor.y) ? anchor.y : viewport.clientHeight / 2;
  const oldW = img.getBoundingClientRect().width || 1, oldH = img.getBoundingClientRect().height || 1;
  const rx = (viewport.scrollLeft + ax) / oldW, ry = (viewport.scrollTop + ay) / oldH;
  snapshotViewer.zoom = next;
  img.style.width = `${Math.max(1, Math.round(snapshotViewer.naturalWidth * snapshotViewer.fit * next))}px`;
  img.style.height = 'auto';
  syncSnapshotControls();
  window.requestAnimationFrame(() => {
    const newW = img.getBoundingClientRect().width || oldW, newH = img.getBoundingClientRect().height || oldH;
    let left = rx * newW - ax, top = ry * newH - ay;
    if (Math.abs(next - 1) < 0.001) { left = Math.max(0, (viewport.scrollWidth - viewport.clientWidth) / 2); top = Math.max(0, (viewport.scrollHeight - viewport.clientHeight) / 2); }
    viewport.scrollLeft = Math.max(0, left); viewport.scrollTop = Math.max(0, top);
  });
}
function resetSnapshotView(defaultZoom = 1) {
  snapshotViewer.naturalWidth = $('snapshot-full').naturalWidth || 1200;
  snapshotViewer.naturalHeight = $('snapshot-full').naturalHeight || 720;
  snapshotViewer.zoom = 1; snapshotViewer.fit = snapshotFit();
  setSnapshotZoom(defaultZoom);
}
function openSnapshotDialog(url, { title = 'Captura de la operación', subtitle = 'Niveles ejecutados y contexto de mercado', alt = '', eyebrow = 'CAPTURA DE ENTRADA', trigger = null, review = false } = {}) {
  const dialog = $('snapshot-dialog'), img = $('snapshot-full');
  snapshotViewer.trigger = trigger || (document.activeElement instanceof HTMLElement ? document.activeElement : null);
  snapshotViewer.url = url;
  snapshotViewer.review = review;
  $('snapshot-eyebrow').textContent = eyebrow; $('snapshot-title').textContent = title; $('snapshot-subtitle').textContent = subtitle;
  img.alt = alt || title; img.style.width = ''; img.style.height = '';
  img.onload = () => {
    snapshotViewer.naturalWidth = img.naturalWidth || 1200; snapshotViewer.naturalHeight = img.naturalHeight || 720;
    snapshotViewer.zoom = 1; snapshotViewer.fit = snapshotFit();
    // La captura de entrada puede acercarse para leer niveles. La revisión al cierre se
    // abre ajustada para mostrar de una vez todo el recorrido, desde la entrada hasta la salida.
    resetSnapshotView(window.innerWidth <= 700 && snapshotViewer.naturalWidth > snapshotViewer.naturalHeight && !snapshotViewer.review ? 1.75 : 1);
  };
  if (!dialog.open) { dialog.showModal(); document.documentElement.classList.add('snapshot-open'); }
  img.src = url;
  $('snapshot-close').focus({ preventScroll: true });
}
function closeSnapshotDialog() { const dialog = $('snapshot-dialog'); if (dialog && dialog.open) dialog.close(); }
function bindSnapshotViewer() {
  const dialog = $('snapshot-dialog'), viewport = $('snapshot-viewport');
  $('snapshot-close').addEventListener('click', closeSnapshotDialog);
  dialog.addEventListener('click', (event) => { if (event.target === dialog) closeSnapshotDialog(); });
  dialog.addEventListener('close', () => {
    document.documentElement.classList.remove('snapshot-open');
    const trigger = snapshotViewer.trigger, href = snapshotViewer.url; snapshotViewer.trigger = null; snapshotViewer.url = null;
    // El sondeo de OKX puede reconstruir las filas mientras el visor está abierto. Si el
    // enlace original fue reemplazado, se busca el nuevo enlace equivalente de la captura.
    const focusTarget = trigger && document.contains(trigger) ? trigger : [...document.querySelectorAll('.okx-snapshot-open')].find((link) => link.getAttribute('href') === href);
    // Diferir el foco evita que la restauración nativa del <dialog> lo devuelva al fondo.
    if (focusTarget) window.setTimeout(() => focusTarget.focus({ preventScroll: true }), 60);
  });
  $('snapshot-zoom-out').addEventListener('click', () => setSnapshotZoom(snapshotViewer.zoom - 0.25));
  $('snapshot-zoom-in').addEventListener('click', () => setSnapshotZoom(snapshotViewer.zoom + 0.25));
  $('snapshot-fit').addEventListener('click', () => setSnapshotZoom(1));
  viewport.addEventListener('dblclick', () => setSnapshotZoom(snapshotViewer.zoom > 1.1 ? 1 : 2));
  viewport.addEventListener('wheel', (event) => {
    if (!event.ctrlKey && !event.metaKey) return;
    event.preventDefault(); const rect = viewport.getBoundingClientRect();
    setSnapshotZoom(snapshotViewer.zoom + (event.deltaY < 0 ? 0.25 : -0.25), { x: event.clientX - rect.left, y: event.clientY - rect.top });
  }, { passive: false });
  dialog.addEventListener('keydown', (event) => {
    if (event.key === '+' || event.key === '=') { event.preventDefault(); setSnapshotZoom(snapshotViewer.zoom + 0.25); }
    else if (event.key === '-') { event.preventDefault(); setSnapshotZoom(snapshotViewer.zoom - 0.25); }
    else if (event.key === '0') { event.preventDefault(); setSnapshotZoom(1); }
  });
  window.addEventListener('resize', () => { if (dialog.open && snapshotViewer.naturalWidth) { snapshotViewer.fit = snapshotFit(); setSnapshotZoom(snapshotViewer.zoom); } });
  document.addEventListener('click', (event) => {
    if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    const link = event.target.closest('a[href]'); if (!link) return;
    const href = link.getAttribute('href') || '';
    if (!/^\/api\/okx(?:-live)?\/(?:snapshots|reviews)\/[A-Za-z0-9_.-]+$/.test(href)) return;
    event.preventDefault(); closePanelMenu();
    openSnapshotDialog(href, {
      title: link.dataset.snapshotTitle || 'Captura de la operación',
      subtitle: link.dataset.snapshotSubtitle || 'Niveles ejecutados y contexto de mercado',
      alt: link.dataset.snapshotAlt || link.querySelector('img')?.alt || '', eyebrow: link.dataset.snapshotEyebrow || 'CAPTURA DE ENTRADA', trigger: link, review: link.classList.contains('okx-review-open'),
    });
  });
}

/* ---------------------------------------------------------------- actividad */
let activityTimer = null, activityLoading = false;
function scheduleActivityReload() {
  if (activityTimer) return;
  activityTimer = window.setTimeout(() => { activityTimer = null; loadActivity(); }, 1800);
}

async function loadActivity() {
  if (state.view !== 'activity' || activityLoading || !state.schema) return;
  activityLoading = true; const seq = ++state.activitySeq;
  $('btn-refresh-activity').disabled = true;
  try {
    const logsData = await api('/api/logs?limit=200');
    if (seq !== state.activitySeq || state.view !== 'activity') return;
    renderLogs(logsData.logs || [], $('all-logs'));
  } catch (error) { if (error.status !== 401) toast(error.message, 'error'); }
  finally { activityLoading = false; $('btn-refresh-activity').disabled = false; }
}

const TOP_MENU_SECTIONS = { dashboard: 'Resumen', config: 'Parámetros', activity: 'Actividad', backtest: 'Backtest', okx: 'OKX', testnet: 'Binance' };

function syncTopMenuLabel() {
  const label = $('top-mode-label'), button = $('btn-mode-top');
  if (!label || !button) return;
  const section = TOP_MENU_SECTIONS[state.view] || 'Resumen';
  const sectionLabel = window.DesDiI18n ? window.DesDiI18n.translate(section) : section;
  const description = `Estás en ${sectionLabel}. Abrir menú de panel y cuentas`;
  label.textContent = sectionLabel.toUpperCase();
  button.title = description;
  button.setAttribute('aria-label', description);
  syncPanelMenuSelection();
}

function syncPanelMenuSelection() {
  const menu = $('panel-menu'); if (!menu) return;
  const activeVenue = state.view === 'okx' ? `okx-${state.okxVenue === 'real' ? 'real' : 'demo'}`
    : state.view === 'testnet' ? `binance-${state.binanceVenue === 'real' ? 'real' : 'bt'}` : '';
  for (const item of menu.querySelectorAll('.pm-item[role="menuitem"]')) {
    const active = (item.dataset.goto === 'dashboard' && state.view === 'dashboard') || (!!activeVenue && item.dataset.venue === activeVenue);
    item.classList.toggle('active', active);
    if (active) item.setAttribute('aria-current', 'true'); else item.removeAttribute('aria-current');
    const arrow = item.querySelector('.pm-arrow'); if (arrow) arrow.textContent = active ? '✓' : '→';
  }
}

function setView(view, updateHash = true) {
  if (view === 'okx-live') view = 'okx';
  if (!['dashboard', 'config', 'activity', 'backtest', 'okx', 'testnet'].includes(view)) view = 'dashboard';
  state.view = view;
  syncTopMenuLabel();
  for (const name of ['dashboard', 'config', 'activity', 'backtest', 'okx', 'testnet']) $('view-' + name).hidden = name !== view;
  for (const button of document.querySelectorAll('.nav-item')) {
    const active = button.dataset.view === view; button.classList.toggle('active', active);
    if (active) button.setAttribute('aria-current', 'page'); else button.removeAttribute('aria-current');
  }
  if (state.current) {
    const title = VIEW_TITLES[view] || VIEW_TITLES.dashboard;
    $('page-eyebrow').textContent = title[0]; $('page-title').textContent = title[1];
  }
  if (updateHash) history.replaceState(null, '', '#' + view);
  if (view === 'activity') loadActivity();
  if (view === 'config') { loadRealAccount(); loadOkxRealAccount(); }
  if (view === 'backtest') loadBacktestOptions();
  if (view === 'testnet') loadTestnetStatus(true);
  if (view === 'okx') { loadOkxStatus(true); loadOkxLiveStatus(true); switchOkxVenue(localStorage.getItem('desdibot_okx_venue') || state.okxVenue || 'demo'); }
  if (view === 'testnet') { loadTestnetStatus(true); switchBinanceVenue(localStorage.getItem('desdibot_binance_venue') || state.binanceVenue || 'bt'); }
  if (view === 'dashboard' && window.DesDiChart) window.DesDiChart.refresh();
  window.scrollTo({ top: 0, behavior: 'auto' });
}

/* ---------------------------------------------------------------- ojos para contraseñas */
function bindPasswordEyes() {
  for (const button of document.querySelectorAll('.password-eye')) {
    const baseLabel = button.dataset.passwordLabel || button.getAttribute('aria-label') || 'Mostrar contraseña';
    button.dataset.passwordLabel = baseLabel;
    button.addEventListener('click', () => {
      const input = $(button.dataset.passwordTarget);
      if (!input) return;
      const show = input.type === 'password';
      input.type = show ? 'text' : 'password';
      button.setAttribute('aria-pressed', String(show));
      const label = show ? baseLabel.replace(/^Mostrar/, 'Ocultar') : baseLabel;
      button.title = label; button.setAttribute('aria-label', label);
      input.focus();
    });
  }
}

/* ---------------------------------------------------------------- cuenta real: solo lectura */
function renderRealAccount() {
  const data = state.realAccount; if (!data) return;
  const connected = !!data.connected;
  const pill = $('real-status-pill'); pill.className = `real-status-pill ${connected ? 'connected' : 'disconnected'}`;
  $('real-status-text').textContent = connected ? 'Conectada · solo lectura' : 'Sin conectar';
  $('real-disconnected').hidden = connected; $('real-connected').hidden = !connected;
  if (!connected) return;
  const acct = data.account || {}, s = acct.summary || {}, positions = acct.positions || [];
  $('real-wallet').textContent = fmtUsdt(s.wallet_balance); $('real-margin').textContent = fmtUsdt(s.margin_balance);
  $('real-available').textContent = fmtUsdt(s.available_balance); $('real-unrealized').textContent = signed(s.unrealized_pnl);
  setTone($('real-unrealized'), s.unrealized_pnl);
  $('real-maintenance').textContent = `${fmtUsdt(s.maintenance_margin)} USDT`;
  $('real-key-hint').textContent = data.api_key_hint || '—'; $('real-verified-at').textContent = fmtTime(data.verified_at); $('real-fetched-at').textContent = fmtTime(acct.fetched_at);
  $('real-positions-count').textContent = String(positions.length);
  const host = $('real-positions');
  if (!positions.length) {
    host.innerHTML = '<div class="real-positions-empty">Sin posiciones abiertas en la cuenta real. DesDiBot solo consulta; no tocó ninguna posición.</div>';
  } else {
    host.innerHTML = positions.map((p) => `<div class="real-position-row"><span class="trade-side ${p.side === 'LONG' ? 'long' : 'short'}">${escapeHtml(p.side)}</span><div><small>Par</small>${escapeHtml(p.symbol)}</div><div><small>Cantidad</small>${fmtQty(p.amount)}</div><div><small>Entrada</small>${fmtPrice(p.entry_price)}</div><div><small>Mark · Liq.</small>${fmtPrice(p.mark_price)} · ${fmtPrice(p.liquidation_price)}</div><div><small>PnL no realizado</small><span class="${p.unrealized_pnl > 0 ? 'pos' : p.unrealized_pnl < 0 ? 'neg' : ''}">${signed(p.unrealized_pnl)} USDT</span></div></div>`).join('');
  }
  if (acct.open_orders_count > 0) host.innerHTML += `<div class="real-positions-empty">Binance informa ${acct.open_orders_count} orden(es) abierta(s) en la cuenta. DesDiBot no las modificó.</div>`;
}

async function loadRealAccount(showError = false) {
  if (!state.schema || !state.current) return;
  try { state.realAccount = await api('/api/real-account'); renderRealAccount(); }
  catch (error) { if (showError || error.status !== 401) toast(error.message, 'error'); }
}

function setRealBusy(busy, label = '') {
  state.realBusy = busy;
  for (const id of ['real-api-key', 'real-api-secret', 'real-consent', 'real-connect-submit', 'btn-real-refresh', 'btn-real-disconnect']) { const el = $(id); if (el) el.disabled = busy; }
  $('real-connect-label').textContent = busy ? 'Consultando Binance…' : (label || 'Validar y conectar · solo lectura');
}

function realFormError(message = '') {
  const el = $('real-connect-error'); el.hidden = !message; el.textContent = message;
}

async function submitRealConnection(event) {
  event.preventDefault(); if (state.realBusy) return;
  realFormError('');
  const key = $('real-api-key').value.trim(), secret = $('real-api-secret').value.trim();
  if (key.length < 16 || secret.length < 16) { realFormError('Revisa la API Key y el API Secret: parecen incompletos. Deben ser los valores completos, sin espacios.'); return; }
  if (!$('real-consent').checked) { realFormError('Marca la confirmación de que entiendes que esta conexión es de solo lectura.'); return; }
  setRealBusy(true);
  try {
    state.realAccount = await api('/api/real-account/connect', { method: 'POST', body: { api_key: key, api_secret: secret } });
    $('real-api-key').value = ''; $('real-api-secret').value = ''; $('real-consent').checked = false;
    for (const button of document.querySelectorAll('.password-eye')) {
      if (button.dataset.passwordTarget !== 'real-api-key' && button.dataset.passwordTarget !== 'real-api-secret') continue;
      $(button.dataset.passwordTarget).type = 'password'; button.setAttribute('aria-pressed', 'false'); button.title = 'Mostrar contraseña';
    }
    renderRealAccount(); toast('Cuenta real conectada en modo SOLO LECTURA. DesDiBot no puede colocar órdenes con esta conexión.', 'success');
  } catch (error) { realFormError(error.message); toast(error.message, 'error'); }
  finally { setRealBusy(false); }
}

async function refreshRealAccount() {
  if (state.realBusy) return;
  setRealBusy(true);
  try { state.realAccount = await api('/api/real-account/refresh', { method: 'POST' }); renderRealAccount(); toast('Saldo y posiciones reales actualizados. No se envió ninguna orden.', 'success'); }
  catch (error) { toast(error.message, 'error'); }
  finally { setRealBusy(false); }
}

async function disconnectRealAccount() {
  if (state.realBusy) return;
  const answer = await askConfirm({
    eyebrow: 'CUENTA REAL · SOLO LECTURA', title: '¿Desconectar la cuenta real?', confirmLabel: 'Desconectar y borrar',
    message: 'Se eliminarán las credenciales cifradas de este equipo y dejarás de ver el saldo real en DesDiBot. No se cerrarán posiciones reales ni se enviará ninguna orden a Binance.',
  });
  if (!answer) return;
  setRealBusy(true);
  try { state.realAccount = await api('/api/real-account', { method: 'DELETE' }); renderRealAccount(); toast('Credenciales locales eliminadas. DesDiBot no modificó tu cuenta de Binance.', 'success'); }
  catch (error) { toast(error.message, 'error'); }
  finally { setRealBusy(false); }
}

/* ---------------------------------------------------------------- Cuenta real OKX: SOLO LECTURA */
function okxRealFormError(message = '') { const el = $('okx-real-connect-error'); el.hidden = !message; el.textContent = message; }
function renderOkxReal() {
  const data = state.okxReal; if (!data) return; const connected = !!data.connected;
  $('okx-real-status-pill').className = `real-status-pill ${connected ? 'connected' : 'disconnected'}`;
  $('okx-real-status-text').textContent = connected ? 'Conectada · solo lectura' : 'Sin conectar';
  $('okx-real-disconnected').hidden = connected; $('okx-real-connected').hidden = !connected; if (!connected) return;
  const acct = data.account || {}, s = acct.summary || {}, positions = acct.positions || [];
  $('okx-real-wallet').textContent = fmtUsdt(s.margin_balance); $('okx-real-margin').textContent = fmtUsdt(s.margin_balance); $('okx-real-available').textContent = fmtUsdt(s.available_balance); $('okx-real-unrealized').textContent = signed(s.unrealized_pnl); setTone($('okx-real-unrealized'), s.unrealized_pnl);
  $('okx-real-key-hint').textContent = data.api_key_hint || '—'; $('okx-real-verified-at').textContent = fmtTime(data.verified_at); $('okx-real-fetched-at').textContent = fmtTime(acct.fetched_at);
  $('okx-real-pos-mode').textContent = acct.position_mode === 'net_mode' ? 'neto' : acct.position_mode === 'long_short_mode' ? 'largo/corto' : '—'; $('okx-real-open-orders').textContent = String(acct.open_orders_count || 0); $('okx-real-positions-count').textContent = String(positions.length);
  const host = $('okx-real-positions');
  host.innerHTML = positions.length ? positions.map((p) => `<div class="real-position-row"><span class="trade-side ${p.side === 'LONG' ? 'long' : 'short'}">${escapeHtml(p.side)}</span><div><small>Instrumento</small>${escapeHtml(p.symbol)}</div><div><small>Cantidad</small>${fmtQty(p.amount)} ${escapeHtml(p.amount_unit || '')}</div><div><small>Entrada</small>${fmtPrice(p.entry_price)}</div><div><small>Mark · Liq.</small>${fmtPrice(p.mark_price)} · ${fmtPrice(p.liquidation_price)}</div><div><small>PnL no realizado</small><span class="${p.unrealized_pnl > 0 ? 'pos' : p.unrealized_pnl < 0 ? 'neg' : ''}">${signed(p.unrealized_pnl)} USDT</span></div></div>`).join('') : '<div class="real-positions-empty">Sin posiciones abiertas en tu cuenta real OKX. DesDiBot solo consulta; no tocó ninguna posición.</div>';
  if (acct.open_orders_count > 0) host.innerHTML += `<div class="real-positions-empty">OKX informa ${acct.open_orders_count} orden(es) abierta(s) en la cuenta real. DesDiBot no las modificó.</div>`;
}
async function loadOkxRealAccount(showError = false) {
  if (!state.schema || !state.current) return;
  try { state.okxReal = await api('/api/okx-real-account'); renderOkxReal(); } catch (error) { if (showError || error.status !== 401) toast(error.message, 'error'); }
}
function setOkxRealBusy(busy) { state.okxRealBusy = busy; for (const id of ['okx-real-api-key', 'okx-real-api-secret', 'okx-real-passphrase', 'okx-real-consent', 'okx-real-connect-submit', 'btn-okx-real-refresh', 'btn-okx-real-disconnect']) { const el = $(id); if (el) el.disabled = busy; } $('okx-real-connect-label').textContent = busy ? 'Consultando OKX real…' : 'Validar y conectar · solo lectura'; }
async function submitOkxRealConnection(event) {
  event.preventDefault(); if (state.okxRealBusy) return; okxRealFormError(''); const key = $('okx-real-api-key').value.trim(), secret = $('okx-real-api-secret').value.trim(), phrase = $('okx-real-passphrase').value.trim();
  if (key.length < 8 || secret.length < 8 || phrase.length < 4) { okxRealFormError('Revisa API Key, Secret y Passphrase reales de OKX: parecen incompletos.'); return; }
  if (!$('okx-real-consent').checked) { okxRealFormError('Marca la confirmación de que esta es tu cuenta real OKX en modo solo lectura.'); return; }
  setOkxRealBusy(true);
  try { state.okxReal = await api('/api/okx-real-account/connect', { method: 'POST', body: { api_key: key, api_secret: secret, passphrase: phrase } }); $('okx-real-api-key').value = ''; $('okx-real-api-secret').value = ''; $('okx-real-passphrase').value = ''; $('okx-real-consent').checked = false; for (const button of document.querySelectorAll('.password-eye')) { if (!['okx-real-api-key', 'okx-real-api-secret', 'okx-real-passphrase'].includes(button.dataset.passwordTarget)) continue; $(button.dataset.passwordTarget).type = 'password'; button.setAttribute('aria-pressed', 'false'); } renderOkxReal(); toast('Cuenta real OKX conectada en modo SOLO LECTURA. DesDiBot no puede colocar órdenes reales con esta conexión.', 'success'); }
  catch (error) { okxRealFormError(error.message); toast(error.message, 'error'); } finally { setOkxRealBusy(false); }
}
async function refreshOkxRealAccount() { if (state.okxRealBusy) return; setOkxRealBusy(true); try { state.okxReal = await api('/api/okx-real-account/refresh', { method: 'POST' }); renderOkxReal(); toast('Saldo y posiciones reales de OKX actualizados. No se envió ninguna orden.', 'success'); } catch (error) { toast(error.message, 'error'); } finally { setOkxRealBusy(false); } }
async function disconnectOkxRealAccount() {
  if (state.okxRealBusy) return; const answer = await askConfirm({ eyebrow: 'CUENTA REAL OKX · SOLO LECTURA', title: '¿Desconectar la cuenta real OKX?', confirmLabel: 'Desconectar y borrar', message: 'Se eliminarán las credenciales cifradas de tu cuenta real OKX en este equipo. No se cerrarán posiciones ni se enviará ninguna orden. OKX BT y Binance no se modifican.' }); if (!answer) return; setOkxRealBusy(true);
  try { state.okxReal = await api('/api/okx-real-account', { method: 'DELETE' }); renderOkxReal(); toast('Credenciales locales de cuenta real OKX eliminadas. No se modificó tu cuenta.', 'success'); } catch (error) { toast(error.message, 'error'); } finally { setOkxRealBusy(false); }
}
/* ---------------------------------------------------------------- Testnet (dinero ficticio) */
const TESTNET_BLOCK_TEXT = {
  protection_lost: 'Se perdió una protección de la posición Testnet; se intentó cerrar de emergencia.',
  emergency_unconfirmed: 'El cierre de emergencia no pudo confirmarse. Revisa Binance - Testnet ahora mismo.',
  emergency_close_failed: 'No se pudo cerrar de emergencia la posición Testnet.',
  external_activity: 'Testnet tiene posiciones u órdenes que DesDiBot no registró como propias.',
  external_close_unknown: 'La posición desapareció sin una orden SL/TP local identificable.',
  protection_failed: 'Falló la colocación de protecciones; se activó el cierre de emergencia.',
  entry_uncertain: 'No se confirmó si Testnet aceptó la entrada. No se reenvió.',
  close_uncertain: 'No se confirmó el cierre enviado a Testnet.',
  position_mismatch: 'La posición del exchange no coincide con la registrada.',
  reconcile_error: 'No se pudo reconciliar la posición con Testnet.',
  time_close_uncertain: 'No se confirmó el cierre por tiempo máximo.',
  startup_reconcile_failed: 'No se pudo verificar la cuenta Testnet al iniciar DesDiBot.',
  hedge_mode: 'La cuenta Testnet está en modo Hedge; cámbiala a unilateral en Binance - Testnet.',
  not_flat: 'Testnet tiene una posición abierta ajena a este armado.',
  open_orders_present: 'Testnet tiene órdenes abiertas; cancélalas antes de armar el bot.',
  preflight_failed: 'No se pudo preparar apalancamiento o margen cruzado en Testnet.',
  entry_not_filled: 'La entrada no dejó una posición visible en Testnet.',
};

function tnFormError(message = '') { const el = $('tn-connect-error'); el.hidden = !message; el.textContent = message; }

function renderTestnet() {
  const d = state.testnet; if (!d) return;
  $('tn-loading').hidden = true;
  const connected = !!d.connected;
  const active = !!(d.enabled || d.position);
  $('tn-disconnected').hidden = connected; $('tn-dashboard').hidden = !connected;
  $('testnet-nav-dot').hidden = !active;
  const pill = $('tn-phase-pill'); pill.className = `testnet-phase ${d.blocked_reason ? 'pill-blocked' : connected ? 'pill-connected' : 'pill-disconnected'}`;
  $('tn-phase-label').textContent = d.phase_label || (connected ? 'Conectado' : 'Sin conectar');
  const okxActive = !!(state.okx && (state.okx.enabled || state.okx.position));
  const binPaused = state.provider !== 'binance';
  $('binance-paused-note').hidden = !binPaused;
  if (binPaused) { $('btn-tn-start').disabled = true; $('btn-tn-stop').disabled = true; }
  if (!okxActive) { $('btn-mode-top').classList.toggle('testnet-active', active && !binPaused); $('sidebar-mode-label').textContent = active && !binPaused ? 'BINANCE · BT' : 'MULTICUENTA'; }
  if (!connected) return;
  const acct = d.account || {}, s = acct.summary || {}, exch = acct.positions || [], p = d.position, risk = d.risk || {};
  $('tn-key-hint').textContent = d.api_key_hint || '—'; $('tn-verified-at').textContent = fmtTime(d.verified_at);
  $('tn-wallet').textContent = fmtUsdt(s.wallet_balance); $('tn-available').textContent = fmtUsdt(s.available_balance);
  $('tn-unrealized').textContent = signed(s.unrealized_pnl); setTone($('tn-unrealized'), s.unrealized_pnl);
  $('tn-margin').textContent = fmtUsdt(s.margin_balance); $('tn-fetched-at').textContent = acct.fetched_at ? `Leído ${fmtTime(acct.fetched_at)}` : 'Sin lectura';
  $('tn-open-orders').textContent = String(acct.open_orders_count || 0);
  $('tn-feed-state').textContent = d.market?.connected ? `${d.market.symbol} · ${d.market.chart_tf}` : (d.enabled ? 'Conectando al armar…' : 'Pendiente de armar');
  $('tn-market-price').textContent = d.market?.price != null ? `${fmtPrice(d.market.price)} USDT` : '—';
  $('tn-exchange-positions').innerHTML = exch.length
    ? exch.map((x) => `<div>${escapeHtml(x.symbol)} · ${x.amount > 0 ? 'LARGO' : 'CORTO'} · cant. ${fmtQty(Math.abs(x.amount))} · entrada ${fmtPrice(x.entry_price)} · mark ${fmtPrice(x.mark_price)} · PnL ${signed(x.unrealized_pnl)} USDT · ${x.leverage}x ${escapeHtml(x.margin_mode)}</div>`).join('')
    : '<div class="tn-exchange-empty">Sin posiciones en Binance - Testnet.</div>';
  const blocked = d.blocked_reason;
  $('tn-blocked').hidden = !blocked;
  if (blocked) $('tn-blocked-text').textContent = `${TESTNET_BLOCK_TEXT[blocked] || 'La ejecución Testnet quedó bloqueada por seguridad.'} (${blocked})`;
  const tag = $('tn-bot-state');
  if (blocked) { tag.textContent = 'BLOQUEADO'; tag.className = 'tn-mode-tag blocked'; }
  else if (p) { tag.textContent = 'EN POSICIÓN'; tag.className = 'tn-mode-tag position'; }
  else if (d.enabled) { tag.textContent = 'ARMADO'; tag.className = 'tn-mode-tag armed'; }
  else { tag.textContent = 'DETENIDO'; tag.className = 'tn-mode-tag'; }
  $('tn-control-copy').textContent = blocked
    ? 'Las entradas están desarmadas. Sigue gestionando una posición existente si la hay. Revisa Binance - Testnet y usa Reconciliar antes de volver a armar.'
    : d.enabled
      ? (p ? 'Armado con una posición Testnet abierta. No abrirá otra; seguirá su SL/TP y el tiempo máximo.' : 'Armado: busca señales únicamente en velas cerradas de Testnet. Las próximas entradas enviarán órdenes reales al exchange de pruebas.')
      : (p ? 'Entradas detenidas. La posición Testnet abierta sigue gestionándose con sus protecciones; puedes rearmar para buscar oportunidades tras cerrarla.' : 'Bot Testnet detenido. Conectado y listo para armar cuando lo decidas.');
  const busy = state.testnetBusy;
  $('btn-tn-start').disabled = busy || d.enabled || !!blocked || binPaused; $('btn-tn-stop').disabled = busy || !d.enabled || binPaused;
  $('btn-tn-close').disabled = busy || !p; $('btn-tn-refresh').disabled = busy; $('btn-tn-reconcile').disabled = busy; $('btn-tn-disconnect').disabled = busy || active;
  if (document.activeElement !== $('tn-daily-loss')) $('tn-daily-loss').value = String(risk.daily_loss_limit ?? 5);
  if (document.activeElement !== $('tn-max-trades')) $('tn-max-trades').value = String(risk.max_trades_per_day ?? 3);
  const used = Number(risk.realized_pnl_today || 0);
  $('tn-risk-summary').textContent = `Hoy (${APP_TZ_LABEL}): ${risk.trades_today || 0} de ${risk.max_trades_per_day} operaciones · resultado local estimado ${signed(used)} USDT · límite de pérdida ${risk.daily_loss_limit} USDT ficticios${risk.loss_limit_reached ? ' · LÍMITE ALCANZADO' : risk.trade_limit_reached ? ' · MÁXIMO DE OPERACIONES ALCANZADO' : ''}.`;
  $('tn-position-empty').hidden = !!p; $('tn-position-detail').hidden = !p;
  $('tn-pos-status').textContent = p ? 'POSICIÓN ABIERTA' : 'SIN POSICIÓN';
  if (p) {
    const sideEl = $('tn-pos-side'); sideEl.textContent = p.side_label; sideEl.className = `trade-side ${p.side > 0 ? 'long' : 'short'}`;
    $('tn-pos-symbol').textContent = p.symbol; $('tn-pos-qty').textContent = `${fmtQty(p.quantity)} ${p.symbol.replace('USDT', '')}`; $('tn-pos-lev').textContent = `${p.leverage}x · ${p.margin_mode === 'cross' ? 'CRUZADO' : p.margin_mode}`;
    $('tn-pos-entry').textContent = fmtPrice(p.entry_price); $('tn-pos-stop').textContent = fmtPrice(p.stop_price); $('tn-pos-take').textContent = fmtPrice(p.take_price); $('tn-pos-notional').textContent = fmtUsdt(p.notional);
    $('tn-pos-opened').textContent = fmtTime(p.opened_at); $('tn-pos-config').textContent = `v${p.config_version}`;
  }
  const trades = d.trades || [];
  $('tn-trades-count').textContent = String(trades.length);
  $('tn-trades-empty').hidden = trades.length > 0; $('tn-trades-body').innerHTML = trades.map((t) => `<tr><td><strong>${escapeHtml(t.symbol)}</strong></td><td><span class="trade-side ${t.side > 0 ? 'long' : 'short'}">${escapeHtml(t.side_label)}</span></td><td>${fmtQty(t.qty)}</td><td>${fmtPrice(t.entry_price)}</td><td>${fmtPrice(t.exit_price)}</td><td>${escapeHtml(t.reason)}</td><td class="${t.pnl > 0 ? 'pos' : t.pnl < 0 ? 'neg' : ''}">${signed(t.pnl)} USDT</td><td>${signed(t.r_multiple)}</td><td>${t.snapshot_url ? `<a class="okx-snapshot-open" href="${escapeHtml(t.snapshot_url)}" target="_blank" rel="noopener">Ver captura ↗</a>` : '—'}</td></tr>`).join('');
  renderLogs(d.logs || [], $('tn-logs'));
}

async function loadTestnetStatus(showErrors = false) {
  if (!state.schema || state.testnetLoading) return;
  state.testnetLoading = true;
  try { state.testnet = await api('/api/testnet'); $('tn-loading').hidden = true; renderTestnet(); }
  catch (error) {
    if (showErrors) { $('tn-loading').hidden = false; $('tn-loading').textContent = `No se pudo leer el estado Testnet: ${error.message}`; }
    if (showErrors && error.status !== 401) toast(error.message, 'error');
  } finally { state.testnetLoading = false; }
}

async function tnAction(path, method = 'POST', body = undefined) {
  state.testnet = await api(path, { method, body }); renderTestnet(); return state.testnet;
}

async function submitTestnetConnection(event) {
  event.preventDefault(); if (state.testnetBusy) return;
  tnFormError(''); const key = $('tn-api-key').value.trim(), secret = $('tn-api-secret').value.trim();
  if (key.length < 16 || secret.length < 16) { tnFormError('Revisa la API Key y el API Secret de Testnet: parecen incompletos.'); return; }
  if (!$('tn-consent').checked) { tnFormError('Marca la confirmación de que usarás una cuenta Binance - Testnet con dinero ficticio.'); return; }
  state.testnetBusy = true; $('tn-connect-label').textContent = 'Consultando Binance - Testnet…'; $('tn-connect-submit').disabled = true;
  try {
    state.testnet = await api('/api/testnet/connect', { method: 'POST', body: { api_key: key, api_secret: secret } });
    $('tn-api-key').value = ''; $('tn-api-secret').value = ''; $('tn-consent').checked = false;
    for (const button of document.querySelectorAll('.password-eye')) {
      if (button.dataset.passwordTarget !== 'tn-api-key' && button.dataset.passwordTarget !== 'tn-api-secret') continue;
      $(button.dataset.passwordTarget).type = 'password'; button.setAttribute('aria-pressed', 'false');
    }
    state.testnetBusy = false; $('tn-connect-submit').disabled = false; $('tn-connect-label').textContent = 'Validar y conectar Testnet';
    renderTestnet(); toast('Cuenta Binance - Testnet conectada. Es dinero ficticio y está aislada de tu cuenta real.', 'success');
  } catch (error) { tnFormError(error.message); toast(error.message, 'error'); state.testnetBusy = false; $('tn-connect-submit').disabled = false; $('tn-connect-label').textContent = 'Validar y conectar Testnet'; }
}

async function testnetRefresh() {
  if (state.testnetBusy) return; state.testnetBusy = true; renderTestnet();
  try { await tnAction('/api/testnet/refresh'); toast('Saldo y posiciones de Testnet actualizados.', 'success'); }
  catch (error) { toast(error.message, 'error'); }
  finally { state.testnetBusy = false; renderTestnet(); }
}

async function testnetStart() {
  if (state.testnetBusy) return; state.testnetBusy = true; renderTestnet();
  try { const d = await tnAction('/api/testnet/start'); toast(d.enabled ? 'Bot TESTNET armado. Solo operará con dinero ficticio de Testnet.' : 'Testnet no se armó.', d.enabled ? 'success' : 'warning'); }
  catch (error) { toast(error.message, 'error'); }
  finally { state.testnetBusy = false; renderTestnet(); }
}

async function testnetStop() {
  if (state.testnetBusy) return; state.testnetBusy = true; renderTestnet();
  try { await tnAction('/api/testnet/stop'); toast('Entradas Testnet detenidas. Una posición abierta conserva su gestión.', 'success'); }
  catch (error) { toast(error.message, 'error'); }
  finally { state.testnetBusy = false; renderTestnet(); }
}

async function testnetReconcile() {
  if (state.testnetBusy) return; state.testnetBusy = true; renderTestnet();
  try { await tnAction('/api/testnet/reconcile'); toast('Reconciliación Testnet completada sin órdenes nuevas.', 'success'); }
  catch (error) { toast(error.message, 'error'); }
  finally { state.testnetBusy = false; renderTestnet(); }
}

async function testnetCloseAll() {
  if (state.testnetBusy || !state.testnet?.position) return;
  const p = state.testnet.position;
  const ok = await askConfirm({ eyebrow: 'TESTNET · DINERO FICTICIO', title: '¿Cerrar toda la posición Testnet?', message: `Se cancelarán las protecciones y se enviará un cierre reduceOnly a mercado en Binance - Testnet para ${p.symbol}. La operación quedará registrada. Tu cuenta real no será tocada.`, confirmLabel: 'Cerrar todo Testnet' });
  if (!ok) return;
  state.testnetBusy = true; renderTestnet();
  try { await tnAction('/api/testnet/close-all', 'POST', { confirm: true }); toast('Cierre Testnet solicitado y confirmado por el exchange.', 'success'); }
  catch (error) { toast(error.message, 'error'); }
  finally { state.testnetBusy = false; renderTestnet(); }
}

async function testnetDisconnect() {
  if (state.testnetBusy) return;
  const ok = await askConfirm({ eyebrow: 'TESTNET · CREDENCIALES SEPARADAS', title: '¿Desconectar Testnet?', message: 'Se borrarán las credenciales cifradas de Binance - Testnet y el historial local de esa cuenta de pruebas. Tu API real de solo lectura, tu cuenta real y la cuenta Demo no serán modificadas.', confirmLabel: 'Desconectar Testnet' });
  if (!ok) return;
  state.testnetBusy = true; renderTestnet();
  try { await tnAction('/api/testnet', 'DELETE'); toast('Credenciales Testnet eliminadas.', 'success'); }
  catch (error) { toast(error.message, 'error'); }
  finally { state.testnetBusy = false; renderTestnet(); }
}

async function saveTestnetRisk(event) {
  event.preventDefault(); if (state.testnetBusy) return;
  const daily = Number($('tn-daily-loss').value), maxTrades = Number($('tn-max-trades').value);
  if (!Number.isFinite(daily) || daily <= 0 || !Number.isInteger(maxTrades) || maxTrades < 1) { toast('Introduce límites positivos válidos.', 'warning'); return; }
  state.testnetBusy = true; renderTestnet();
  try { await tnAction('/api/testnet/settings', 'PATCH', { daily_loss_limit: daily, max_trades_per_day: maxTrades }); toast('Límites Testnet guardados.', 'success'); }
  catch (error) { toast(error.message, 'error'); }
  finally { state.testnetBusy = false; renderTestnet(); }
}

/* ---------------------------------------------------------------- OKX - Demo */
const OKX_BLOCK_TEXT = {
  protection_lost: 'Se perdió el OCO de OKX; se intentó cerrar de emergencia.',
  protection_failed: 'No se confirmó el OCO TP/SL; la posición se cerró de emergencia.',
  emergency_unconfirmed: 'No se confirmó el cierre de emergencia. Revisa OKX - Demo inmediatamente.',
  emergency_close_failed: 'No se pudo cerrar de emergencia la posición OKX.',
  open_orders_present: 'OKX - Demo tiene órdenes abiertas; cancélalas antes de armar.',
  not_flat: 'OKX - Demo tiene una posición ajena a este armado.',
  hedge_mode: 'Cambia OKX - Demo a modo neto (net mode).',
  long_short_mode: 'OKX - Demo está en modo largo/corto. Cambia la cuenta a modo neto (net mode) en OKX - Demo → Configuración → Modo de trading y pulsa Actualizar OKX.',
  external_activity: 'OKX - Demo tiene posiciones u órdenes no registradas por DesDiBot.',
  external_close_unknown: 'La posición OKX desapareció sin un OCO efectivo identificable.',
  entry_uncertain: 'No se confirmó la entrada en OKX. No se reenvió.',
  position_mismatch: 'La posición OKX no coincide con la registrada.',
  close_uncertain: 'No se confirmó el cierre enviado a OKX.',
  preflight_failed: 'No se pudo configurar el apalancamiento cruzado en OKX - Demo.',
  reconcile_error: 'No se pudo reconciliar la posición con OKX - Demo.',
  startup_reconcile_failed: 'No se pudo verificar OKX - Demo al iniciar DesDiBot.',
};
function okxFormError(message = '') { const el = $('okx-connect-error'); el.hidden = !message; el.textContent = message; }
function renderOkx() {
  const d = state.okx; if (!d) return;
  $('okx-loading').hidden = true; const connected = !!d.connected, active = !!(d.enabled || d.position);
  $('okx-disconnected').hidden = connected; $('okx-dashboard').hidden = !connected; $('okx-nav-dot').hidden = !active;
  $('okx-phase-pill').className = `testnet-phase ${d.blocked_reason ? 'pill-blocked' : connected ? 'pill-connected' : 'pill-disconnected'}`;
  $('okx-phase-label').textContent = d.phase_label || (connected ? 'OKX conectado' : 'Sin conectar');
  const binActive = !!(state.testnet && (state.testnet.enabled || state.testnet.position) && state.provider === 'binance');
  if (state.okxLive && (state.okxLive.enabled || state.okxLive.position)) { $('btn-mode-top').classList.add('testnet-active'); $('sidebar-mode-label').textContent = 'OKX · REAL'; } else if (active) { $('btn-mode-top').classList.add('testnet-active'); $('sidebar-mode-label').textContent = 'OKX · DEMO'; }
  else if (binActive) { $('btn-mode-top').classList.add('testnet-active'); $('sidebar-mode-label').textContent = 'TESTNET · PRUEBA'; }
  else { $('btn-mode-top').classList.remove('testnet-active'); $('sidebar-mode-label').textContent = 'MULTICUENTA'; }
  if (!connected) return;
  const acct = d.account || {}, s = acct.summary || {}, exch = acct.positions || [], p = d.position, risk = d.risk || {};
  $('okx-key-hint').textContent = d.api_key_hint || '—'; $('okx-verified-at').textContent = fmtTime(d.verified_at);
  $('okx-wallet').textContent = fmtUsdt(s.wallet_balance); $('okx-available').textContent = fmtUsdt(s.available_balance); $('okx-unrealized').textContent = signed(s.unrealized_pnl); setTone($('okx-unrealized'), s.unrealized_pnl); $('okx-margin').textContent = fmtUsdt(s.margin_balance);
  $('okx-fetched-at').textContent = acct.fetched_at ? `Leído ${fmtTime(acct.fetched_at)}` : 'Sin lectura'; $('okx-open-orders').textContent = String(acct.open_orders_count || 0);
  $('okx-feed-state').textContent = d.market?.connected ? `${d.market.symbol} · ${d.market.chart_tf}` : (d.enabled ? 'Conectando al armar…' : 'Pendiente de armar');
  $('okx-market-price').textContent = d.market?.price != null ? `${fmtPrice(d.market.price)} USDT` : '—';
  $('okx-exchange-positions').innerHTML = exch.length ? exch.map((x) => `<div>${escapeHtml(x.symbol)} · ${x.contracts > 0 ? 'LARGO' : 'CORTO'} · ${fmtQty(x.contracts)} contratos · ${x.leverage}x ${escapeHtml(x.margin_mode)} · cantidad base ${fmtQty(Math.abs(x.amount))} · entrada ${fmtPrice(x.entry_price)} · mark ${fmtPrice(x.mark_price)} · PnL ${signed(x.unrealized_pnl)} USDT</div>`).join('') : '<div class="tn-exchange-empty">Sin posiciones en OKX - Demo.</div>';
  const modeBlocked = connected && acct.position_mode && acct.position_mode !== 'NET';
  const blocked = d.blocked_reason || (modeBlocked ? 'long_short_mode' : '');
  $('okx-blocked').hidden = !blocked; if (blocked) $('okx-blocked-text').textContent = `${OKX_BLOCK_TEXT[blocked] || 'La ejecución OKX BT quedó bloqueada por seguridad.'} (${blocked})`;
  const tag = $('okx-bot-state');
  if (blocked) { tag.textContent = 'BLOQUEADO'; tag.className = 'tn-mode-tag blocked'; } else if (p) { tag.textContent = 'EN POSICIÓN'; tag.className = 'tn-mode-tag position'; } else if (d.enabled) { tag.textContent = 'ARMADO'; tag.className = 'tn-mode-tag armed'; } else { tag.textContent = 'DETENIDO'; tag.className = 'tn-mode-tag'; }
  $('okx-control-copy').textContent = state.provider !== 'okx' ? 'OKX - Demo está guardado pero pausado porque Binance es el proveedor activo. Cambia el proveedor para volver a usar OKX.' : blocked ? 'Las entradas están desarmadas. Revisa OKX - Demo y pulsa Reconciliar antes de volver a armar.' : d.enabled ? (p ? 'Armado con una posición OKX abierta. No abrirá otra; seguirá su OCO y el tiempo máximo.' : 'Armado: buscará señales en velas cerradas nuevas de OKX SWAP. Las próximas entradas enviarán órdenes de prueba.') : p ? 'Entradas detenidas. La posición OKX sigue gestionándose con su OCO protector.' : 'Bot OKX - Demo detenido. Conectado y listo para armar cuando lo decidas.';
  const busy = state.okxBusy;
  $('btn-okx-start').disabled = busy || d.enabled || !!blocked || state.provider !== 'okx'; $('btn-okx-stop').disabled = busy || !d.enabled; $('btn-okx-close').disabled = busy || !p || state.provider !== 'okx';
  $('btn-okx-refresh').disabled = busy; $('btn-okx-reconcile').disabled = busy || state.provider !== 'okx'; $('btn-okx-disconnect').disabled = busy || active; $('btn-okx-use-binance').disabled = busy || active;
  if (document.activeElement !== $('okx-loss-pct')) $('okx-loss-pct').value = String(risk.daily_loss_limit_pct ?? 5);
  if (document.activeElement !== $('okx-max-losses')) $('okx-max-losses').value = String(risk.max_losing_trades_per_day ?? 5);
  $('okx-risk-summary').textContent = riskPolicySummary(risk, 'ficticios');
  $('okx-position-empty').hidden = !!p; $('okx-position-detail').hidden = !p; $('okx-pos-status').textContent = p ? 'POSICIÓN ABIERTA' : 'SIN POSICIÓN';
  if (p) {
    const sideEl = $('okx-pos-side'); sideEl.textContent = p.side_label; sideEl.className = `trade-side ${Number(p.side) > 0 ? 'long' : 'short'}`;
    $('okx-pos-inst').textContent = p.inst_id || p.symbol; $('okx-pos-contracts').textContent = `${fmtQty(p.contracts)} contratos`; $('okx-pos-lev').textContent = `${p.leverage}x · ${p.margin_mode === 'cross' ? 'CRUZADO' : p.margin_mode}`;
    $('okx-pos-entry').textContent = fmtPrice(p.entry_price); $('okx-pos-stop').textContent = fmtPrice(p.stop_price); $('okx-pos-take').textContent = fmtPrice(p.take_price); $('okx-pos-notional').textContent = fmtUsdt(p.notional);
    $('okx-pos-qty').textContent = `${fmtQty(p.quantity)} ${(p.inst_id || '').split('-')[0]}`; $('okx-pos-opened').textContent = fmtTime(p.opened_at); $('okx-pos-config').textContent = `v${p.config_version}`; $('okx-pos-algo').textContent = p.algo_id || '—';
    const sw = $('okx-snapshot-wrap'), surl = p.snapshot_url || ''; sw.hidden = !surl;
    if (surl) {
      $('okx-snapshot-link').href = surl; $('okx-snapshot-open').href = surl;
      const shot = { title: 'Captura de entrada · OKX - Demo', subtitle: `${p.side_label} · ${p.inst_id} · entrada ${fmtPrice(p.entry_price)} USDT`, eyebrow: 'CAPTURA DE ENTRADA', alt: `Captura de entrada ${p.side_label} en ${p.inst_id}: velas, entrada, SL y TP` };
      for (const id of ['okx-snapshot-link', 'okx-snapshot-open']) Object.assign($(id).dataset, { snapshotTitle: shot.title, snapshotSubtitle: shot.subtitle, snapshotEyebrow: shot.eyebrow, snapshotAlt: shot.alt });
      const simg = $('okx-snapshot-img'); if (!simg.getAttribute('src') || simg.dataset.snapshot !== p.snapshot_id) { simg.src = surl; simg.dataset.snapshot = p.snapshot_id || ''; simg.alt = shot.alt; }
    }
  }
  const trades = d.trades || []; $('okx-trades-count').textContent = String(trades.length); $('okx-trades-empty').hidden = trades.length > 0;
  $('okx-trades-body').innerHTML = trades.map((t) => `<tr><td><strong>${escapeHtml(t.symbol)}</strong></td><td><span class="trade-side ${Number(t.side) > 0 ? 'long' : 'short'}">${escapeHtml(t.side_label)}</span></td><td>${fmtQty(t.qty)}</td><td>${fmtPrice(t.entry_price)}</td><td>${fmtPrice(t.exit_price)}</td><td>${escapeHtml(t.reason)}</td><td class="${t.pnl > 0 ? 'pos' : t.pnl < 0 ? 'neg' : ''}">${signed(t.pnl)} USDT</td><td>${signed(t.r_multiple)}</td><td>${tradeCaptureLinks(t, 'OKX - Demo')}</td></tr>`).join('');
  renderLogs(d.logs || [], $('okx-logs'));
}
async function loadOkxStatus(showErrors = false) {
  if (!state.schema || state.okxLoading) return; state.okxLoading = true;
  try { state.okx = await api('/api/okx'); $('okx-loading').hidden = true; renderOkx(); renderTestnet(); }
  catch (error) { if (showErrors) { $('okx-loading').hidden = false; $('okx-loading').textContent = `No se pudo leer OKX - Demo: ${error.message}`; if (error.status !== 401) toast(error.message, 'error'); } }
  finally { state.okxLoading = false; }
}
async function loadProviders() { try { const p = await api('/api/providers'); state.provider = p.active || 'okx'; renderOkx(); renderTestnet(); $('binance-paused-note').hidden = state.provider === 'binance'; } catch (_) { /* se reintenta con el sondeo */ } }
async function okxAction(path, method = 'POST', body = undefined) { state.okx = await api(path, { method, body }); renderOkx(); return state.okx; }
async function submitOkxConnection(event) {
  event.preventDefault(); if (state.okxBusy) return; okxFormError('');
  const key = $('okx-api-key').value.trim(), secret = $('okx-api-secret').value.trim(), phrase = $('okx-passphrase').value.trim();
  if (key.length < 8 || secret.length < 8 || phrase.length < 4) { okxFormError('Revisa API Key, Secret y Passphrase de OKX - Demo: parecen incompletos.'); return; }
  if (!$('okx-consent').checked) { okxFormError('Marca la confirmación de que usarás una API key de OKX - Demo con dinero ficticio.'); return; }
  state.okxBusy = true; $('okx-connect-label').textContent = 'Consultando OKX - Demo…'; $('okx-connect-submit').disabled = true;
  try {
    state.okx = await api('/api/okx/connect', { method: 'POST', body: { api_key: key, api_secret: secret, passphrase: phrase } });
    $('okx-api-key').value = ''; $('okx-api-secret').value = ''; $('okx-passphrase').value = ''; $('okx-consent').checked = false;
    for (const button of document.querySelectorAll('.password-eye')) { if (!['okx-api-key', 'okx-api-secret', 'okx-passphrase'].includes(button.dataset.passwordTarget)) continue; $(button.dataset.passwordTarget).type = 'password'; button.setAttribute('aria-pressed', 'false'); }
    state.okxBusy = false; $('okx-connect-submit').disabled = false; $('okx-connect-label').textContent = 'Validar y conectar OKX - Demo'; renderOkx(); renderTestnet(); toast('OKX - Demo conectada con dinero ficticio. Credenciales cifradas y separadas.', 'success');
  } catch (error) { okxFormError(error.message); toast(error.message, 'error'); state.okxBusy = false; $('okx-connect-submit').disabled = false; $('okx-connect-label').textContent = 'Validar y conectar OKX - Demo'; }
}
async function okxRun(fn, okMessage) { if (state.okxBusy) return; state.okxBusy = true; renderOkx(); try { await fn(); toast(okMessage, 'success'); } catch (error) { toast(error.message, 'error'); } finally { state.okxBusy = false; renderOkx(); } }
const okxRefresh = () => okxRun(() => okxAction('/api/okx/refresh'), 'Saldo y posiciones de OKX - Demo actualizados.');
const okxStart = () => okxRun(async () => { await okxAction('/api/okx/start'); state.testnet = await api('/api/testnet'); }, 'Bot OKX - Demo armado. Solo operará con dinero ficticio.');
const okxStop = () => okxRun(() => okxAction('/api/okx/stop'), 'Entradas OKX - Demo detenidas. La posición abierta conserva su OCO.');
const okxReconcile = () => okxRun(() => okxAction('/api/okx/reconcile'), 'Reconciliación OKX - Demo completada sin órdenes nuevas.');
async function okxCloseAll() {
  if (state.okxBusy || !state.okx?.position) return; const p = state.okx.position;
  const ok = await askConfirm({ eyebrow: 'OKX DEMO · DINERO FICTICIO', title: '¿Cerrar toda la posición OKX - Demo?', message: `Se cancelará el OCO y se enviará un cierre reduceOnly a mercado en OKX - Demo para ${p.inst_id}. Tu cuenta real no será tocada.`, confirmLabel: 'Cerrar todo OKX' }); if (!ok) return;
  await okxRun(() => okxAction('/api/okx/close-all', 'POST', { confirm: true }), 'Cierre OKX - Demo solicitado y confirmado por el exchange.');
}
async function okxDisconnect() {
  if (state.okxBusy) return; const ok = await askConfirm({ eyebrow: 'OKX DEMO · CREDENCIALES SEPARADAS', title: '¿Desconectar OKX - Demo?', message: 'Se borrarán las credenciales cifradas de OKX - Demo y su historial local. Binance, Demo y tu cuenta real no serán modificadas.', confirmLabel: 'Desconectar OKX - Demo' }); if (!ok) return;
  await okxRun(() => okxAction('/api/okx', 'DELETE'), 'Credenciales OKX - Demo eliminadas.');
}
async function saveOkxRisk(event) {
  event.preventDefault(); if (state.okxBusy) return; const pct = Number($('okx-loss-pct').value), maxLosses = Number($('okx-max-losses').value);
  if (!Number.isFinite(pct) || pct <= 0 || pct > 5 || !Number.isInteger(maxLosses) || maxLosses < 1 || maxLosses > 5) { toast('Máximo 5 operaciones perdedoras y pérdida diaria entre 0 y 5 % del capital.', 'warning'); return; }
  await okxRun(() => okxAction('/api/okx/settings', 'PATCH', { daily_loss_limit_pct: pct, max_losing_trades_per_day: maxLosses }), 'Límites OKX - Demo guardados.');
}
async function switchProvider(provider) {
  if (state.okxBusy || state.testnetBusy) return; const label = provider === 'okx' ? 'OKX - Demo' : 'Binance - Testnet';
  const ok = await askConfirm({ eyebrow: 'PROVEEDOR DE EJECUCIÓN', title: `¿Usar ${label}?`, message: 'Solo se cambia el exchange activo. Se conservan las credenciales y el historial separados de cada proveedor. Es necesario que ambos bots estén detenidos y sin posiciones.', confirmLabel: `Usar ${provider === 'okx' ? 'OKX - Demo' : 'Binance'}` }); if (!ok) return;
  try { const res = await api('/api/providers/switch', { method: 'POST', body: { provider } }); state.provider = res.active; await loadTestnetStatus(true); await loadOkxStatus(true); setView(provider === 'okx' ? 'okx' : 'testnet', true); toast(`Proveedor activo: ${label}.`, 'success'); } catch (error) { toast(error.message, 'error'); }
}

/* ---------------------------------------------------------------- Backtesting histórico */
function btNum(id) { return Number($(id).value); }
function btDatasetChanged() {
  if (!state.backtestDatasets) return; const d = state.backtestDatasets.find((x) => x.id === $('bt-dataset').value); if (!d) return;
  for (const id of ['bt-from', 'bt-to']) { $(id).min = d.start; $(id).max = d.end; }
  if (!$('bt-from').value || $('bt-from').value < d.start) $('bt-from').value = d.start;
  if (!$('bt-to').value || $('bt-to').value > d.end) $('bt-to').value = d.end;
  $('bt-dataset-info').textContent = `${d.label} · ${d.start} a ${d.end} · ${d.source}. La temporalidad de señal queda fijada por el dataset; la superior se elige arriba y debe ser mayor.`;
}
async function loadBacktestOptions() {
  if (state.backtestDatasets) { btDatasetChanged(); return; }
  try {
    const res = await api('/api/backtest/datasets'); state.backtestDatasets = res.datasets || [];
    const sel = $('bt-dataset'); sel.innerHTML = state.backtestDatasets.map((d) => `<option value="${escapeHtml(d.id)}">${escapeHtml(d.label)}</option>`).join('');
    const cfg = state.savedConfig || state.current?.config?.config || state.schema?.defaults || {};
    const preferred = `${cfg.symbol || 'BTCUSDT'}-${cfg.chartTf || '5m'}`; if (state.backtestDatasets.some((d) => d.id === preferred)) sel.value = preferred;
    btFillFromConfig(cfg); btDatasetChanged();
  } catch (error) { toast(error.message, 'error'); }
}
function btFillFromConfig(cfg) {
  const map = {'bt-htf-tf':'htfTf','bt-int-len':'intLen','bt-htf-len':'htfLen','bt-n-slots':'nSlots','bt-max-usos':'maxUsos','bt-max-espera':'maxEspera','bt-scan-max':'scanMax','bt-modo-zona':'modoZona','bt-toque':'toque','bt-dir':'dirOp','bt-modo-tp':'modoTP','bt-rr':'rr','bt-min-rr':'minRR','bt-sl-buf':'slBuf','bt-max-horas':'maxHoras','bt-apal':'apal','bt-riesgo':'riesgoPct','bt-capital':'capital','bt-comision':'comision','bt-slip':'slipTicks'};
  for (const [id, key] of Object.entries(map)) if (cfg[key] !== undefined) $(id).value = String(cfg[key]);
  for (const [id, key] of [['bt-req-sweep', 'reqSweep'], ['bt-req-fvg', 'reqFvg'], ['bt-solo-choch', 'soloChoch'], ['bt-usar-sesgo', 'usarSesgo']]) $(id).checked = !!cfg[key];
}
function btError(message = '') { const el = $('bt-error'); el.hidden = !message; el.textContent = message; }
function btConfigFromForm() {
  return {'htfTf': $('bt-htf-tf').value,'intLen': btNum('bt-int-len'),'htfLen': btNum('bt-htf-len'),'nSlots': btNum('bt-n-slots'),'maxUsos': btNum('bt-max-usos'),'maxEspera': btNum('bt-max-espera'),'scanMax': btNum('bt-scan-max'),'modoZona': $('bt-modo-zona').value,'toque': $('bt-toque').value,'dirOp': $('bt-dir').value,'modoTP': $('bt-modo-tp').value,'rr': btNum('bt-rr'),'minRR': btNum('bt-min-rr'),'slBuf': btNum('bt-sl-buf'),'maxHoras': btNum('bt-max-horas'),'apal': btNum('bt-apal'),'riesgoPct': btNum('bt-riesgo'),'capital': btNum('bt-capital'),'comision': btNum('bt-comision'),'slipTicks': btNum('bt-slip'),'reqSweep': $('bt-req-sweep').checked,'reqFvg': $('bt-req-fvg').checked,'soloChoch': $('bt-solo-choch').checked,'usarSesgo': $('bt-usar-sesgo').checked,'usarKZ': false,'usarBE': false};
}
function fmtNum(v, d = 2) { return v == null || !Number.isFinite(Number(v)) ? '—' : Number(v).toLocaleString('es-VE', {minimumFractionDigits: d, maximumFractionDigits: d}); }
function btOperationalChangedKeys(tested, saved) {
  if (!tested || !saved) return [];
  const names = state.schema?.groups?.flatMap((group) => group.fields.map((field) => field.name)) || Object.keys(tested);
  return names.filter((name) => name !== 'capital' && tested[name] !== saved[name]);
}
function syncBacktestApplyState() {
  const tested = state.lastBacktest?.params;
  const hint = $('bt-apply-hint'), button = $('bt-apply'), review = $('bt-go-config');
  if (!hint || !button || !review) return;
  if (!tested || !state.savedConfig) { button.disabled = true; review.hidden = true; return; }
  const changed = btOperationalChangedKeys(tested, state.savedConfig), matched = changed.length === 0;
  hint.textContent = matched
    ? 'Estos parámetros operativos ya coinciden con la configuración activa.'
    : 'Al guardar, estos parámetros reemplazarán los valores operativos actuales y quedarán disponibles para OKX y Binance, en Demo/Testnet o Cuenta Real. No se copia el capital inicial ni se arma ninguna cuenta.';
  button.disabled = matched || state.backtestBusy || state.backtestApplyBusy;
  button.textContent = matched
    ? (state.backtestAppliedVersion ? 'Parámetros aplicados' : 'Sin cambios pendientes')
    : (state.backtestApplyBusy ? 'Guardando parámetros…' : 'Aplicar a Parámetros');
  review.hidden = !(matched && state.backtestAppliedVersion);
}
async function applyBacktestConfig() {
  if (state.backtestApplyBusy || state.backtestBusy) return;
  const tested = state.lastBacktest?.params;
  if (!tested || !btOperationalChangedKeys(tested, state.savedConfig).length) return;
  const unsaved = changedKeys().length > 0;
  const message = unsaved
    ? 'Se guardará una nueva versión de Parámetros y se descartarán tus cambios sin guardar del formulario. No se copia el capital inicial. No se arma ningún bot ni se envían órdenes.'
    : 'Se guardará una nueva versión de Parámetros con los parámetros de este backtest. No se copia el capital inicial. No se arma ningún bot ni se envían órdenes.';
  const ok = await askConfirm({ eyebrow: 'BACKTEST → PARÁMETROS', title: '¿Usar los parámetros de este backtest?', message, confirmLabel: 'Guardar en Parámetros' });
  if (!ok) return;
  state.backtestApplyBusy = true; btError(''); syncBacktestApplyState();
  try {
    const response = await api('/api/backtest/apply', { method: 'POST', body: { params: tested } });
    state.backtestApplyBusy = false;
    state.savedConfig = clone(response.config); state.draft = clone(response.config); state.savedVersion = response.version;
    if (state.current) state.current.config = clone(response.config);
    state.backtestAppliedVersion = response.applied ? response.version : null;
    renderParamValues(); refreshDraftUI(); syncBacktestApplyState();
    const active = Array.isArray(response.active_accounts) && response.active_accounts.length > 0;
    $('bt-apply-status').textContent = response.applied
      ? (active ? 'Parámetros aplicados. Las cuentas con actividad usarán la nueva versión en su próxima entrada; las posiciones abiertas conservan su configuración.' : 'Parámetros aplicados. Ya están disponibles para OKX y Binance, en Demo/Testnet o Cuenta Real.')
      : 'Estos parámetros operativos ya coincidían con la configuración activa.';
    toast(response.applied ? 'Parámetros del backtest guardados en Configuración.' : 'Tus parámetros operativos ya coincidían con la configuración activa.', response.applied ? 'success' : 'info');
    applyState(await api('/api/state'));
  } catch (error) {
    state.backtestApplyBusy = false; syncBacktestApplyState();
    btError(error.message); toast(error.message, 'error');
  }
}
function renderBacktest(res) {
  $('bt-results').hidden = false; state.lastBacktest = res; state.backtestAppliedVersion = null; $('bt-apply-status').textContent = '';
  const s = res.stats || {}; const n = Number(s.n || 0);
  $('bt-result-eyebrow').textContent = res.dataset.label; $('bt-result-range').textContent = `${res.from} → ${res.to}`; $('bt-result-notice').textContent = res.notice || '';
  $('bt-m-n').textContent = String(n); $('bt-m-n-extra').textContent = n ? `≈ ${fmtNum(res.per_week, 1)} / semana` : '';
  if (!n) { for (const id of ['bt-m-net','bt-m-pf','bt-m-win','bt-m-dd','bt-m-r','bt-m-t','bt-m-exits']) $(id).textContent = '—'; setTone($('bt-m-net'), 0); $('bt-trades-empty').hidden = false; $('bt-trades-body').innerHTML = ''; syncBacktestApplyState(); return; }
  $('bt-m-net').textContent = `${s.netoPct > 0 ? '+' : ''}${fmtNum(s.netoPct)}%`; setTone($('bt-m-net'), s.netoPct);
  $('bt-m-pf').textContent = s.pf == null ? '∞' : fmtNum(s.pf); $('bt-m-win').textContent = fmtNum(s.aciertos, 1); $('bt-m-dd').textContent = fmtNum(s.ddMax, 1); $('bt-m-r').textContent = `${s.mediaR > 0 ? '+' : ''}${fmtNum(s.mediaR, 3)}`; setTone($('bt-m-r'), s.mediaR); $('bt-m-t').textContent = fmtNum(s.tStat, 2); $('bt-m-exits').textContent = `${s.tp || 0} / ${s.sl || 0} / ${s.tiempo || 0}`;
  $('bt-trades-empty').hidden = res.trades.length > 0;
  $('bt-trades-body').innerHTML = res.trades.map((t) => `<tr><td>${escapeHtml(fmtTime(Date.parse(t.entry_time)))}</td><td>${escapeHtml(fmtTime(Date.parse(t.exit_time)))}</td><td><span class="trade-side ${t.dir > 0 ? 'long' : 'short'}">${escapeHtml(t.side_label)}</span></td><td>${fmtPrice(t.ent)}</td><td>${fmtPrice(t.sal)}</td><td>${fmtQty(t.qty)}</td><td>${escapeHtml(t.motivo)}</td><td class="${t.pnl > 0 ? 'pos' : t.pnl < 0 ? 'neg' : ''}">${signed(t.pnl)} USDT</td><td>${signed(t.R)}</td></tr>`).join('');
  syncBacktestApplyState();
}
async function runBacktestFromUi(event) {
  event.preventDefault(); if (state.backtestBusy || state.backtestApplyBusy) return; btError('');
  const btn = $('bt-run'); if (!state.backtestDatasets) await loadBacktestOptions();
  const body = { dataset: $('bt-dataset').value, from: $('bt-from').value || null, to: $('bt-to').value || null, changes: btConfigFromForm() };
  if (!body.from || !body.to || body.from >= body.to) { btError('Elige un rango de fechas válido: desde debe ser anterior a hasta.'); return; }
  state.backtestBusy = true; btn.disabled = true; btn.textContent = 'Ejecutando backtest…'; $('bt-status').textContent = 'Procesando velas históricas. Puede tardar unos segundos…'; syncBacktestApplyState();
  try { const res = await api('/api/backtest/run', { method: 'POST', body }); renderBacktest(res); $('bt-status').textContent = res.stats.n ? `Listo: ${res.stats.n} operaciones simuladas.` : 'Listo: sin operaciones con estos parámetros.'; toast('Backtest completado. No se modificó tu bot ni tu configuración.', 'success'); }
  catch (error) { btError(error.message); $('bt-status').textContent = 'El backtest no se completó.'; toast(error.message, 'error'); }
  finally { state.backtestBusy = false; btn.disabled = false; btn.textContent = '▶ Ejecutar backtest'; syncBacktestApplyState(); }
}
/* ---------------------------------------------------------------- tema claro / oscuro */
function activeTheme() { return document.documentElement.dataset.theme === 'light' ? 'light' : 'dark'; }

function updateThemeControls(theme) {
  const isLight = theme === 'light';
  for (const id of ['btn-theme', 'btn-theme-auth']) {
    const button = $(id); if (!button) continue;
    button.setAttribute('aria-label', isLight ? 'Cambiar a modo oscuro' : 'Cambiar a modo claro');
    button.title = isLight ? 'Modo claro activo · cambiar a oscuro' : 'Modo oscuro activo · cambiar a claro';
    button.dataset.themeCurrent = theme;
  }
}

function applyTheme(theme, { persist = true } = {}) {
  const next = theme === 'light' ? 'light' : 'dark';
  document.documentElement.dataset.theme = next;
  const meta = $('theme-color-meta'); if (meta) meta.content = next === 'light' ? '#f2f8f5' : '#08110f';
  const favicon = $('favicon'); if (favicon) favicon.href = `/brand/favicon-${next}.png`;
  updateThemeControls(next);
  if (persist) { try { localStorage.setItem('desdibot_theme', next); } catch (_) { /* sin almacenamiento */ } }
  if (window.DesDiChart && typeof window.DesDiChart.refreshTheme === 'function') window.DesDiChart.refreshTheme();
  $('sr-status').textContent = next === 'light' ? 'Modo claro activado.' : 'Modo oscuro activado.';
}

function toggleTheme() { applyTheme(activeTheme() === 'dark' ? 'light' : 'dark'); }

function initTheme() { updateThemeControls(activeTheme()); }

/* ---------------------------------------------------------- avisos Web Push */
function pushSupported() { return ('serviceWorker' in navigator) && ('PushManager' in window) && ('Notification' in window); }
function pushLanguage() { return document.documentElement.lang === 'en' ? 'en' : 'es'; }
function pushKeyBytes(value) {
  const padded = String(value).replace(/-/g, '+').replace(/_/g, '/') + '='.repeat((4 - String(value).length % 4) % 4);
  const raw = atob(padded);
  return Uint8Array.from(raw, (char) => char.charCodeAt(0));
}
function pushBufferBase64(buffer) {
  if (!buffer) return '';
  const bytes = new Uint8Array(buffer); let binary = '';
  for (const byte of bytes) binary += String.fromCharCode(byte);
  return btoa(binary).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/g, '');
}
async function pushDigest(endpoint) {
  if (!window.crypto || !crypto.subtle || !endpoint) return '';
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(endpoint));
  return Array.from(new Uint8Array(digest), (byte) => byte.toString(16).padStart(2, '0')).join('');
}
async function pushRegistration() {
  let timer = 0;
  try {
    return await Promise.race([
      navigator.serviceWorker.ready,
      new Promise((_, reject) => { timer = window.setTimeout(() => reject(new Error('El servicio de notificaciones aún no está listo. Recarga la página e inténtalo de nuevo.')), 10000); }),
    ]);
  } finally { window.clearTimeout(timer); }
}
function pushSubscriptionPayload(subscription) {
  let data = {};
  try { data = subscription.toJSON ? subscription.toJSON() : {}; } catch (_) { data = {}; }
  const keys = data.keys || {};
  return {
    endpoint: subscription.endpoint || data.endpoint,
    p256dh: keys.p256dh || pushBufferBase64(subscription.getKey && subscription.getKey('p256dh')),
    auth: keys.auth || pushBufferBase64(subscription.getKey && subscription.getKey('auth')),
    lang: pushLanguage(), user_agent: String(navigator.userAgent || '').slice(0, 240),
  };
}
function setPushError(message = '') {
  pushUi.error = message;
  const node = $('push-error'); if (!node) return;
  node.hidden = !message; node.textContent = message;
}
function renderPushUi() {
  const section = $('push-section'); if (!section) return;
  const supported = pushSupported(), status = pushUi.status;
  const permission = supported ? Notification.permission : 'unsupported';
  const active = !!(supported && status && status.configured && permission === 'granted' && pushUi.local
    && pushUi.hash && Array.isArray(status.subscription_hashes) && status.subscription_hashes.includes(pushUi.hash));
  let state = 'checking', label = 'Comprobando avisos…', help = 'Verificando este dispositivo y el servidor.';
  if (!supported) {
    state = 'unsupported'; label = 'Este navegador no puede recibir avisos aquí.';
    help = /iPhone|iPad|iPod/i.test(navigator.userAgent)
      ? 'En iPhone, añade DesDiBot a la pantalla de inicio desde Safari y ábrela desde ahí. Requiere iOS 16.4 o superior.'
      : 'Abre DesDiBot desde Chrome en Android o desde un navegador compatible con Web Push.';
  } else if (!pushUi.checked || !status) {
    if (pushUi.checked && pushUi.error) { state = 'error'; label = 'No se pudo consultar el estado de los avisos.'; help = 'Revisa la conexión e inténtalo de nuevo.'; }
  } else if (!status.configured) {
    state = 'unconfigured'; label = 'Las notificaciones aún no están configuradas en el servidor.';
    help = 'Inténtalo de nuevo cuando el administrador termine de configurar Web Push.';
  } else if (permission === 'denied') {
    state = 'denied'; label = 'Notificaciones bloqueadas en este dispositivo.';
    help = 'Actívalas en los ajustes del navegador o de la aplicación y vuelve a abrir DesDiBot.';
  } else if (active) {
    state = 'active'; label = 'Avisos activos en este dispositivo.';
    help = 'Recibirás aquí las entradas, los cierres y las alertas importantes, aunque el teléfono esté bloqueado.';
  } else if (permission === 'granted' || permission === 'default') {
    state = 'off'; label = 'Avisos desactivados en este dispositivo.';
    help = 'Actívalos para recibir las órdenes ejecutadas, los cierres y las alertas aunque no tengas DesDiBot abierto.';
  }
  if (pushUi.busy && state !== 'unsupported') { label = state === 'active' ? 'Enviando aviso de prueba…' : 'Configurando avisos…'; }
  section.dataset.pushState = state;
  $('push-status-label').textContent = label; $('push-help').textContent = help;
  const enable = $('btn-push-enable'), test = $('btn-push-test'), disable = $('btn-push-disable');
  enable.hidden = !(supported && status && status.configured && ['default', 'granted'].includes(permission) && !active);
  enable.disabled = pushUi.busy;
  test.hidden = !active; test.disabled = pushUi.busy;
  disable.hidden = !(pushUi.local || active); disable.disabled = pushUi.busy;
}
async function refreshPushStatus() {
  const section = $('push-section'); if (!section) return;
  if (!state.user || state.accessForced) { section.hidden = true; return; }
  section.hidden = false; pushUi.checked = false; pushUi.local = null; pushUi.hash = null; setPushError('');
  renderPushUi();
  try {
    const status = await api('/api/push/status');
    pushUi.status = status;
    if (pushSupported() && status.configured) {
      try {
        const registration = await pushRegistration();
        const subscription = await registration.pushManager.getSubscription();
        pushUi.local = subscription || null;
        pushUi.hash = subscription ? await pushDigest(subscription.endpoint) : null;
      } catch (_) { pushUi.local = null; pushUi.hash = null; }
    }
    pushUi.checked = true; renderPushUi();
  } catch (error) {
    pushUi.checked = true; pushUi.status = null; pushUi.error = error.message || 'Error de conexión.';
    renderPushUi(); setPushError(pushUi.error);
  }
}
async function enablePush() {
  if (pushUi.busy) return;
  if (!pushSupported()) { setPushError('Este navegador no admite notificaciones Web Push en este contexto.'); renderPushUi(); return; }
  if (!pushUi.status || !pushUi.status.configured) { setPushError('El servidor aún no tiene configuradas las notificaciones.'); renderPushUi(); return; }
  pushUi.busy = true; setPushError(''); renderPushUi();
  try {
    let permission = Notification.permission;
    if (permission === 'default') permission = await Notification.requestPermission();
    if (permission !== 'granted') {
      pushUi.busy = false; renderPushUi();
      setPushError(permission === 'denied' ? 'No se concedió permiso. Activa las notificaciones en los ajustes del navegador o de la aplicación.' : 'El permiso de notificaciones sigue pendiente. Púlsalo de nuevo para permitirlo.');
      return;
    }
    const registration = await pushRegistration();
    let subscription = await registration.pushManager.getSubscription();
    if (subscription && pushUi.status.public_key) {
      const currentKey = pushBufferBase64(subscription.options && subscription.options.applicationServerKey);
      if (currentKey && currentKey !== pushUi.status.public_key) { try { await subscription.unsubscribe(); } catch (_) { /* reintento abajo */ } subscription = null; }
    }
    if (!subscription) {
      subscription = await registration.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: pushKeyBytes(pushUi.status.public_key) });
    }
    const response = await api('/api/push/subscribe', { method: 'POST', body: pushSubscriptionPayload(subscription) });
    pushUi.status = response; pushUi.local = subscription; pushUi.hash = await pushDigest(subscription.endpoint); pushUi.checked = true;
    pushUi.busy = false; renderPushUi();
    toast('Avisos activados en este dispositivo.', 'success');
  } catch (error) {
    pushUi.busy = false; renderPushUi();
    setPushError(error && error.message ? error.message : 'No se pudieron activar los avisos. Revisa el permiso de notificaciones e inténtalo de nuevo.');
  }
}
async function disablePush() {
  if (pushUi.busy) return;
  pushUi.busy = true; setPushError(''); renderPushUi();
  try {
    const registration = await pushRegistration();
    const subscription = pushUi.local || await registration.pushManager.getSubscription();
    let serverError = '';
    if (subscription) {
      try { pushUi.status = await api('/api/push/unsubscribe', { method: 'POST', body: { endpoint: subscription.endpoint } }); }
      catch (error) { serverError = error && error.message ? error.message : 'No se pudo contactar con el servidor.'; }
      await subscription.unsubscribe();
    }
    pushUi.local = null; pushUi.hash = null; pushUi.busy = false;
    if (!serverError) { pushUi.status = await api('/api/push/status'); toast('Avisos desactivados en este dispositivo.', 'info'); }
    else setPushError('Avisos desactivados en este teléfono. El servidor los retirará cuando se recupere la conexión.');
    renderPushUi();
  } catch (error) {
    pushUi.busy = false; renderPushUi(); setPushError(error && error.message ? error.message : 'No se pudieron desactivar los avisos.');
  }
}
async function sendPushTest() {
  if (pushUi.busy) return;
  pushUi.busy = true; setPushError(''); renderPushUi();
  let failed = '';
  try {
    const result = await api('/api/push/test', { method: 'POST', body: { lang: pushLanguage() } });
    if (result.ok && result.sent > 0) toast('Aviso de prueba enviado. Debe aparecer en este teléfono.', 'success');
    else failed = 'No se pudo entregar el aviso. Vuelve a activar los avisos o revisa los permisos de notificaciones del sistema.';
  } catch (error) { failed = error && error.message ? error.message : 'No se pudo enviar el aviso de prueba.'; }
  pushUi.busy = false;
  if (failed) { await refreshPushStatus(); setPushError(failed); }
  renderPushUi();
}
async function detachPushFromServer() {
  if (!pushSupported()) return;
  try {
    const registration = await pushRegistration();
    const subscription = await registration.pushManager.getSubscription();
    if (subscription) await api('/api/push/unsubscribe', { method: 'POST', body: { endpoint: subscription.endpoint } });
  } catch (_) { /* el cierre de sesión no depende de la red push */ }
}

/* ---------------------------------------------------------------- arranque */
function bindEvents() {
  for (const link of document.querySelectorAll('[data-home-link]')) {
    link.addEventListener('click', (event) => {
      event.preventDefault();
      closePanelMenu();
      setView('dashboard');
      pollState();
    });
  }
  for (const link of document.querySelectorAll('[data-reload-auth]')) {
    link.addEventListener('click', (event) => { event.preventDefault(); window.location.reload(); });
  }
  $('btn-theme').addEventListener('click', toggleTheme);
  $('btn-theme-auth').addEventListener('click', toggleTheme);
  bindPasswordEyes();
  $('auth-form').addEventListener('submit', submitAuth);
  $('btn-logout').addEventListener('click', logout); $('btn-logout-mobile').addEventListener('click', logout);
  $('btn-account').addEventListener('click', () => openAccessDialog());
  $('pm-account').addEventListener('click', () => { closePanelMenu(); openAccessDialog(); });
  $('btn-push-enable').addEventListener('click', enablePush);
  $('btn-push-test').addEventListener('click', sendPushTest);
  $('btn-push-disable').addEventListener('click', disablePush);
  if ('serviceWorker' in navigator) navigator.serviceWorker.addEventListener('message', (event) => {
    const message = event.data || {};
    if (message.type === 'desdibot:navigate' && state.schema && ['dashboard', 'okx', 'testnet'].includes(message.view)) setView(message.view);
  });
  $('access-close').addEventListener('click', () => closeAccessDialog());
  $('access-logout').addEventListener('click', logout);
  $('access-dialog').addEventListener('cancel', (event) => { if (state.accessForced) event.preventDefault(); });
  $('access-dialog').addEventListener('click', (event) => { if (event.target === $('access-dialog') && !state.accessForced) closeAccessDialog(); });
  $('password-form').addEventListener('submit', submitPasswordChange);
  $('users-list').addEventListener('click', onUsersListClick);
  $('users-list').addEventListener('change', onUsersListChange);
  $('user-reset-form').addEventListener('submit', submitUserReset);
  $('user-reset-cancel').addEventListener('click', closeResetPanel);
  $('user-create-form').addEventListener('submit', submitUserCreate);
  for (const button of document.querySelectorAll('.nav-item')) button.addEventListener('click', () => setView(button.dataset.view));
  $('btn-save-config').addEventListener('click', saveConfig); $('btn-discard-config').addEventListener('click', discardChanges); $('btn-defaults-config').addEventListener('click', loadBaseline);
  $('params-search').addEventListener('input', filterParams);
  $('confirm-ok').addEventListener('click', () => settleConfirm(true)); $('confirm-cancel').addEventListener('click', () => settleConfirm(false));
  $('confirm-dialog').addEventListener('cancel', (event) => { event.preventDefault(); settleConfirm(false); });
  bindSnapshotViewer();
  $('btn-refresh-activity').addEventListener('click', loadActivity);
  $('real-connect-form').addEventListener('submit', submitRealConnection);
  $('okx-real-connect-form').addEventListener('submit', submitOkxRealConnection);
  $('btn-okx-real-refresh').addEventListener('click', refreshOkxRealAccount);
  $('btn-okx-real-disconnect').addEventListener('click', disconnectOkxRealAccount);
  $('btn-real-refresh').addEventListener('click', refreshRealAccount);
  $('btn-real-disconnect').addEventListener('click', disconnectRealAccount);
  $('tn-connect-form').addEventListener('submit', submitTestnetConnection);
  $('btn-tn-refresh').addEventListener('click', testnetRefresh);
  $('btn-tn-start').addEventListener('click', testnetStart);
  $('btn-tn-stop').addEventListener('click', testnetStop);
  $('btn-tn-close').addEventListener('click', testnetCloseAll);
  $('btn-tn-reconcile').addEventListener('click', testnetReconcile);
  $('btn-tn-disconnect').addEventListener('click', testnetDisconnect);
  $('tn-risk-form').addEventListener('submit', saveTestnetRisk);
  $('bt-form').addEventListener('submit', runBacktestFromUi);
  $('bt-apply').addEventListener('click', applyBacktestConfig);
  $('bt-dataset').addEventListener('change', btDatasetChanged);
  $('bt-load-active').addEventListener('click', () => btFillFromConfig(state.savedConfig || state.current?.config?.config || {}));  $('okx-connect-form').addEventListener('submit', submitOkxConnection);
  $('btn-okx-refresh').addEventListener('click', okxRefresh);
  $('btn-okx-start').addEventListener('click', okxStart);
  $('btn-okx-stop').addEventListener('click', okxStop);
  $('btn-okx-close').addEventListener('click', okxCloseAll);
  $('btn-okx-reconcile').addEventListener('click', okxReconcile);
  $('btn-okx-disconnect').addEventListener('click', okxDisconnect);
  $('okx-risk-form').addEventListener('submit', saveOkxRisk);
  $('btn-okx-use-binance').addEventListener('click', () => switchProvider('binance'));
  $('btn-binance-use-okx').addEventListener('click', () => switchProvider('okx'));
  $('btn-mode-sidebar').addEventListener('click', () => setView('dashboard'));
  /* btn-mode-top: menú Panel y cuentas, conectado en initConsolidatedUi. */
  window.addEventListener('beforeinstallprompt', (event) => { event.preventDefault(); state.deferredPrompt = event; $('btn-install').hidden = false; });
  $('btn-install').addEventListener('click', async () => {
    if (!state.deferredPrompt) return;
    state.deferredPrompt.prompt(); try { await state.deferredPrompt.userChoice; } catch (_) { /* nada */ }
    state.deferredPrompt = null; $('btn-install').hidden = true;
  });
  window.addEventListener('appinstalled', () => { $('btn-install').hidden = true; toast('DesDiBot se instaló como aplicación.', 'success'); });
  document.addEventListener('visibilitychange', () => { if (!document.hidden && state.schema) pollState(); });
  initOkxLiveUi();
  initBinanceLiveUi();
  initConsolidatedUi();
}

async function init() {
  initTheme();
  bindEvents();
  if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch(() => {});
  let flash = '';
  try { flash = sessionStorage.getItem('desdibot_flash') || ''; if (flash) sessionStorage.removeItem('desdibot_flash'); } catch (_) { /* almacenamiento no disponible */ }
  try {
    const status = await api('/api/auth/status');
    if (status.authenticated) {
      state.csrf = status.csrf_token;
      setSessionUser(status);
      if (status.must_change_password) {
        showAuth(false);
        $('auth-card').hidden = true;
        openAccessDialog({ forced: true });
      } else {
        await enterApp();
        if (flash) toast(flash, 'success');
      }
    } else showAuth(!!status.setup_required, flash);
  } catch (error) {
    showAuth(false, error.message);
  } finally {
    $('boot-screen').hidden = true;
  }
}

init();

/* ------------------------------------------------ OKX CUENTA REAL · DINERO REAL */
function okxLiveFormError(message = '') { const el = $('okxl-connect-error'); el.hidden = !message; el.textContent = message; }
function renderOkxLive() {
  const d = state.okxLive; if (!d) return;
  $('okxl-loading').hidden = true; const connected = !!d.connected, p = d.position;
  $('okxl-disconnected').hidden = connected; $('okxl-dashboard').hidden = !connected; $('okxl-nav-dot').hidden = !(d.enabled || p);
  $('okxl-phase-pill').className = 'testnet-phase ' + (d.blocked_reason ? 'pill-blocked' : connected ? 'pill-connected' : '');
  $('okxl-phase-label').textContent = d.phase_label || (connected ? 'OKX real conectado' : 'Sin conectar');
  if (d.enabled || p) { $('btn-mode-top').classList.add('testnet-active'); $('sidebar-mode-label').textContent = 'OKX · REAL'; }
  if (!connected) return;
  const acct = d.account || {}, s = acct.summary || {}, risk = d.risk || {};
  $('okxl-key-hint').textContent = d.api_key_hint || '—'; $('okxl-verified-at').textContent = fmtTime(d.verified_at); $('okxl-fetched-at').textContent = acct.fetched_at ? `Leído ${fmtTime(acct.fetched_at)}` : 'Sin lectura';
  $('okxl-wallet').textContent = fmtUsdt(s.wallet_balance); $('okxl-available').textContent = fmtUsdt(s.available_balance); $('okxl-unrealized').textContent = signed(s.unrealized_pnl); setTone($('okxl-unrealized'), s.unrealized_pnl); $('okxl-margin').textContent = fmtUsdt(s.margin_balance);
  $('okxl-acct-type').textContent = acct.account_type || '—'; $('okxl-pos-mode').textContent = acct.position_mode || '—';
  const blocked = d.blocked_reason || (acct.position_mode && acct.position_mode !== 'NET' ? 'long_short_mode' : '');
  $('okxl-blocked').hidden = !blocked; if (blocked) $('okxl-blocked-text').textContent = `${blocked} — ${blocked === 'long_short_mode' ? 'Cambia tu cuenta real OKX a modo neto antes de armar.' : 'Revisa el registro y tu cuenta OKX real. No se abrirán entradas hasta reconciliar.'}`;
  const tag = $('okxl-bot-state'); if (blocked) { tag.textContent = 'BLOQUEADO'; tag.className = 'tn-mode-tag blocked'; } else if (p) { tag.textContent = 'EN POSICIÓN REAL'; tag.className = 'tn-mode-tag position'; } else if (d.enabled) { tag.textContent = 'ARMADO · DINERO REAL'; tag.className = 'tn-mode-tag armed'; } else { tag.textContent = 'DETENIDO'; tag.className = 'tn-mode-tag'; }
  $('okxl-control-copy').textContent = blocked ? 'Las entradas reales están bloqueadas. Revisa la causa y pulsa Reconciliar; no fuerces una orden sin OCO.' : d.enabled ? (p ? 'Bot real armado con una posición abierta: solo gestiona su OCO.' : 'Bot real ARMADO: buscará señales en velas cerradas nuevas y podrá enviar órdenes a mercado con dinero real.') : p ? 'Entradas nuevas detenidas. La posición real abierta sigue gestionándose con su OCO.' : 'Bot real detenido. Puedes revisar tu saldo y límites antes de armarlo. Al reiniciar, las entradas nuevas se desarman.';
  const busy = state.okxLiveBusy || false;
  $('btn-okxl-start').disabled = busy || d.enabled || !!blocked || !!p; $('btn-okxl-stop').disabled = busy || !d.enabled; $('btn-okxl-close').disabled = busy || !p; $('btn-okxl-refresh').disabled = busy; $('btn-okxl-reconcile').disabled = busy; $('btn-okxl-disconnect').disabled = busy || d.enabled || !!p;
  if (document.activeElement !== $('okxl-loss-pct')) $('okxl-loss-pct').value = String(risk.daily_loss_limit_pct ?? 5); if (document.activeElement !== $('okxl-max-losses')) $('okxl-max-losses').value = String(risk.max_losing_trades_per_day ?? 5);
  $('okxl-risk-summary').textContent = riskPolicySummary(risk, 'reales');
  $('okxl-position-empty').hidden = !!p; $('okxl-position-detail').hidden = !p; $('okxl-pos-status').textContent = p ? 'POSICIÓN REAL ABIERTA' : 'SIN POSICIÓN';
  if (p) {
    const sideEl = $('okxl-pos-side'); sideEl.textContent = p.side_label; sideEl.className = `trade-side ${Number(p.side) > 0 ? 'long' : 'short'}`;
    $('okxl-pos-inst').textContent = p.inst_id || p.symbol; $('okxl-pos-contracts').textContent = `${fmtQty(p.contracts)} contratos`; $('okxl-pos-lev').textContent = `${p.leverage}x · ${p.margin_mode === 'cross' ? 'CRUZADO' : p.margin_mode}`;
    $('okxl-pos-entry').textContent = fmtPrice(p.entry_price); $('okxl-pos-stop').textContent = fmtPrice(p.stop_price); $('okxl-pos-take').textContent = fmtPrice(p.take_price); $('okxl-pos-notional').textContent = fmtUsdt(p.notional);
    $('okxl-pos-qty').textContent = `${fmtQty(p.quantity)} ${(p.inst_id || '').split('-')[0]}`; $('okxl-pos-opened').textContent = fmtTime(p.opened_at); $('okxl-pos-config').textContent = `v${p.config_version}`; $('okxl-pos-algo').textContent = p.algo_id || '—'; $('okxl-pos-entry-order').textContent = p.entry_order_id || '—';
    const sw = $('okxl-snapshot-wrap'), surl = p.snapshot_url || ''; sw.hidden = !surl;
    if (surl) {
      $('okxl-snapshot-link').href = surl; $('okxl-snapshot-open').href = surl;
      const shot = { title: 'Captura de entrada · OKX - Cuenta Real', subtitle: `${p.side_label} · ${p.inst_id} · entrada ${fmtPrice(p.entry_price)} USDT`, eyebrow: 'CAPTURA DE ENTRADA REAL', alt: `Captura de entrada real ${p.side_label} en ${p.inst_id}` };
      for (const id of ['okxl-snapshot-link', 'okxl-snapshot-open']) Object.assign($(id).dataset, { snapshotTitle: shot.title, snapshotSubtitle: shot.subtitle, snapshotEyebrow: shot.eyebrow, snapshotAlt: shot.alt });
      const simg = $('okxl-snapshot-img'); if (!simg.getAttribute('src') || simg.dataset.snapshot !== p.snapshot_id) { simg.src = surl; simg.dataset.snapshot = p.snapshot_id || ''; simg.alt = shot.alt; }
    }
  }
  const trades = d.trades || []; $('okxl-trades-count').textContent = String(trades.length); $('okxl-trades-empty').hidden = trades.length > 0;
  $('okxl-trades-body').innerHTML = trades.map((t) => `<tr><td><strong>${escapeHtml(t.symbol)}</strong></td><td><span class="trade-side ${Number(t.side) > 0 ? 'long' : 'short'}">${escapeHtml(t.side_label)}</span></td><td>${fmtPrice(t.entry_price)}</td><td>${fmtPrice(t.exit_price)}</td><td>${escapeHtml(t.reason)}</td><td class="${t.pnl > 0 ? 'pos' : t.pnl < 0 ? 'neg' : ''}">${signed(t.pnl)} USDT</td><td>${signed(t.r_multiple)}</td><td>${tradeCaptureLinks(t, 'OKX - Cuenta Real', true)}</td></tr>`).join('');
  renderLogs(d.logs || [], $('okxl-logs'));
}
async function loadOkxLiveStatus(showErrors = false) {
  if (!state.schema || state.okxLiveLoading) return; state.okxLiveLoading = true;
  try { state.okxLive = await api('/api/okx-live'); $('okxl-loading').hidden = true; renderOkxLive(); }
  catch (error) { if (showErrors) { $('okxl-loading').hidden = false; $('okxl-loading').textContent = `No se pudo leer OKX real: ${error.message}`; if (error.status !== 401) toast(error.message, 'error'); } }
  finally { state.okxLiveLoading = false; }
}
async function okxLiveAction(path, method = 'POST', body = undefined) { state.okxLive = await api(path, { method, body }); renderOkxLive(); return state.okxLive; }
async function okxLiveRun(fn, okMessage) { if (state.okxLiveBusy) return; state.okxLiveBusy = true; renderOkxLive(); try { await fn(); toast(okMessage, 'success'); } catch (error) { toast(error.message, 'error'); } finally { state.okxLiveBusy = false; renderOkxLive(); } }
async function submitOkxLiveConnection(event) {
  event.preventDefault(); if (state.okxLiveBusy) return; okxLiveFormError('');
  const key = $('okxl-api-key').value.trim(), secret = $('okxl-api-secret').value.trim(), phrase = $('okxl-passphrase').value.trim();
  if (key.length < 8 || secret.length < 8 || phrase.length < 4) { okxLiveFormError('Revisa API Key, Secret y Passphrase reales: parecen incompletos.'); return; }
  if (!$('okxl-consent').checked) { okxLiveFormError('Debes confirmar que usarás una API de tu cuenta real con dinero real.'); return; }
  state.okxLiveBusy = true; $('okxl-connect-label').textContent = 'Validando permisos reales en OKX…'; $('okxl-connect-submit').disabled = true;
  try { state.okxLive = await api('/api/okx-live/connect', { method: 'POST', body: { api_key: key, api_secret: secret, passphrase: phrase } }); $('okxl-api-key').value = ''; $('okxl-api-secret').value = ''; $('okxl-passphrase').value = ''; $('okxl-consent').checked = false; for (const id of ['okxl-api-key', 'okxl-api-secret', 'okxl-passphrase']) $(id).type = 'password'; renderOkxLive(); toast('Cuenta real OKX conectada. El bot sigue DETENIDO hasta que lo armes con confirmación.', 'success'); }
  catch (error) { okxLiveFormError(error.message); toast(error.message, 'error'); }
  finally { state.okxLiveBusy = false; $('okxl-connect-submit').disabled = false; $('okxl-connect-label').textContent = 'Validar y conectar cuenta real'; renderOkxLive(); }
}
async function okxLiveStart() {
  if (state.okxLiveBusy || !state.okxLive?.connected) return;
  const ok = await askConfirm({ eyebrow: 'DINERO REAL · CONFIRMACIÓN', title: '¿Armar el bot con DINERO REAL?', message: 'A partir de ahora DesDiBot podrá enviar órdenes a mercado a tu cuenta real OKX usando las señales y el riesgo configurados en Parámetros. Puedes perder dinero real. El bot no puede retirar fondos. Al reiniciar el proceso las entradas nuevas se desarmarán.', confirmLabel: 'Sí, operar con dinero real' });
  if (!ok) return; state.okxLiveBusy = true; renderOkxLive();
  try { state.okxLive = await api('/api/okx-live/start', { method: 'POST', body: { confirm_real: true } }); toast('BOT REAL ARMADO. Órdenes con dinero real habilitadas; el bot espera una señal nueva.', 'success'); }
  catch (error) { toast(error.message, 'error'); } finally { state.okxLiveBusy = false; renderOkxLive(); }
}
function okxLiveStop() { return okxLiveRun(() => okxLiveAction('/api/okx-live/stop'), 'Entradas reales detenidas. La posición abierta conserva su OCO.'); }
function okxLiveRefresh() { return okxLiveRun(() => okxLiveAction('/api/okx-live/refresh'), 'Saldo y posiciones reales actualizados desde OKX.'); }
function okxLiveReconcile() { return okxLiveRun(() => okxLiveAction('/api/okx-live/reconcile'), 'Reconciliación real completada sin órdenes nuevas.'); }
async function okxLiveClose() {
  if (state.okxLiveBusy || !state.okxLive?.position) return;
  const ok = await askConfirm({ eyebrow: 'DINERO REAL · CIERRE A MERCADO', title: '¿Cerrar toda la posición real?', message: 'Se enviará una orden reduceOnly a mercado a OKX real. El cierre real puede tener deslizamiento y comisiones. Esta acción no puede deshacerse.', confirmLabel: 'Sí, cerrar con dinero real' }); if (!ok) return;
  await okxLiveRun(() => okxLiveAction('/api/okx-live/close-all', 'POST', { confirm: true }), 'Orden de cierre real enviada y confirmada según OKX.');
}
async function okxLiveDisconnect() {
  if (state.okxLiveBusy) return; const ok = await askConfirm({ eyebrow: 'CUENTA REAL OKX', title: '¿Desconectar credenciales reales de DesDiBot?', message: 'Solo se eliminarán las credenciales guardadas para ejecución real en DesDiBot. No se cancelan órdenes ni se cierra ninguna posición en OKX. Detén las entradas y cierra primero cualquier posición.', confirmLabel: 'Desconectar credenciales reales' }); if (!ok) return;
  await okxLiveRun(() => okxLiveAction('/api/okx-live', 'DELETE'), 'Credenciales reales eliminadas de DesDiBot.');
}
async function saveOkxLiveRisk(event) {
  event.preventDefault(); if (state.okxLiveBusy) return;
  const pct = Number($('okxl-loss-pct').value), maxLosses = Number($('okxl-max-losses').value);
  if (!Number.isFinite(pct) || pct <= 0 || pct > 5 || !Number.isInteger(maxLosses) || maxLosses < 1 || maxLosses > 5) { toast('Máximo 5 operaciones perdedoras y pérdida diaria entre 0 y 5 % del capital.', 'warning'); return; }
  await okxLiveRun(() => okxLiveAction('/api/okx-live/settings', 'PATCH', { daily_loss_limit_pct: pct, max_losing_trades_per_day: maxLosses }), 'Límites de dinero real guardados.');
}
function initOkxLiveUi() {
  $('okxl-connect-form').addEventListener('submit', submitOkxLiveConnection); $('btn-okxl-refresh').addEventListener('click', okxLiveRefresh); $('btn-okxl-start').addEventListener('click', okxLiveStart); $('btn-okxl-stop').addEventListener('click', okxLiveStop); $('btn-okxl-close').addEventListener('click', okxLiveClose); $('btn-okxl-reconcile').addEventListener('click', okxLiveReconcile); $('btn-okxl-disconnect').addEventListener('click', okxLiveDisconnect); $('okxl-risk-form').addEventListener('submit', saveOkxLiveRisk);
}
/* ================= INTERFAZ CONSOLIDADA · RESUMEN MULTICUENTA ================= */
function ovLogoSvg(kind) {
  if (kind === 'okx') return '<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M 7.15 8.685 C 7.18 8.705 7.2 8.745 7.2 8.785 L 7.2 15.225 C 7.2 15.265 7.18 15.305 7.15 15.325 C 7.121 15.355 7.082 15.372 7.04 15.375 L 0.16 15.375 C 0.118 15.372 0.079 15.355 0.05 15.325 C 0.02 15.3 0.002 15.264 0 15.225 L 0 8.785 C 0 8.745 0.02 8.705 0.05 8.685 C 0.079 8.655 0.118 8.638 0.16 8.635 L 7.04 8.635 C 7.08 8.635 7.12 8.655 7.15 8.685 Z M 4.8 11.035 C 4.798 10.996 4.78 10.96 4.75 10.935 C 4.721 10.905 4.682 10.887 4.64 10.885 L 2.56 10.885 C 2.52 10.885 2.481 10.899 2.45 10.925 C 2.42 10.95 2.402 10.986 2.4 11.025 L 2.4 12.975 C 2.4 13.015 2.42 13.055 2.45 13.075 C 2.48 13.115 2.52 13.125 2.56 13.125 L 4.64 13.125 C 4.68 13.125 4.72 13.115 4.75 13.085 C 4.78 13.06 4.798 13.024 4.8 12.985 L 4.8 11.035 Z M 21.6 11.035 L 21.6 12.975 C 21.6 13.065 21.53 13.125 21.44 13.125 L 19.36 13.125 C 19.27 13.125 19.2 13.065 19.2 12.975 L 19.2 11.035 C 19.2 10.955 19.27 10.885 19.36 10.885 L 21.44 10.885 C 21.53 10.885 21.6 10.945 21.6 11.035 Z M 19.2 8.785 L 19.2 10.735 C 19.2 10.815 19.13 10.885 19.04 10.885 L 16.96 10.885 C 16.87 10.885 16.8 10.815 16.8 10.735 L 16.8 8.785 C 16.8 8.705 16.87 8.635 16.96 8.635 L 19.04 8.635 C 19.13 8.635 19.2 8.705 19.2 8.785 Z M 24 8.785 L 24 10.735 C 24 10.815 23.93 10.885 23.84 10.885 L 21.76 10.885 C 21.67 10.885 21.6 10.815 21.6 10.735 L 21.6 8.785 C 21.6 8.705 21.67 8.635 21.76 8.635 L 23.84 8.635 C 23.93 8.635 24 8.705 24 8.785 Z M 19.2 13.285 L 19.2 15.225 C 19.2 15.305 19.13 15.375 19.04 15.375 L 16.96 15.375 C 16.87 15.375 16.8 15.305 16.8 15.225 L 16.8 13.275 C 16.8 13.195 16.87 13.125 16.96 13.125 L 19.04 13.125 C 19.13 13.125 19.2 13.195 19.2 13.275 L 19.2 13.285 Z M 24 13.285 L 24 15.225 C 24 15.305 23.93 15.375 23.84 15.375 L 21.76 15.375 C 21.67 15.375 21.6 15.305 21.6 15.225 L 21.6 13.275 C 21.6 13.195 21.67 13.125 21.76 13.125 L 23.84 13.125 C 23.93 13.125 24 13.195 24 13.275 L 24 13.285 Z M 15.6 8.785 L 15.6 10.735 C 15.6 10.815 15.53 10.885 15.44 10.885 L 13.36 10.885 C 13.27 10.885 13.2 10.815 13.2 10.735 L 13.2 8.785 C 13.2 8.705 13.27 8.635 13.36 8.635 L 15.44 8.635 C 15.53 8.635 15.6 8.705 15.6 8.785 Z M 15.6 13.285 L 15.6 15.225 C 15.6 15.305 15.53 15.375 15.44 15.375 L 13.36 15.375 C 13.27 15.375 13.2 15.305 13.2 15.225 L 13.2 13.275 C 13.2 13.195 13.27 13.125 13.36 13.125 L 15.44 13.125 C 15.53 13.125 15.6 13.195 15.6 13.275 L 15.6 13.285 Z M 13.2 12.985 C 13.195 13.069 13.125 13.135 13.04 13.135 L 10.8 13.135 L 10.8 15.215 C 10.8 15.255 10.78 15.295 10.75 15.325 C 10.719 15.351 10.68 15.365 10.64 15.365 L 8.56 15.365 C 8.516 15.368 8.473 15.353 8.44 15.325 C 8.414 15.298 8.399 15.262 8.4 15.225 L 8.4 8.775 C 8.4 8.735 8.41 8.695 8.44 8.675 C 8.472 8.643 8.515 8.625 8.56 8.625 L 10.64 8.625 C 10.68 8.625 10.72 8.645 10.75 8.675 C 10.78 8.695 10.8 8.735 10.8 8.775 L 10.8 10.875 L 13.04 10.875 C 13.08 10.875 13.12 10.885 13.15 10.915 C 13.18 10.945 13.2 10.985 13.2 11.015 L 13.2 12.965 L 13.2 12.985 Z"/></svg>';
  return '<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M16.624 13.9202l2.7175 2.7154-7.353 7.353-7.353-7.352 2.7175-2.7164 4.6355 4.6595 4.6356-4.6595zm4.6366-4.6366L24 12l-2.7154 2.7164L18.5682 12l2.6924-2.7164zm-9.272.001l2.7163 2.6914-2.7164 2.7174v-.001L9.2721 12l2.7164-2.7154zm-9.2722-.001L5.4088 12l-2.6914 2.6924L0 12l2.7164-2.7164zM11.9885.0115l7.353 7.329-2.7174 2.7154-4.6356-4.6356-4.6355 4.6595-2.7174-2.7154 7.353-7.353z"/></svg>';
}
function switchOkxVenue(mode) {
  const real = mode === 'real'; state.okxVenue = real ? 'real' : 'demo';
  try { localStorage.setItem('desdibot_okx_venue', state.okxVenue); } catch (_) {}
  const demoSurf = $('okx-surface-demo'), realSurf = $('okx-surface-real'); if (!demoSurf || !realSurf) return;
  demoSurf.hidden = real; realSurf.hidden = !real;
  for (const b of document.querySelectorAll('[data-okx-venue]')) { const on = b.dataset.okxVenue === state.okxVenue; b.classList.toggle('active', on); b.setAttribute('aria-selected', String(on)); }
  syncPanelMenuSelection();
  if (real) loadOkxLiveStatus(); else loadOkxStatus();
}
function switchBinanceVenue(mode) {
  const real = mode === 'real'; state.binanceVenue = real ? 'real' : 'bt';
  try { localStorage.setItem('desdibot_binance_venue', state.binanceVenue); } catch (_) {}
  const bt = $('binance-surface-bt'), realSurf = $('binance-surface-real'); if (!bt || !realSurf) return;
  bt.hidden = real; realSurf.hidden = !real;
  for (const b of document.querySelectorAll('[data-binance-venue]')) { const on = b.dataset.binanceVenue === state.binanceVenue; b.classList.toggle('active', on); b.setAttribute('aria-selected', String(on)); }
  syncPanelMenuSelection();
  if (real) loadBinanceLiveStatus();
}
function positionPanelMenu() {
  const menu = $('panel-menu'), button = $('btn-mode-top'); if (!menu || !button) return;
  if (menu.hidden || window.innerWidth > 700) { menu.style.top = ''; menu.style.maxHeight = ''; return; }
  // En móvil el ancla natural del botón puede dejar el menú fuera del viewport
  // en pantallas estrechas. Se fija al viewport bajo el botón y se limita su
  // altura para que también se pueda recorrer en horizontal/sin mucho alto.
  const top = Math.round(button.getBoundingClientRect().bottom + 8);
  menu.style.top = `${top}px`;
  menu.style.maxHeight = `${Math.max(120, Math.floor(window.innerHeight - top - 12))}px`;
}
function closePanelMenu() { const menu = $('panel-menu'), btn = $('btn-mode-top'); if (menu) menu.hidden = true; if (btn) btn.setAttribute('aria-expanded', 'false'); positionPanelMenu(); }
function initConsolidatedUi() {
  for (const b of document.querySelectorAll('[data-okx-venue]')) b.addEventListener('click', () => switchOkxVenue(b.dataset.okxVenue));
  for (const b of document.querySelectorAll('[data-binance-venue]')) b.addEventListener('click', () => switchBinanceVenue(b.dataset.binanceVenue));
  document.addEventListener('click', (event) => {
    const el = event.target.closest('[data-goto]'); if (!el) return;
    const venue = el.dataset.venue || '';
    if (venue === 'okx-real') switchOkxVenue('real'); else if (venue === 'okx-demo') switchOkxVenue('demo');
    if (venue === 'binance-bt') switchBinanceVenue('bt'); else if (venue === 'binance-real') switchBinanceVenue('real');
    setView(el.dataset.goto);
    if (el.closest('#panel-menu')) closePanelMenu();
  });
  $('btn-mode-top').addEventListener('click', (event) => { event.stopPropagation(); const menu = $('panel-menu'), open = menu.hidden; if (open) syncPanelMenuSelection(); menu.hidden = !open; $('btn-mode-top').setAttribute('aria-expanded', String(open)); if (open) positionPanelMenu(); });
  window.addEventListener('resize', positionPanelMenu);
  document.addEventListener('click', (event) => { const menu = $('panel-menu'); if (menu && !menu.hidden && !event.target.closest('#panel-menu') && !event.target.closest('#btn-mode-top')) closePanelMenu(); });
  document.addEventListener('keydown', (event) => { if (event.key === 'Escape') closePanelMenu(); });
  $('ov-edit-params').addEventListener('click', () => setView('config'));
  switchOkxVenue(state.okxVenue || 'demo'); switchBinanceVenue(state.binanceVenue || 'bt'); renderOverview();
}
function renderOverview() {
  if (!$('ov-headline')) return;
  const d = state.okx || {}, l = state.okxLive || {}, n = state.binanceLive || {}, t = state.testnet || {}, b = state.realAccount || {};
  const cfg = state.savedConfig || state.current?.config?.config || state.draft || state.defaults || {}, ver = state.savedVersion || state.current?.config?.version || '—';
  const okxRealActive = !!(l.enabled || l.position), binanceRealActive = !!(n.enabled || n.position), liveActive = okxRealActive || binanceRealActive, demoActive = !!(d.enabled || d.position), btActive = !!(t.enabled && state.provider === 'binance');
  let statePill = 'MESA DE CONTROL', headline = 'Tu mesa de trading, en una sola vista', description = 'Revisa el estado de OKX - Demo, OKX - Cuenta Real, Binance - Testnet y Binance - Cuenta Real. Cada cuenta está aislada; solo las que armes podrán buscar entradas.', visualLabel = 'EN ESPERA', visualNote = 'Sin órdenes en curso';
  if (okxRealActive && binanceRealActive) { statePill = '2 CUENTAS REALES EN VIGILANCIA'; headline = 'Dos cuentas reales en juego'; description = 'OKX - Cuenta Real y Binance - Cuenta Real están activos al mismo tiempo. Cada uno opera con su propia API, su propio saldo y su propia posición; revisa ambas cuentas reales.'; visualLabel = 'DINERO REAL ACTIVO'; visualNote = 'Dos cuentas reales en vigilancia'; }
  else if (binanceRealActive) { statePill = 'DINERO REAL EN VIGILANCIA'; headline = 'Tu cuenta real Binance está en juego'; description = `Binance - Cuenta Real está ${n.position ? 'gestionando una posición abierta' : 'armado y esperando una nueva señal'}. Cada entrada puede ser una orden a mercado con dinero real y sus protecciones SL/TP.`; visualLabel = n.position ? 'POSICIÓN REAL' : 'ARMADO REAL'; visualNote = n.enabled ? 'Órdenes con dinero real habilitadas' : 'Entradas nuevas detenidas'; }
  else if (okxRealActive) { statePill = 'DINERO REAL EN VIGILANCIA'; headline = 'Tu cuenta real está en juego'; description = `OKX - Cuenta Real está ${l.position ? 'gestionando una posición abierta' : 'armado y esperando una nueva señal'}. Cada entrada puede ser una orden a mercado con dinero real y su OCO protector.`; visualLabel = l.position ? 'POSICIÓN REAL' : 'ARMADO REAL'; visualNote = l.enabled ? 'Órdenes con dinero real habilitadas' : 'Entradas nuevas detenidas'; }
  else if (demoActive) { statePill = 'MESA EN VIGILANCIA'; headline = 'Mercado bajo vigilancia'; description = `OKX - Demo está ${d.position ? 'gestionando una posición Demo' : 'armado y esperando señales'}. Opera con dinero ficticio usando datos públicos de OKX SWAP.`; visualLabel = d.position ? 'POSICIÓN DEMO' : 'ARMADO DEMO'; visualNote = d.enabled ? 'Dinero ficticio · riesgo controlado' : 'Entradas Demo detenidas'; }
  else if (btActive) { statePill = 'TESTNET EN VIGILANCIA'; headline = 'Binance - Testnet está activo'; description = 'El bot está armado en Binance - Testnet. Las órdenes son reales del entorno de pruebas, sin dinero real.'; visualLabel = t.position ? 'POSICIÓN TESTNET' : 'ARMADO TESTNET'; visualNote = 'Dinero ficticio · entorno de pruebas'; }
  else if (l.connected) { statePill = 'CUENTA REAL CONECTADA · DETENIDA'; headline = 'Cuenta real lista, bot detenido'; description = 'OKX - Cuenta Real está conectada pero no armada. Revisa tu saldo y límites antes de pulsar «Armar con dinero real». Nada se enviará hasta que lo confirmes.'; visualLabel = 'REAL EN ESPERA'; visualNote = 'Sin órdenes reales habilitadas'; }
  $('ov-market-state').textContent = statePill; $('ov-headline').textContent = headline; $('ov-description').textContent = description; $('ov-visual-label').textContent = visualLabel; $('ov-visual-note').textContent = visualNote; $('ov-cfg-version').textContent = `Config v${ver}`; $('ov-visual-code').textContent = 'ILUSTRATIVO · NO ES COTIZACIÓN';
  $('ov-hero').classList.toggle('is-real', liveActive); $('ov-hero').classList.toggle('is-active', demoActive || btActive || liveActive);
  $('ov-asset').textContent = cfg.symbol || '—'; $('ov-signal-tf').textContent = cfg.chartTf || '—'; $('ov-htf').textContent = cfg.htfTf || '—'; $('ov-risk-top').textContent = cfg.riesgoPct != null ? `${cfg.riesgoPct} %` : '—';
  $('ov-strategy-sub').textContent = `${cfg.symbol || '—'} · ${cfg.chartTf || '—'} → ${cfg.htfTf || '—'} · v${ver}`; $('ov-strategy-risk').textContent = cfg.riesgoPct != null ? `${cfg.riesgoPct} %` : '—'; $('ov-strategy-lev').textContent = cfg.apal != null ? `${cfg.apal}x` : '—'; const rr = cfg.rr != null ? Number(cfg.rr) : null, minRR = cfg.minRR != null ? Number(cfg.minRR) : null; $('ov-strategy-tp').textContent = rr == null ? '—' : minRR != null && minRR !== rr ? `${minRR}R–${rr}R` : `${rr}R`; $('ov-strategy-hold').textContent = Number(cfg.maxHoras) === 0 ? 'Sin límite' : (cfg.maxHoras != null ? `${cfg.maxHoras} h` : '—'); $('ov-strategy-confirm').textContent = cfg.soloChoch ? 'Solo CHoCH' : 'CHoCH o BOS';
  const okxBal = Number(d.account?.summary?.wallet_balance), liveBal = Number(l.account?.summary?.wallet_balance), binanceLiveBal = Number(n.account?.summary?.wallet_balance), testBal = Number(t.account?.summary?.wallet_balance), realBal = Number(b.account?.summary?.wallet_balance);
  const cards = [
    { goto:'okx', venue:'okx-demo', tone:'demo', logo:'okx', kicker:'OKX · DEMO', title:'OKX - Demo', status: d.connected ? (d.phase_label || 'Conectada') : 'Sin conectar', sub: d.connected ? `Saldo ficticio ${fmtUsdt(okxBal)} USDT · ${d.risk?.losing_trades_today ?? 0}/${d.risk?.max_losing_trades_per_day ?? '—'} pérdidas/día · tope ${fmtUsdt(d.risk?.daily_loss_limit_pct ?? 5)} %` : 'Conecta tu cuenta OKX - Demo para operar con dinero ficticio.', action:'Abrir OKX - Demo →' },
    { goto:'okx', venue:'okx-real', tone:'real', logo:'okx', kicker:'OKX · CUENTA REAL', title:'OKX - Cuenta Real', status: l.connected ? (l.phase_label || 'Conectada') : 'No conectada', sub: l.connected ? `Saldo real ${fmtUsdt(liveBal)} USDT · riesgo real habilitado solo al armar` : 'Fondea tu cuenta y conecta una API real con trading cuando lo decidas.', action:'Abrir OKX - Cuenta Real →' },
    { goto:'testnet', venue:'binance-bt', tone:'bt', logo:'binance', kicker:'BINANCE · TESTNET', title:'Binance - Testnet', status: t.connected ? (t.phase_label || 'Conectada') : 'Sin conectar', sub: t.connected ? `Saldo Testnet ${fmtUsdt(testBal)} USDT · dinero ficticio` : 'Opera en Binance - Testnet con dinero ficticio y órdenes de prueba.', action:'Abrir Binance - Testnet →' },
    { goto:'testnet', venue:'binance-real', tone:'real', logo:'binance', kicker:'BINANCE · CUENTA REAL', title:'Binance - Cuenta Real', status: n.connected ? (n.phase_label || 'Conectada') : 'No conectada', sub: n.connected ? `Saldo real ${fmtUsdt(binanceLiveBal)} USDT · riesgo real habilitado solo al armar` : 'Fondea tu cuenta de Futuros y conecta una API real con trading cuando lo decidas.', action:'Abrir Binance - Cuenta Real →' },
  ];
  const host = $('ov-accounts');
  const cardSignature = cards.map((x) => `${x.venue}:${x.goto}:${x.tone}:${x.logo}`).join('|');
  // Los SSE llegan cada pocos segundos. Reconstruir estos botones en cada
  // evento hacía perder el foco del teclado y el hover; solo se recrean si
  // cambia su estructura y el texto se actualiza en los nodos existentes.
  if (host.dataset.cards !== cardSignature || host.children.length !== cards.length) {
    host.innerHTML = cards.map((x) => `<button type="button" class="ov-venue ${x.tone}" data-goto="${x.goto}" data-venue="${x.venue}"><div class="ov-venue-top"><span class="ov-logo ${x.logo}">${ovLogoSvg(x.logo)}</span><span class="ov-venue-state">${escapeHtml(x.status)}</span></div><span class="ov-venue-kicker">${x.kicker}</span><strong>${x.title}</strong><p>${escapeHtml(x.sub)}</p><span class="ov-venue-link">${x.action}</span></button>`).join('');
    host.dataset.cards = cardSignature;
  }
  const setCardText = (card, selector, value) => {
    const node = card.querySelector(selector), text = String(value ?? '');
    if (node.textContent !== text) node.textContent = text;
  };
  cards.forEach((x, index) => {
    const card = host.children[index];
    setCardText(card, '.ov-venue-state', x.status);
    setCardText(card, '.ov-venue-kicker', x.kicker);
    setCardText(card, 'strong', x.title);
    setCardText(card, 'p', x.sub);
    setCardText(card, '.ov-venue-link', x.action);
  });
  if (okxRealActive && binanceRealActive) { $('btn-mode-top').classList.add('testnet-active'); $('sidebar-mode-label').textContent = '2 CUENTAS REALES'; }
  else if (binanceRealActive) { $('btn-mode-top').classList.add('testnet-active'); $('sidebar-mode-label').textContent = 'BINANCE · REAL'; }
  else if (okxRealActive) { $('btn-mode-top').classList.add('testnet-active'); $('sidebar-mode-label').textContent = 'OKX · REAL'; }
  else if (demoActive) { $('btn-mode-top').classList.add('testnet-active'); $('sidebar-mode-label').textContent = 'OKX · DEMO'; }
  else if (btActive) { $('btn-mode-top').classList.add('testnet-active'); $('sidebar-mode-label').textContent = 'BINANCE · BT'; }
  else { $('btn-mode-top').classList.remove('testnet-active'); $('sidebar-mode-label').textContent = 'MULTICUENTA'; }
  if (window.DesDiChart && window.DesDiChart.syncPosition) window.DesDiChart.syncPosition();
}
/* ------------------------------------------------ BINANCE USDⓈ-M · CUENTA REAL */
function binanceLiveFormError(message = '') { const el = $('bnbl-connect-error'); el.hidden = !message; el.textContent = message; }
function renderBinanceLive() {
  const d = state.binanceLive; if (!d) return;
  $('bnbl-loading').hidden = true; const connected = !!d.connected, p = d.position;
  $('bnbl-disconnected').hidden = connected; $('bnbl-dashboard').hidden = !connected;
  $('bnbl-phase-pill').className = 'testnet-phase ' + (d.blocked_reason ? 'pill-blocked' : connected ? 'pill-connected' : '');
  $('bnbl-phase-label').textContent = d.phase_label || (connected ? 'Binance - Cuenta Real conectado' : 'Sin conectar');
  if (!connected) return;
  const acct = d.account || {}, s = acct.summary || {}, risk = d.risk || {};
  $('bnbl-key-hint').textContent = d.api_key_hint || '—'; $('bnbl-verified-at').textContent = fmtTime(d.verified_at); $('bnbl-fetched-at').textContent = acct.fetched_at ? `Leído ${fmtTime(acct.fetched_at)}` : 'Sin lectura';
  $('bnbl-wallet').textContent = fmtUsdt(s.wallet_balance); $('bnbl-available').textContent = fmtUsdt(s.available_balance); $('bnbl-unrealized').textContent = signed(s.unrealized_pnl); setTone($('bnbl-unrealized'), s.unrealized_pnl); $('bnbl-margin').textContent = fmtUsdt(s.margin_balance);
  $('bnbl-acct-type').textContent = acct.account_type || '—'; $('bnbl-pos-mode').textContent = acct.position_mode || '—'; $('bnbl-open-orders').textContent = String(acct.open_orders_count ?? 0);
  const blocked = d.blocked_reason || (acct.position_mode && acct.position_mode !== 'ONE_WAY' ? 'hedge_mode' : '');
  $('bnbl-blocked').hidden = !blocked; if (blocked) $('bnbl-blocked-text').textContent = `${blocked} — ${blocked === 'hedge_mode' ? 'Cambia la cuenta real de Binance a modo de posición unilateral (One-way) antes de armar.' : 'Revisa el registro y tu cuenta real de Binance. No se abrirán entradas hasta reconciliar.'}`;
  const tag = $('bnbl-bot-state'); if (blocked) { tag.textContent = 'BLOQUEADO'; tag.className = 'tn-mode-tag blocked'; } else if (p) { tag.textContent = 'EN POSICIÓN REAL'; tag.className = 'tn-mode-tag position'; } else if (d.enabled) { tag.textContent = 'ARMADO · DINERO REAL'; tag.className = 'tn-mode-tag armed'; } else { tag.textContent = 'DETENIDO'; tag.className = 'tn-mode-tag'; }
  $('bnbl-control-copy').textContent = blocked ? 'Las entradas reales están bloqueadas. Revisa la causa y pulsa Reconciliar; no fuerces una orden sin protección confirmada.' : d.enabled ? (p ? 'Bot real armado con una posición abierta: solo gestiona su SL, TP y cierre por tiempo.' : 'Bot real ARMADO: buscará señales en velas cerradas nuevas de Binance y podrá enviar órdenes reales a mercado con SL y TP protectores.') : p ? 'Entradas nuevas detenidas. La posición real abierta sigue gestionándose con sus protecciones.' : 'Bot real detenido. Puedes revisar tu saldo y límites antes de armarlo. Al reiniciar, las entradas nuevas se desarman.';
  const busy = state.binanceLiveBusy || false;
  $('btn-bnbl-start').disabled = busy || d.enabled || !!blocked || !!p; $('btn-bnbl-stop').disabled = busy || !d.enabled; $('btn-bnbl-close').disabled = busy || !p; $('btn-bnbl-refresh').disabled = busy; $('btn-bnbl-reconcile').disabled = busy; $('btn-bnbl-disconnect').disabled = busy || d.enabled || !!p;
  if (document.activeElement !== $('bnbl-daily-loss')) $('bnbl-daily-loss').value = String(risk.daily_loss_limit ?? 5); if (document.activeElement !== $('bnbl-max-trades')) $('bnbl-max-trades').value = String(risk.max_trades_per_day ?? 3);
  $('bnbl-risk-summary').textContent = `Hoy (${APP_TZ_LABEL}): ${risk.trades_today || 0} de ${risk.max_trades_per_day} operaciones reales · PnL neto local estimado ${signed(Number(risk.realized_pnl_today || 0))} USDT · límite de pérdida ${risk.daily_loss_limit} USDT reales${risk.loss_limit_reached ? ' · LÍMITE ALCANZADO' : risk.trade_limit_reached ? ' · MÁXIMO ALCANZADO' : ''}.`;
  $('bnbl-position-empty').hidden = !!p; $('bnbl-position-detail').hidden = !p; $('bnbl-pos-status').textContent = p ? 'POSICIÓN REAL ABIERTA' : 'SIN POSICIÓN';
  if (p) {
    const sideEl = $('bnbl-pos-side'); sideEl.textContent = p.side_label; sideEl.className = `trade-side ${Number(p.side) > 0 ? 'long' : 'short'}`;
    const baseAsset = String(p.symbol || '').replace(/USDT$/, '');
    $('bnbl-pos-inst').textContent = p.symbol || '—'; $('bnbl-pos-qty').textContent = `${fmtQty(p.quantity)} ${baseAsset}`; $('bnbl-pos-lev').textContent = `${p.leverage || '—'}x · ${p.margin_mode === 'cross' ? 'CRUZADO' : (p.margin_mode || '—')}`;
    $('bnbl-pos-entry').textContent = fmtPrice(p.entry_price); $('bnbl-pos-stop').textContent = fmtPrice(p.stop_price); $('bnbl-pos-take').textContent = fmtPrice(p.take_price); $('bnbl-pos-notional').textContent = fmtUsdt(p.notional);
    $('bnbl-pos-opened').textContent = p.opened_at_iso ? fmtTime(p.opened_at) : '—'; $('bnbl-pos-config').textContent = `v${p.config_version}`; $('bnbl-pos-entry-order').textContent = p.entry_order_id || '—'; $('bnbl-pos-stop-order').textContent = p.stop_order_id || '—'; $('bnbl-pos-take-order').textContent = p.take_order_id || '—';
  }
  const trades = d.trades || []; $('bnbl-trades-count').textContent = String(trades.length); $('bnbl-trades-empty').hidden = trades.length > 0;
  $('bnbl-trades-body').innerHTML = trades.map((t) => `<tr><td><strong>${escapeHtml(t.symbol)}</strong></td><td><span class="trade-side ${Number(t.side) > 0 ? 'long' : 'short'}">${escapeHtml(t.side_label)}</span></td><td>${fmtQty(t.qty)}</td><td>${fmtPrice(t.entry_price)}</td><td>${fmtPrice(t.exit_price)}</td><td>${escapeHtml(t.reason)}</td><td class="${t.pnl > 0 ? 'pos' : t.pnl < 0 ? 'neg' : ''}">${signed(t.pnl)} USDT</td><td>${signed(t.r_multiple)}</td></tr>`).join('');
  renderLogs(d.logs || [], $('bnbl-logs'));
  if (state.schema) renderOverview();
}
async function loadBinanceLiveStatus(showErrors = false) {
  if (!state.schema || state.binanceLiveLoading) return; state.binanceLiveLoading = true;
  try { state.binanceLive = await api('/api/binance-live'); $('bnbl-loading').hidden = true; renderBinanceLive(); }
  catch (error) { if (showErrors) { $('bnbl-loading').hidden = false; $('bnbl-loading').textContent = `No se pudo leer Binance - Cuenta Real: ${error.message}`; if (error.status !== 401) toast(error.message, 'error'); } }
  finally { state.binanceLiveLoading = false; }
}
async function binanceLiveAction(path, method = 'POST', body = undefined) { state.binanceLive = await api(path, { method, body }); renderBinanceLive(); return state.binanceLive; }
async function binanceLiveRun(fn, okMessage) { if (state.binanceLiveBusy) return; state.binanceLiveBusy = true; renderBinanceLive(); try { await fn(); toast(okMessage, 'success'); } catch (error) { toast(error.message, 'error'); } finally { state.binanceLiveBusy = false; renderBinanceLive(); } }
async function submitBinanceLiveConnection(event) {
  event.preventDefault(); if (state.binanceLiveBusy) return; binanceLiveFormError('');
  const key = $('bnbl-api-key').value.trim(), secret = $('bnbl-api-secret').value.trim();
  if (key.length < 8 || secret.length < 8) { binanceLiveFormError('Revisa API Key y API Secret reales de Binance: parecen incompletos.'); return; }
  if (!$('bnbl-connect-consent').checked) { binanceLiveFormError('Debes confirmar que usarás una API de tu cuenta real de Binance con dinero real.'); return; }
  state.binanceLiveBusy = true; $('bnbl-connect-label').textContent = 'Validando permisos reales en Binance…'; $('bnbl-connect-submit').disabled = true;
  try { state.binanceLive = await api('/api/binance-live/connect', { method: 'POST', body: { api_key: key, api_secret: secret } }); $('bnbl-api-key').value = ''; $('bnbl-api-secret').value = ''; $('bnbl-connect-consent').checked = false; for (const id of ['bnbl-api-key', 'bnbl-api-secret']) $(id).type = 'password'; renderBinanceLive(); toast('Cuenta real Binance conectada. El bot sigue DETENIDO hasta que lo armes con confirmación.', 'success'); }
  catch (error) { binanceLiveFormError(error.message); toast(error.message, 'error'); }
  finally { state.binanceLiveBusy = false; $('bnbl-connect-submit').disabled = false; $('bnbl-connect-label').textContent = 'Validar y conectar cuenta real'; renderBinanceLive(); }
}
async function binanceLiveStart() {
  if (state.binanceLiveBusy || !state.binanceLive?.connected) return;
  const ok = await askConfirm({ eyebrow: 'DINERO REAL · BINANCE USDⓈ-M', title: '¿Armar el bot en BINANCE con DINERO REAL?', message: 'A partir de ahora DesDiBot podrá enviar órdenes a mercado a tu cuenta real de Futuros Binance usando las señales y el riesgo configurados en Parámetros. Puedes perder dinero real. El bot no puede retirar fondos. Al reiniciar el proceso las entradas nuevas se desarmarán.', confirmLabel: 'Sí, operar en Binance real' });
  if (!ok) return; state.binanceLiveBusy = true; renderBinanceLive();
  try { state.binanceLive = await api('/api/binance-live/start', { method: 'POST', body: { confirm_real: true } }); toast('BOT REAL BINANCE ARMADO. Órdenes con dinero real habilitadas; el bot espera una señal nueva.', 'success'); }
  catch (error) { toast(error.message, 'error'); } finally { state.binanceLiveBusy = false; renderBinanceLive(); }
}
function binanceLiveStop() { return binanceLiveRun(() => binanceLiveAction('/api/binance-live/stop'), 'Entradas reales Binance detenidas. La posición abierta conserva sus protecciones.'); }
function binanceLiveRefresh() { return binanceLiveRun(() => binanceLiveAction('/api/binance-live/refresh'), 'Saldo y posiciones reales de Binance actualizados.'); }
function binanceLiveReconcile() { return binanceLiveRun(() => binanceLiveAction('/api/binance-live/reconcile'), 'Reconciliación Binance - Cuenta Real completada sin órdenes nuevas.'); }
async function binanceLiveClose() {
  if (state.binanceLiveBusy || !state.binanceLive?.position) return;
  const ok = await askConfirm({ eyebrow: 'DINERO REAL · CIERRE A MERCADO', title: '¿Cerrar toda la posición real en Binance?', message: 'Se cancelarán las protecciones y se enviará una orden reduceOnly a mercado a Binance real. El cierre puede tener deslizamiento y comisiones. Esta acción no puede deshacerse.', confirmLabel: 'Sí, cerrar en Binance real' }); if (!ok) return;
  await binanceLiveRun(() => binanceLiveAction('/api/binance-live/close-all', 'POST', { confirm: true }), 'Orden de cierre real en Binance enviada y confirmada según Binance.');
}
async function binanceLiveDisconnect() {
  if (state.binanceLiveBusy) return; const ok = await askConfirm({ eyebrow: 'CUENTA REAL BINANCE', title: '¿Desconectar credenciales reales de Binance?', message: 'Solo se eliminarán las credenciales guardadas para ejecución real de Binance en DesDiBot. No se cancelan órdenes ni se cierra ninguna posición en Binance. Detén las entradas y cierra primero cualquier posición.', confirmLabel: 'Desconectar credenciales reales' }); if (!ok) return;
  await binanceLiveRun(() => binanceLiveAction('/api/binance-live', 'DELETE'), 'Credenciales reales de Binance eliminadas de DesDiBot.');
}
async function saveBinanceLiveRisk(event) {
  event.preventDefault(); if (state.binanceLiveBusy) return;
  const daily = Number($('bnbl-daily-loss').value), max = Number($('bnbl-max-trades').value);
  await binanceLiveRun(() => binanceLiveAction('/api/binance-live/settings', 'PATCH', { daily_loss_limit: daily, max_trades_per_day: max }), 'Límites de dinero real de Binance guardados.');
}
function initBinanceLiveUi() { $('bnbl-connect-form').addEventListener('submit', submitBinanceLiveConnection); $('btn-bnbl-refresh').addEventListener('click', binanceLiveRefresh); $('btn-bnbl-start').addEventListener('click', binanceLiveStart); $('btn-bnbl-stop').addEventListener('click', binanceLiveStop); $('btn-bnbl-close').addEventListener('click', binanceLiveClose); $('btn-bnbl-reconcile').addEventListener('click', binanceLiveReconcile); $('btn-bnbl-disconnect').addEventListener('click', binanceLiveDisconnect); $('bnbl-risk-form').addEventListener('submit', saveBinanceLiveRisk); }

/* ------------------------------------------------ mi cuenta y usuarios */
function setSessionUser(status) {
  state.user = {
    username: status.username,
    role: status.role || 'user',
    must_change_password: !!status.must_change_password,
    password_managed_by_env: !!status.password_managed_by_env,
  };
}

function resetSecretFields(ids) {
  for (const id of ids) {
    const input = $(id); if (!input) continue;
    input.value = ''; input.type = 'password';
    const button = document.querySelector(`.password-eye[data-password-target="${id}"]`);
    if (button) {
      const label = button.dataset.passwordLabel || 'Mostrar contraseña';
      button.setAttribute('aria-pressed', 'false'); button.title = label; button.setAttribute('aria-label', label);
    }
  }
}

function setFormError(id, message = '') {
  const node = $(id); if (!node) return;
  node.textContent = message; node.hidden = !message;
}

function passwordProblem(password, confirmation = null) {
  if (!password || password.length < 8) return 'La contraseña debe tener al menos 8 caracteres.';
  if (password.length > 128) return 'La contraseña no puede superar 128 caracteres.';
  if (!/\p{L}/u.test(password) || !/\p{Nd}/u.test(password)) return 'Usa al menos una letra y un número.';
  if (confirmation !== null && password !== confirmation) return 'Las contraseñas no coinciden.';
  return '';
}

function renderSessionUser() {
  const user = state.user; if (!user) return;
  const isAdmin = user.role === 'admin';
  $('sidebar-avatar').textContent = user.username.slice(0, 1).toUpperCase();
  $('sidebar-username').textContent = user.username;
  $('btn-account-label').textContent = isAdmin ? 'Administración de usuarios' : 'Mi cuenta';
  const accountTitle = isAdmin ? 'Abrir administración de usuarios y seguridad de la cuenta' : 'Abrir mi cuenta y cambiar mi contraseña';
  $('btn-account').title = accountTitle;
  $('btn-account').setAttribute('aria-label', `${accountTitle} (${user.username})`);
  $('pm-account-eyebrow').textContent = isAdmin ? 'ADMINISTRACIÓN' : 'MI CUENTA';
  $('pm-account-label').textContent = isAdmin ? 'Administración de usuarios' : 'Seguridad de mi cuenta';
  $('access-avatar').textContent = user.username.slice(0, 1).toUpperCase();
  $('access-username').textContent = `@${user.username}`;
  $('access-role-pill').textContent = isAdmin ? 'ADMIN' : 'USUARIO';
  $('access-role-pill').classList.toggle('user', !isAdmin);
  $('access-foot-copy').textContent = `Sesión iniciada como @${user.username}.`;
  const envManaged = isAdmin && user.password_managed_by_env;
  $('access-env-note').hidden = !envManaged;
  $('access-env-note').textContent = envManaged
    ? 'En la nube, la contraseña de admin se sincroniza desde la variable DESDIBOT_ADMIN_PASSWORD al reiniciar. Cambia esa variable si quieres que el cambio sea permanente en Railway.'
    : '';
}

function resetAccessForms() {
  $('password-form').reset(); $('user-create-form').reset(); $('user-reset-form').reset();
  resetSecretFields(['pw-current', 'pw-new', 'pw-confirm', 'reset-user-password', 'reset-user-confirmation', 'new-user-password', 'new-user-confirmation']);
  setFormError('password-error'); setFormError('user-create-error'); setFormError('user-reset-error');
  state.resetUserId = null;
  $('user-reset-panel').hidden = true;
  $('user-create-details').open = false;
  $('password-submit').disabled = false; $('user-create-submit').disabled = false; $('user-reset-submit').disabled = false;
}

function openAccessDialog({ forced = false } = {}) {
  if (!state.user) return;
  state.accessForced = !!forced;
  resetAccessForms();
  $('access-title').textContent = forced ? 'Un último paso' : 'Mi cuenta';
  $('access-eyebrow').textContent = forced ? 'PROTEGE TU CUENTA' : (state.user.role === 'admin' ? 'CUENTA Y ADMINISTRACIÓN' : 'MI CUENTA');
  $('access-copy').textContent = forced
    ? 'El administrador creó tu acceso con una contraseña temporal. Elige una nueva antes de entrar a tu espacio de trabajo.'
    : (state.user.role === 'admin'
      ? 'Protege tu acceso y administra las cuentas con permiso en este DesDiBot.'
      : 'Protege tu acceso y actualiza tu contraseña.');
  $('password-section-title').textContent = forced ? 'Elige tu nueva contraseña' : 'Cambiar mi contraseña';
  $('password-section-copy').textContent = forced ? 'Al guardarla entrarás a tu espacio de trabajo; el resto del panel sigue bloqueado hasta entonces.' : 'Se cerrarán tus otras sesiones; esta seguirá activa.';
  $('password-submit-label').textContent = forced ? 'Guardar y entrar' : 'Guardar nueva contraseña';
  $('access-close').hidden = forced;
  $('access-logout').hidden = false;
  renderSessionUser();
  const canManage = state.user.role === 'admin' && !forced;
  $('users-section').hidden = !canManage;
  $('push-section').hidden = !!forced;
  const dialog = $('access-dialog');
  if (!dialog.open) dialog.showModal();
  if (!forced) refreshPushStatus();
  if (canManage) {
    loadUsers();
    // En móvil el administrador entra normalmente a gestionar cuentas: se
    // lleva la vista a esa sección, salvo que aún toque permitir los avisos.
    if (window.innerWidth <= 560) {
      const pushPending = pushSupported() && Notification.permission === 'default';
      window.setTimeout(() => { if (dialog.open) $(pushPending ? 'push-section' : 'users-section').scrollIntoView({ block: 'start' }); }, 180);
    }
  }
  if (forced) window.setTimeout(() => { if (dialog.open) $('pw-current').focus(); }, 70);
}

function closeAccessDialog(force = false) {
  const dialog = $('access-dialog'); if (!dialog) return;
  if (state.accessForced && !force) return;
  if (dialog.open) dialog.close();
  if (!state.accessForced || force) { state.accessForced = false; resetAccessForms(); }
}

function closeResetPanel() {
  state.resetUserId = null;
  $('user-reset-panel').hidden = true;
  $('user-reset-form').reset();
  resetSecretFields(['reset-user-password', 'reset-user-confirmation']);
  setFormError('user-reset-error');
}

async function loadUsers() {
  if (!state.user || state.user.role !== 'admin') return;
  try {
    const data = await api('/api/users');
    state.users = data.users || [];
    renderUsers();
  } catch (error) {
    $('users-list').innerHTML = `<p class="form-hint">${escapeHtml(error.message)}</p>`;
  }
}

function renderUsers() {
  const list = state.users || [];
  $('users-count').textContent = String(list.length);
  if (!list.length) { $('users-list').innerHTML = '<p class="form-hint">No hay usuarios para mostrar.</p>'; return; }
  $('users-list').innerHTML = list.map((user) => {
    const isSelf = user.username === state.user.username;
    const isAdmin = user.role === 'admin';
    const active = !!user.is_active;
    const created = user.created_at ? fmtTime(user.created_at) : '—';
    const lastLogin = user.last_login_at ? fmtTime(user.last_login_at) : 'Nunca';
    const sessions = Number(user.active_sessions) || 0;
    const sessionText = `${sessions} ${sessions === 1 ? 'sesión activa' : 'sesiones activas'}`;
    const pending = user.must_change_password ? ' · clave temporal pendiente' : '';
    const initial = escapeHtml(user.username.slice(0, 1).toUpperCase());
    const actions = isSelf ? '' : `
      <button type="button" class="user-action" data-user-action="reset" data-user-id="${user.id}" title="Asignar una contraseña temporal a ${escapeHtml(user.username)}">Restablecer clave</button>
      <button type="button" class="user-action ${active ? 'danger' : 'activate'}" data-user-action="toggle" data-user-id="${user.id}" data-user-active="${active ? '0' : '1'}">${active ? 'Desactivar' : 'Activar'}</button>`;
    return `<div class="user-row ${isSelf ? 'is-current' : ''} ${active ? '' : 'is-inactive'}" data-user-id="${user.id}">
      <span class="user-avatar small" aria-hidden="true">${initial}</span>
      <div class="user-row-main">
        <div class="user-row-title"><strong>${escapeHtml(user.username)}</strong><span class="role-pill ${isAdmin ? '' : 'user'}">${isAdmin ? 'ADMIN' : 'USUARIO'}</span>${isSelf ? '<span class="you-pill">TÚ</span>' : ''}${active ? '' : '<span class="role-pill user">INACTIVA</span>'}</div>
        <small class="user-row-meta">Creada ${created} · Último acceso ${lastLogin} · ${sessionText}${pending}</small>
      </div>
      <div class="user-row-actions">
        <select class="user-role-select" data-user-role="${user.id}" aria-label="Rol de ${escapeHtml(user.username)}" ${isSelf ? 'disabled' : ''}>
          <option value="user" ${isAdmin ? '' : 'selected'}>Usuario</option><option value="admin" ${isAdmin ? 'selected' : ''}>Administrador</option>
        </select>
        ${actions}
      </div>
    </div>`;
  }).join('');
}

async function loadUsersAfterChange() { await loadUsers(); }

async function patchUserAccess(id, changes, successMessage) {
  try {
    await api(`/api/users/${id}`, { method: 'PATCH', body: changes });
    toast(successMessage, 'success');
  } catch (error) {
    toast(error.message, 'error');
  }
  await loadUsersAfterChange();
}

async function onUsersListClick(event) {
  const button = event.target.closest('[data-user-action]'); if (!button) return;
  const id = Number(button.dataset.userId);
  const user = state.users.find((item) => item.id === id); if (!user) return;
  if (button.dataset.userAction === 'reset') {
    state.resetUserId = id;
    $('user-reset-name').textContent = `@${user.username}`;
    $('user-reset-form').reset(); resetSecretFields(['reset-user-password', 'reset-user-confirmation']); setFormError('user-reset-error');
    $('user-reset-panel').hidden = false;
    $('user-reset-panel').scrollIntoView({ block: 'nearest' });
    window.setTimeout(() => $('reset-user-password').focus(), 40);
    return;
  }
  if (button.dataset.userAction === 'toggle') {
    const activate = button.dataset.userActive === '1';
    if (!activate) {
      const ok = await askConfirm({
        eyebrow: 'ACCESO DE USUARIO', title: `¿Desactivar a @${user.username}?`,
        message: 'No podrá iniciar sesión y se cerrarán sus sesiones. Su espacio y su historial se conservan; sus bots y posiciones actuales seguirán gestionándose para no dejarlos sin protección. Podrás reactivarla después.',
        confirmLabel: 'Sí, desactivar',
      });
      if (!ok) return;
    }
    await patchUserAccess(id, { active: activate }, activate ? `Cuenta @${user.username} reactivada.` : `Cuenta @${user.username} desactivada y sesiones revocadas.`);
  }
}

async function onUsersListChange(event) {
  const select = event.target.closest('[data-user-role]'); if (!select) return;
  const id = Number(select.dataset.userRole);
  const user = state.users.find((item) => item.id === id); if (!user) return;
  const role = select.value;
  if (role === user.role) return;
  if (user.username === state.user.username) { await loadUsers(); return; }
  if (role === 'user') {
    const ok = await askConfirm({
      eyebrow: 'ROL DE ADMINISTRADOR', title: `¿Quitar administrador a @${user.username}?`,
      message: 'Dejará de poder crear usuarios, cambiar roles o restablecer contraseñas. Su espacio, su configuración y sus operaciones no se modifican.',
      confirmLabel: 'Sí, quitar rol',
    });
    if (!ok) { await loadUsers(); return; }
  }
  await patchUserAccess(id, { role }, role === 'admin' ? `@${user.username} ahora es administrador.` : `@${user.username} ahora es usuario.`);
}

async function submitUserCreate(event) {
  event.preventDefault();
  const username = $('new-user-username').value.trim().toLowerCase();
  const password = $('new-user-password').value.trim();
  const confirmation = $('new-user-confirmation').value.trim();
  setFormError('user-create-error');
  if (!USERNAME_RE.test(username)) {
    setFormError('user-create-error', 'El usuario debe tener entre 3 y 32 caracteres: letras minúsculas, números, punto, guion o guion bajo; empieza y termina con letra o número.');
    $('new-user-username').focus(); return;
  }
  const problem = passwordProblem(password, confirmation);
  if (problem) { setFormError('user-create-error', problem); return; }
  $('user-create-submit').disabled = true;
  try {
    const data = await api('/api/users', { method: 'POST', body: { username, password, confirmation, role: $('new-user-role').value } });
    resetAccessForms();
    toast(`Usuario @${data.user.username} creado. Debe cambiar su contraseña temporal al entrar.`, 'success');
    await loadUsers();
  } catch (error) {
    setFormError('user-create-error', error.message);
  } finally {
    $('user-create-submit').disabled = false;
  }
}

async function submitUserReset(event) {
  event.preventDefault();
  const id = state.resetUserId; if (!id) return;
  const user = state.users.find((item) => item.id === id);
  const password = $('reset-user-password').value.trim();
  const confirmation = $('reset-user-confirmation').value.trim();
  setFormError('user-reset-error');
  const problem = passwordProblem(password, confirmation);
  if (problem) { setFormError('user-reset-error', problem); return; }
  $('user-reset-submit').disabled = true;
  try {
    await api(`/api/users/${id}/reset-password`, { method: 'POST', body: { password, confirmation } });
    closeResetPanel();
    toast(`Contraseña temporal guardada para @${user ? user.username : 'el usuario'}. Sus sesiones se cerraron; deberá cambiarla al entrar.`, 'success');
    await loadUsers();
  } catch (error) {
    setFormError('user-reset-error', error.message);
  } finally {
    $('user-reset-submit').disabled = false;
  }
}

async function submitPasswordChange(event) {
  event.preventDefault();
  if (!state.user) return;
  const forced = state.accessForced;
  const current = $('pw-current').value.trim();
  const password = $('pw-new').value.trim();
  const confirmation = $('pw-confirm').value.trim();
  setFormError('password-error');
  if (!current) { setFormError('password-error', 'Escribe tu contraseña actual.'); $('pw-current').focus(); return; }
  const problem = passwordProblem(password, confirmation);
  if (problem) { setFormError('password-error', problem); return; }
  if (password === current) { setFormError('password-error', 'La nueva contraseña debe ser distinta de la actual.'); return; }
  $('password-submit').disabled = true;
  $('password-submit-label').textContent = 'Guardando…';
  try {
    await api('/api/auth/change-password', { method: 'POST', body: { current_password: current, new_password: password, confirmation } });
    if (forced) {
      try { sessionStorage.setItem('desdibot_flash', 'Contraseña actualizada. Ya estás dentro de tu espacio.'); } catch (_) { /* almacenamiento no disponible */ }
      window.location.reload();
      return;
    }
    state.user.must_change_password = false;
    resetAccessForms();
    toast('Contraseña actualizada. Tus otras sesiones se cerraron; esta sigue activa.', 'success');
  } catch (error) {
    setFormError('password-error', error.message);
  } finally {
    $('password-submit').disabled = false;
    $('password-submit-label').textContent = forced ? 'Guardar y entrar' : 'Guardar nueva contraseña';
  }
}
