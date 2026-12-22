/* DesDiBot — gráfico de velas local: indicadores y dibujos sin servicios externos. */
(function () {
  'use strict';
  const $id = (id) => document.getElementById(id);
  const APP_TIMEZONE = 'America/Caracas';
  const nf2 = new Intl.NumberFormat('es-ES', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const nfPrice = (value) => {
    const n = Number(value);
    if (!Number.isFinite(n)) return '—';
    const dec = Math.abs(n) >= 1000 ? 2 : Math.abs(n) >= 1 ? 4 : 6;
    return new Intl.NumberFormat('es-ES', { minimumFractionDigits: 2, maximumFractionDigits: dec }).format(n);
  };
  const MINI_PANES = ['rsi', 'macd', 'stoch', 'atr'];
  const INDICATOR_NAMES = ['volume', 'ema20', 'ema50', 'ema200', 'sma200', 'bollinger', 'keltner', 'vwap', 'rsi', 'macd', 'stoch', 'atr'];
  const TOOL_POINTS = { cursor: 0, horizontal: 1, vertical: 1, trend: 2, ray: 2, rect: 2, fib: 2, measure: 2, channel: 3, position: 2 };
  function caracasTick(time, tickType) {
    const date = new Date(Number(time) * 1000); if (!Number.isFinite(date.getTime())) return '';
    const locale = document.documentElement.lang === 'en' ? 'en-US' : 'es-VE';
    try {
      const opts = { timeZone: APP_TIMEZONE };
      if (tickType === 0) opts.year = 'numeric';
      else if (tickType === 1) opts.month = 'short';
      else if (tickType === 2) opts.day = 'numeric';
      else { opts.hour = '2-digit'; opts.minute = '2-digit'; opts.hourCycle = 'h23'; }
      return new Intl.DateTimeFormat(locale, opts).format(date).replace('.', '');
    } catch (_) { return ''; }
  }
  function caracasChartTime(time) {
    const date = new Date(Number(time) * 1000); if (!Number.isFinite(date.getTime())) return '';
    return new Intl.DateTimeFormat(document.documentElement.lang === 'en' ? 'en-US' : 'es-VE', { timeZone: APP_TIMEZONE, timeZoneName: 'shortOffset', day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23' }).format(date);
  }
  const DB = {
    initialized: false, chart: null, candle: null, volume: null, candles: [],
    symbol: 'BTCUSDT', timeframe: '15m', hasData: false, seq: 0,
    tool: 'cursor', pending: [], pointer: null, drawings: [], redo: [],
    overlays: [], mini: { rsi: null, macd: null, stoch: null, atr: null }, indicatorSeq: 0,
    timer: null, countdownTimer: null, clockOffset: 0, resizeObserver: null, indicators: new Set(['volume', 'ema20', 'ema50']), showTrades: true,
    positionSig: null, feedProvider: null, pendingPositionFocus: false, tradeSig: null, tradeInputSig: null, tradeFocusDone: false, historyTrades: [], historyUnmapped: 0, activeTradeKey: null, railSig: null, detailSig: null,
  };
  const IND_KEY = 'desdibot_chart_indicators_v1';
  const TRADES_KEY = 'desdibot_chart_trades_v1';
  const PREF_KEY = 'desdibot_chart_preferences_v1';
  const DRAW_PREFIX = 'desdibot_chart_drawings_v1';
  const TF_MS = { '1m': 60_000, '5m': 300_000, '15m': 900_000, '1h': 3_600_000, '4h': 14_400_000, '1d': 86_400_000 };
  const FIB_LEVELS = [0, 0.236, 0.382, 0.5, 0.618, 0.786, 1];
  const CHART_PALETTES = {
    dark: {
      text: '#829f94', grid: 'rgba(28, 55, 46, .38)', crosshair: 'rgba(109, 173, 154, .5)', labelBg: '#1a3b32', border: '#193229',
      up: '#35d6a4', down: '#ff7f8d', volumeUp: 'rgba(53,214,164,.36)', volumeDown: 'rgba(255,127,141,.34)',
      colors: { ema20: '#f7c85a', ema50: '#7ec8f4', ema200: '#f38fd0', sma200: '#bc9cf7', boll: '#69d8ce', bollMid: 'rgba(105,216,206,.45)', keltner: '#4dc6d9', keltnerMid: 'rgba(77,198,217,.38)', vwap: '#ffa363', rsi: '#c991ff', macd: '#6b9ff8', signal: '#ffb36b', stochK: '#f7c85a', stochD: '#7ec8f4', atr: '#ffad70' },
      draws: { trend: '#66efd1', horizontal: '#f5c45b', vertical: '#f59bd1', ray: '#8bd7c0', rect: '#66efd1', fib: '#79c9f2', measure: '#f0d083', channel: '#a9a6f5', position: '#f7c85a' },
      fib: ['#7f9d93', '#73c9d3', '#76b9e8', '#a5a6f5', '#c997df', '#e5a0b2', '#d9b878'], fibLink: 'rgba(121,201,242,.28)', rectFill: 'rgba(102,239,209,.10)',
      rsiHigh: 'rgba(255,127,141,.34)', rsiLow: 'rgba(53,214,164,.32)', macdPos: 'rgba(53,214,164,.55)', macdNeg: 'rgba(255,127,141,.5)',
      measureUp: '#35d6a4', measureDown: '#ff7f8d', shapeLabelBg: '#1b3328', measureBg: '#10231d',
    },
    light: {
      text: '#557468', grid: 'rgba(31, 87, 70, .12)', crosshair: 'rgba(15, 105, 86, .46)', labelBg: '#125c4d', border: '#c7dcd2',
      up: '#079476', down: '#cf4258', volumeUp: 'rgba(7,148,118,.31)', volumeDown: 'rgba(207,66,88,.28)',
      colors: { ema20: '#a56800', ema50: '#1d6fa7', ema200: '#a63c8a', sma200: '#6a49a8', boll: '#008d87', bollMid: 'rgba(0,141,135,.42)', keltner: '#007b92', keltnerMid: 'rgba(0,123,146,.38)', vwap: '#b85a11', rsi: '#7844aa', macd: '#2362b8', signal: '#a2510a', stochK: '#9b6003', stochD: '#1d6fa7', atr: '#a65313' },
      draws: { trend: '#087f6c', horizontal: '#9b6003', vertical: '#a63c8a', ray: '#087f6c', rect: '#087f6c', fib: '#1e6f9f', measure: '#8a5b06', channel: '#6650b5', position: '#9b6003' },
      fib: ['#5f7c72', '#137d8d', '#1d6fa7', '#6650b5', '#8f4aab', '#b24f68', '#946710'], fibLink: 'rgba(30,111,159,.38)', rectFill: 'rgba(8,127,108,.085)',
      rsiHigh: 'rgba(190,56,77,.45)', rsiLow: 'rgba(8,127,108,.42)', macdPos: 'rgba(7,148,118,.55)', macdNeg: 'rgba(195,62,82,.46)',
      measureUp: '#087f6c', measureDown: '#c33e52', shapeLabelBg: '#f8fcfa', measureBg: '#f8fcfa',
    },
  };
  let COLORS = CHART_PALETTES.dark.colors, DRAW_COLORS = CHART_PALETTES.dark.draws, FIB_COLORS = CHART_PALETTES.dark.fib;
  function palette() { return CHART_PALETTES[document.documentElement.dataset.theme === 'light' ? 'light' : 'dark']; }
  function usePalette() { const p = palette(); COLORS = p.colors; DRAW_COLORS = p.draws; FIB_COLORS = p.fib; return p; }
  usePalette();

  // Indicadores, preferencias y dibujos son preferencias del navegador, pero
  // se separan por usuario para que dos cuentas en el mismo equipo no se mezclen.
  let userScope = '';
  function scopedKey(key) { return userScope ? `desdibot:${userScope}:${key}` : key; }
  function storageGet(key) { try { return JSON.parse(localStorage.getItem(scopedKey(key))); } catch (_) { return null; } }
  function storageSet(key, value) { try { localStorage.setItem(scopedKey(key), JSON.stringify(value)); } catch (_) { /* modo privado sin storage */ } }
  function setUser(username) {
    const next = String(username || '').trim().toLowerCase().replace(/[^a-z0-9._-]/g, '').slice(0, 32);
    if (!next || next === userScope) return;
    userScope = next;
    // El admin existente tenía claves sin ámbito; se conservan al migrarlas.
    if (next === 'admin') {
      try {
        const legacy = [];
        for (let i = 0; i < localStorage.length; i += 1) {
          const key = localStorage.key(i);
          if (key && key.startsWith('desdibot_chart_')) legacy.push(key);
        }
        for (const key of legacy) {
          const target = scopedKey(key);
          if (localStorage.getItem(target) === null) localStorage.setItem(target, localStorage.getItem(key));
        }
      } catch (_) { /* almacenamiento no disponible */ }
    }
  }
  function drawingKey() { return `${DRAW_PREFIX}:${DB.symbol}:${DB.timeframe}`; }
  function fmtCompact(value) {
    const n = Number(value);
    if (!Number.isFinite(n)) return '—';
    if (Math.abs(n) >= 1e9) return `${nf2.format(n / 1e9)} B`;
    if (Math.abs(n) >= 1e6) return `${nf2.format(n / 1e6)} M`;
    if (Math.abs(n) >= 1e3) return `${nf2.format(n / 1e3)} K`;
    return nf2.format(n);
  }

  function indicatorsFromStorage() {
    const saved = storageGet(IND_KEY);
    if (Array.isArray(saved)) DB.indicators = new Set(saved.filter((name) => INDICATOR_NAMES.includes(name)));
    const trades = storageGet(TRADES_KEY);
    if (typeof trades === 'boolean') DB.showTrades = trades;
  }
  function syncIndicatorInputs() { for (const input of document.querySelectorAll('[data-indicator]')) input.checked = DB.indicators.has(input.dataset.indicator); const trades = $id('chart-trade-markers'); if (trades) trades.checked = DB.showTrades; }
  function loadDrawings() { const saved = storageGet(drawingKey()); DB.drawings = Array.isArray(saved) ? saved.filter((item) => item && DRAW_COLORS[item.type] && Array.isArray(item.points)) : []; DB.redo = []; }
  function saveDrawings() { storageSet(drawingKey(), DB.drawings); }

  function setMessage(message, error = false) {
    const overlay = $id('chart-overlay'); if (!overlay) return;
    $id('chart-message').textContent = message || '';
    overlay.classList.toggle('error', error); overlay.hidden = !message;
  }

  function init() {
    if (DB.initialized) { resume(); refresh(); return; }
    if (!window.LWCharts || !$id('price-chart')) { setMessage('No se pudo cargar el módulo local del gráfico.', true); return; }
    indicatorsFromStorage(); syncIndicatorInputs();
    const symbolSelect = $id('chart-symbol');
    const topSymbol = $id('top-symbol') && $id('top-symbol').textContent;
    const preferred = storageGet(PREF_KEY) || {};
    const savedSymbol = preferred.symbol && [...symbolSelect.options].some((opt) => opt.value === preferred.symbol) ? preferred.symbol : null;
    const savedTf = ['1m', '5m', '15m', '1h', '4h', '1d'].includes(preferred.timeframe) ? preferred.timeframe : null;
    if (symbolSelect && [...symbolSelect.options].some((opt) => opt.value === topSymbol)) symbolSelect.value = savedSymbol || topSymbol;
    DB.symbol = symbolSelect ? symbolSelect.value : 'BTCUSDT';
    if (savedTf) DB.timeframe = savedTf;
    for (const button of document.querySelectorAll('[data-chart-tf]')) button.classList.toggle('active', button.dataset.chartTf === DB.timeframe);
    createChart();
    loadDrawings();
    bindChartEvents();
    DB.initialized = true;
    $id('chart-title-symbol').textContent = DB.symbol;
    $id('chart-legend-symbol').textContent = `${DB.symbol} · ${DB.timeframe}`;
    refresh();
    resume();
  }

  function pause() {
    if (DB.timer) { window.clearInterval(DB.timer); DB.timer = null; }
    if (DB.countdownTimer) { window.clearInterval(DB.countdownTimer); DB.countdownTimer = null; }
  }

  function resume() {
    if (!DB.initialized || !DB.chart) return;
    if (!DB.timer) DB.timer = window.setInterval(() => refresh(), 3000);
    if (!DB.countdownTimer) { tickCandleCountdown(); DB.countdownTimer = window.setInterval(tickCandleCountdown, 250); }
  }

  function chartBaseOptions(width, height, mini = false) {
    const L = window.LWCharts;
    const P = palette();
    return {
      width, height,
      layout: {
        background: { type: L.ColorType.Solid, color: 'transparent' }, textColor: P.text,
        fontFamily: '"Segoe UI", system-ui, sans-serif', fontSize: mini ? 9 : 10.5, attributionLogo: false,
      },
      grid: { vertLines: { color: P.grid }, horzLines: { color: P.grid } },
      crosshair: {
        mode: L.CrosshairMode.Normal,
        vertLine: { color: P.crosshair, width: 1, style: L.LineStyle.Dashed, labelBackgroundColor: P.labelBg },
        horzLine: { color: P.crosshair, width: 1, style: L.LineStyle.Dashed, labelBackgroundColor: P.labelBg },
      },
      rightPriceScale: { borderColor: P.border, borderVisible: true, scaleMargins: mini ? { top: 0.12, bottom: 0.1 } : { top: 0.07, bottom: 0.23 } },
      timeScale: {
        borderColor: P.border, borderVisible: !mini, visible: !mini, timeVisible: !mini, secondsVisible: false,
        rightOffset: mini ? 0 : 5, barSpacing: mini ? 4 : 7, minBarSpacing: 1.5,
        tickMarkFormatter: caracasTick,
      },
      localization: { locale: document.documentElement.lang === 'en' ? 'en-US' : 'es-VE', priceFormatter: (price) => nfPrice(price), timeFormatter: caracasChartTime },
      handleScroll: { mouseWheel: !mini, pressedMouseMove: !mini, horzTouchDrag: !mini, vertTouchDrag: !mini },
      handleScale: { axisPressedMouseMove: !mini, mouseWheel: !mini, pinch: !mini },
    };
  }

  function createChart() {
    const L = window.LWCharts;
    const P = usePalette();
    const host = $id('price-chart');
    const chart = L.createChart(host, chartBaseOptions(host.clientWidth || 800, host.clientHeight || 480, false));
    DB.chart = chart;
    DB.candle = chart.addSeries(L.CandlestickSeries, {
      upColor: P.up, downColor: P.down, borderVisible: false, wickUpColor: P.up, wickDownColor: P.down,
      priceLineVisible: true, priceLineColor: P.up, priceLineWidth: 1, priceLineStyle: L.LineStyle.Dotted,
      lastValueVisible: false, priceFormat: { type: 'price', precision: 2, minMove: 0.01 },
    });
    DB.volume = chart.addSeries(L.HistogramSeries, { priceScaleId: 'volume', priceFormat: { type: 'volume' }, priceLineVisible: false, lastValueVisible: false });
    chart.priceScale('volume').applyOptions({ scaleMargins: { top: 0.82, bottom: 0 }, visible: false });

    chart.subscribeCrosshairMove((param) => {
      if (!param || !param.time || !param.point) { updateReadout(DB.candles[DB.candles.length - 1]); return; }
      const bar = DB.candles.find((item) => item.time === param.time);
      if (bar) updateReadout(bar);
    });
    chart.timeScale().subscribeVisibleLogicalRangeChange((range) => {
      scheduleDraw();
      scheduleTradeRailPosition();
      if (!range) return;
      for (const key of MINI_PANES) {
        const mini = DB.mini[key];
        if (mini && mini.chart) { try { mini.chart.timeScale().setVisibleLogicalRange(range); } catch (_) { /* mini chart aún sin datos */ } }
      }
    });
    DB.resizeObserver = new ResizeObserver(() => resizeCharts());
    DB.resizeObserver.observe(host);
  }

  function resizeCharts() {
    if (!DB.chart) return;
    const host = $id('price-chart');
    if (host.clientWidth && host.clientHeight) DB.chart.applyOptions({ width: host.clientWidth, height: host.clientHeight });
    for (const key of MINI_PANES) {
      const mini = DB.mini[key]; if (!mini || !mini.chart) continue;
      const h = $id(`${key}-chart`); if (h && h.clientWidth) mini.chart.applyOptions({ width: h.clientWidth, height: h.clientHeight });
    }
    scheduleDraw();
    scheduleTradeRailPosition();
    positionPriceCountdown();
  }

  function updateReadout(bar) {
    if (!bar) return;
    $id('chart-o').textContent = nfPrice(bar.open); $id('chart-h').textContent = nfPrice(bar.high);
    $id('chart-l').textContent = nfPrice(bar.low); $id('chart-c').textContent = nfPrice(bar.close);
    const change = bar.open ? (bar.close - bar.open) / bar.open * 100 : 0;
    const changeEl = $id('chart-change'); changeEl.textContent = `${change > 0 ? '+' : ''}${nf2.format(change)} %`;
    changeEl.className = change > 0 ? 'pos' : change < 0 ? 'neg' : '';
    const cEl = $id('chart-c'); cEl.className = change > 0 ? 'pos' : change < 0 ? 'neg' : '';
    $id('chart-v').textContent = fmtCompact(bar.volume);
    $id('chart-live-price').textContent = nfPrice(DB.candles[DB.candles.length - 1]?.close);
  }

  function formatCountdown(remainingMs) {
    const total = Math.max(0, Math.ceil(Number(remainingMs || 0) / 1000)), hours = Math.floor(total / 3600), minutes = Math.floor((total % 3600) / 60), seconds = total % 60;
    return [hours, minutes, seconds].map((part) => String(part).padStart(2, '0')).join(':');
  }
  function positionPriceCountdown() {
    const box = $id('candle-countdown'), host = $id('price-chart');
    if (!box || !host || !DB.chart || !DB.candle) return;
    const last = DB.candles[DB.candles.length - 1];
    if (!DB.hasData || !last) { box.hidden = true; return; }
    let y = null; try { y = DB.candle.priceToCoordinate(last.close); } catch (_) { y = null; }
    if (y === null || !Number.isFinite(y) || y < 0 || y > host.clientHeight) { box.hidden = true; return; }
    box.hidden = false;
    const height = box.offsetHeight || 30;
    const top = Math.max(2, Math.min(y - height / 2, host.clientHeight - height - 2));
    box.style.top = `${Math.round(top)}px`;
  }
  function tickCandleCountdown() {
    const output = $id('candle-countdown-time'); if (!output) return;
    const last = DB.candles[DB.candles.length - 1], duration = TF_MS[DB.timeframe];
    if (!DB.hasData || !last || !duration) { if (output.textContent !== '--:--:--') output.textContent = '--:--:--'; const box = $id('candle-countdown'); if (box) box.hidden = true; const price = $id('chart-countdown-price'); if (price) price.textContent = '—'; return; }
    const remaining = Math.min(duration, last.time * 1000 + duration - (Date.now() + (DB.clockOffset || 0)));
    const text = formatCountdown(remaining);
    if (output.textContent !== text) output.textContent = text;
    const box = $id('candle-countdown'); if (box) box.dataset.urgent = String(remaining <= 60_000);
    if (box) {
      const direction = last.close >= last.open ? 'up' : 'down';
      if (box.dataset.direction !== direction) { box.dataset.direction = direction; const P = palette(); DB.candle.applyOptions({ priceLineColor: direction === 'up' ? P.up : P.down }); }
    }
    const price = $id('chart-countdown-price'), priceText = nfPrice(last.close);
    if (price && price.textContent !== priceText) price.textContent = priceText;
    positionPriceCountdown();
  }

  async function refresh(force = false) {
    if (!DB.initialized || !DB.chart) return;
    if (!$id('auth-screen').hidden) return;
    if ($id('view-dashboard').hidden || document.hidden) return;
    if (!force && Date.now() - (DB.lastRequest || 0) < 1200) return;
    DB.lastRequest = Date.now(); const seq = ++DB.seq;
    try {
      const positionEntries = activeChartPositions();
      const feedProvider = positionEntries.length ? positionEntries[0].provider : null;
      DB.feedProvider = feedProvider;
      const providerParam = feedProvider ? `&provider=${encodeURIComponent(feedProvider)}` : '';
      const data = await api(`/api/chart/candles?symbol=${encodeURIComponent(DB.symbol)}&interval=${encodeURIComponent(DB.timeframe)}&limit=420${providerParam}`);
      if (seq !== DB.seq || data.symbol !== DB.symbol || data.interval !== DB.timeframe) return;
      DB.candles = data.candles || [];
      if (!DB.candles.length) throw new Error('No hay velas disponibles.');
      const receivedAt = Date.now(); DB.clockOffset = Number(data.fetched_at || receivedAt) - receivedAt;
      DB.candle.setData(DB.candles.map((c) => ({ time: c.time, open: c.open, high: c.high, low: c.low, close: c.close })));
      const wasEmpty = !DB.hasData; DB.hasData = true;
      if (wasEmpty) { DB.chart.timeScale().fitContent(); DB.chart.timeScale().scrollToRealTime(); }
      $id('chart-legend-symbol').textContent = `${DB.symbol} · ${DB.timeframe}`;
      $id('chart-source').textContent = `${data.source} · actualizado ${new Date(data.fetched_at).toLocaleTimeString('es-VE', { timeZone: APP_TIMEZONE, timeZoneName: 'shortOffset', hourCycle: 'h23' })}`;
      setMessage('');
      renderIndicators();
      updateReadout(DB.candles[DB.candles.length - 1]);
      tickCandleCountdown();
      if (DB.pendingPositionFocus && positionEntries.length) {
        try {
          const last = DB.candles.length - 1, maxBars = window.innerWidth < 700 ? 82 : 132;
          let idx = DB.candles.findIndex((c) => c.time >= chartPositionTime(positionEntries[0].pos));
          if (idx < 0 || last - idx > maxBars - 18) idx = last - (maxBars - 18);
          const from = Math.max(0, Math.min(idx - 16, last - maxBars + 1));
          DB.chart.timeScale().setVisibleLogicalRange({ from: from - 0.5, to: last + 9 });
        } catch (_) { /* el gráfico conserva su rango visible */ }
        DB.pendingPositionFocus = false;
      }
      updatePositionBanner(activeChartPositions());
      scheduleDraw();
    } catch (error) {
      if (seq !== DB.seq) return;
      if (error.status === 401) return;
      setMessage(`No se pudo actualizar el gráfico: ${error.message}`, true);
      if (DB.candles.length === 0) $id('chart-source').textContent = 'Sin datos del gráfico · reintentando automáticamente';
    }
  }

  // Cálculos de indicadores. Se muestran valores estándar y no alteran al bot.
  function sma(values, period) {
    const out = new Array(values.length).fill(null); let sum = 0;
    for (let i = 0; i < values.length; i += 1) {
      sum += values[i]; if (i >= period) sum -= values[i - period];
      if (i >= period - 1) out[i] = sum / period;
    }
    return out;
  }
  function ema(values, period) {
    const out = new Array(values.length).fill(null);
    if (values.length < period) return out;
    let prev = values.slice(0, period).reduce((a, b) => a + b, 0) / period; out[period - 1] = prev;
    const k = 2 / (period + 1);
    for (let i = period; i < values.length; i += 1) { prev = values[i] * k + prev * (1 - k); out[i] = prev; }
    return out;
  }
  function bollinger(values, period = 20, mult = 2) {
    const mid = sma(values, period), upper = new Array(values.length).fill(null), lower = new Array(values.length).fill(null);
    for (let i = period - 1; i < values.length; i += 1) {
      let variance = 0; for (let j = i - period + 1; j <= i; j += 1) variance += (values[j] - mid[i]) ** 2;
      const sd = Math.sqrt(variance / period); upper[i] = mid[i] + mult * sd; lower[i] = mid[i] - mult * sd;
    }
    return { upper, mid, lower };
  }
  function rsi(values, period = 14) {
    const out = new Array(values.length).fill(null); if (values.length <= period) return out;
    let gain = 0, loss = 0;
    for (let i = 1; i <= period; i += 1) { const d = values[i] - values[i - 1]; if (d >= 0) gain += d; else loss -= d; }
    let avgGain = gain / period, avgLoss = loss / period;
    out[period] = avgLoss === 0 ? 100 : 100 - 100 / (1 + avgGain / avgLoss);
    for (let i = period + 1; i < values.length; i += 1) {
      const d = values[i] - values[i - 1]; avgGain = (avgGain * (period - 1) + Math.max(d, 0)) / period; avgLoss = (avgLoss * (period - 1) + Math.max(-d, 0)) / period;
      out[i] = avgLoss === 0 ? 100 : 100 - 100 / (1 + avgGain / avgLoss);
    }
    return out;
  }
  function macd(values) {
    const fast = ema(values, 12), slow = ema(values, 26), line = new Array(values.length).fill(null);
    for (let i = 0; i < values.length; i += 1) if (fast[i] !== null && slow[i] !== null) line[i] = fast[i] - slow[i];
    const compact = line.filter((v) => v !== null), signalCompact = ema(compact, 9);
    const signal = new Array(values.length).fill(null), hist = new Array(values.length).fill(null);
    let j = 0;
    for (let i = 0; i < values.length; i += 1) {
      if (line[i] === null) continue;
      signal[i] = signalCompact[j]; if (signal[i] !== null) hist[i] = line[i] - signal[i]; j += 1;
    }
    return { line, signal, hist };
  }
  function vwap(candles) {
    const out = new Array(candles.length).fill(null); let pv = 0, volume = 0, day = '';
    for (let i = 0; i < candles.length; i += 1) {
      const c = candles[i], d = new Date(c.time * 1000).toISOString().slice(0, 10);
      if (d !== day) { day = d; pv = 0; volume = 0; }
      const typical = (c.high + c.low + c.close) / 3; pv += typical * c.volume; volume += c.volume;
      out[i] = volume > 0 ? pv / volume : null;
    }
    return out;
  }
  function atrValues(candles, period = 14) {
    const out = new Array(candles.length).fill(null); if (candles.length < period) return out;
    const tr = candles.map((c, i) => i === 0 ? c.high - c.low : Math.max(c.high - c.low, Math.abs(c.high - candles[i - 1].close), Math.abs(c.low - candles[i - 1].close)));
    let value = tr.slice(0, period).reduce((a, b) => a + b, 0) / period; out[period - 1] = value;
    for (let i = period; i < candles.length; i += 1) { value = (value * (period - 1) + tr[i]) / period; out[i] = value; }
    return out;
  }
  function keltner(candles, period = 20, mult = 2) {
    const mid = ema(candles.map((c) => c.close), period), atr = atrValues(candles, period);
    const upper = new Array(candles.length).fill(null), lower = new Array(candles.length).fill(null);
    for (let i = 0; i < candles.length; i += 1) if (mid[i] !== null && atr[i] !== null) { upper[i] = mid[i] + mult * atr[i]; lower[i] = mid[i] - mult * atr[i]; }
    return { upper, mid, lower };
  }
  function stochastic(candles, kPeriod = 14, dPeriod = 3) {
    const n = candles.length, rawK = []; if (n < kPeriod + dPeriod * 2) return { k: new Array(n).fill(null), d: new Array(n).fill(null) };
    for (let i = kPeriod - 1; i < n; i += 1) {
      let hh = -Infinity, ll = Infinity;
      for (let j = i - kPeriod + 1; j <= i; j += 1) { hh = Math.max(hh, candles[j].high); ll = Math.min(ll, candles[j].low); }
      rawK.push(hh === ll ? 50 : (candles[i].close - ll) / (hh - ll) * 100);
    }
    const smoothK = sma(rawK, dPeriod), dCompact = sma(smoothK.filter((v) => v !== null), dPeriod);
    const k = new Array(n).fill(null), d = new Array(n).fill(null); let q = 0;
    for (let j = 0; j < smoothK.length; j += 1) {
      const idx = kPeriod - 1 + j; if (smoothK[j] === null) continue;
      k[idx] = smoothK[j]; if (dCompact[q] !== undefined && dCompact[q] !== null) d[idx] = dCompact[q]; q += 1;
    }
    return { k, d };
  }
  function lineData(values) { return DB.candles.map((c, i) => values[i] === null || values[i] === undefined || !Number.isFinite(values[i]) ? { time: c.time } : { time: c.time, value: values[i] }); }

  function addOverlay(color, values, options = {}) {
    const L = window.LWCharts;
    const series = DB.chart.addSeries(L.LineSeries, {
      color, lineWidth: options.lineWidth || 1.5, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false,
      lineStyle: options.dashed ? L.LineStyle.Dashed : L.LineStyle.Solid,
    }, 0);
    series.setData(lineData(values)); DB.overlays.push(series); return series;
  }

  function destroyMini(key) {
    const mini = DB.mini[key]; if (mini) { try { mini.chart.remove(); } catch (_) { /* ya destruido */ } DB.mini[key] = null; }
    $id(`${key}-pane`).hidden = true;
  }
  function ensureMini(key) {
    const L = window.LWCharts; const pane = $id(`${key}-pane`), host = $id(`${key}-chart`); pane.hidden = false;
    if (DB.mini[key]) return DB.mini[key];
    const P = palette();
    const chart = L.createChart(host, chartBaseOptions(host.clientWidth || 700, host.clientHeight || 122, true));
    let series, extra;
    if (key === 'rsi') {
      series = chart.addSeries(L.LineSeries, { color: COLORS.rsi, lineWidth: 1.8, priceLineVisible: false, lastValueVisible: true, crosshairMarkerVisible: false });
      for (const level of [70, 30]) series.createPriceLine({ price: level, color: level === 70 ? P.rsiHigh : P.rsiLow, lineWidth: 1, lineStyle: L.LineStyle.Dashed, axisLabelVisible: false, title: '' });
    } else if (key === 'macd') {
      series = chart.addSeries(L.HistogramSeries, { priceLineVisible: false, lastValueVisible: false, base: 0 });
      extra = [chart.addSeries(L.LineSeries, { color: COLORS.macd, lineWidth: 1.5, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false }), chart.addSeries(L.LineSeries, { color: COLORS.signal, lineWidth: 1.4, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false })];
    } else if (key === 'stoch') {
      series = chart.addSeries(L.LineSeries, { color: COLORS.stochK, lineWidth: 1.8, priceLineVisible: false, lastValueVisible: true, crosshairMarkerVisible: false });
      extra = [chart.addSeries(L.LineSeries, { color: COLORS.stochD, lineWidth: 1.5, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false })];
      for (const level of [80, 20]) series.createPriceLine({ price: level, color: level === 80 ? P.rsiHigh : P.rsiLow, lineWidth: 1, lineStyle: L.LineStyle.Dashed, axisLabelVisible: false, title: '' });
    } else {
      series = chart.addSeries(L.LineSeries, { color: COLORS.atr, lineWidth: 1.7, priceLineVisible: false, lastValueVisible: true, crosshairMarkerVisible: false });
    }
    chart.timeScale().applyOptions({ rightOffset: 0 });
    const mainRange = DB.chart.timeScale().getVisibleLogicalRange();
    if (mainRange) { try { chart.timeScale().setVisibleLogicalRange(mainRange); } catch (_) { /* sin datos aún */ } }
    DB.mini[key] = { chart, series, extra: extra || [], host };
    return DB.mini[key];
  }

  function renderIndicators() {
    if (!DB.chart || !DB.candles.length) return;
    const P = usePalette();
    for (const series of DB.overlays) { try { DB.chart.removeSeries(series); } catch (_) { /* serie ya eliminada */ } }
    DB.overlays = [];
    const on = DB.indicators, closes = DB.candles.map((c) => c.close);
    const volumeData = on.has('volume') ? DB.candles.map((c) => ({ time: c.time, value: c.volume, color: c.close >= c.open ? P.volumeUp : P.volumeDown })) : [];
    DB.volume.setData(volumeData);
    if (on.has('ema20')) addOverlay(COLORS.ema20, ema(closes, 20), { lineWidth: 1.8 });
    if (on.has('ema50')) addOverlay(COLORS.ema50, ema(closes, 50), { lineWidth: 1.8 });
    if (on.has('ema200')) addOverlay(COLORS.ema200, ema(closes, 200), { lineWidth: 1.7 });
    if (on.has('sma200')) addOverlay(COLORS.sma200, sma(closes, 200), { lineWidth: 1.6 });
    if (on.has('vwap')) addOverlay(COLORS.vwap, vwap(DB.candles), { lineWidth: 1.6, dashed: true });
    if (on.has('bollinger')) {
      const b = bollinger(closes, 20, 2);
      addOverlay(COLORS.boll, b.upper, { lineWidth: 1.2 }); addOverlay(COLORS.bollMid, b.mid, { lineWidth: 1, dashed: true }); addOverlay(COLORS.boll, b.lower, { lineWidth: 1.2 });
    }
    if (on.has('keltner')) {
      const k = keltner(DB.candles, 20, 2);
      addOverlay(COLORS.keltner, k.upper, { lineWidth: 1.2 }); addOverlay(COLORS.keltnerMid, k.mid, { lineWidth: 1, dashed: true }); addOverlay(COLORS.keltner, k.lower, { lineWidth: 1.2 });
    }
    const countEl = $id('indicator-count'); if (countEl) countEl.textContent = String(on.size);
    if (on.has('rsi')) {
      const mini = ensureMini('rsi'), values = rsi(closes, 14);
      mini.series.setData(lineData(values));
      const last = values[values.length - 1]; $id('rsi-last').textContent = last === null ? '—' : nf2.format(last);
    } else destroyMini('rsi');
    if (on.has('macd')) {
      const mini = ensureMini('macd'), values = macd(closes);
      mini.series.setData(DB.candles.map((c, i) => values.hist[i] === null ? { time: c.time } : { time: c.time, value: values.hist[i], color: values.hist[i] >= 0 ? P.macdPos : P.macdNeg }));
      mini.extra[0].setData(lineData(values.line)); mini.extra[1].setData(lineData(values.signal));
      const lastLine = values.line[values.line.length - 1], lastSignal = values.signal[values.signal.length - 1];
      $id('macd-last').textContent = lastLine === null || lastSignal === null ? '—' : `MACD ${nf2.format(lastLine)} · Señal ${nf2.format(lastSignal)}`;
    } else destroyMini('macd');
    if (on.has('stoch')) {
      const mini = ensureMini('stoch'), values = stochastic(DB.candles, 14, 3);
      mini.series.setData(lineData(values.k)); mini.extra[0].setData(lineData(values.d));
      const lastK = values.k[values.k.length - 1], lastD = values.d[values.d.length - 1];
      $id('stoch-last').textContent = lastK === null || lastD === null ? '—' : `%K ${nf2.format(lastK)} · %D ${nf2.format(lastD)}`;
    } else destroyMini('stoch');
    if (on.has('atr')) {
      const mini = ensureMini('atr'), values = atrValues(DB.candles, 14);
      mini.series.setData(lineData(values)); const last = values[values.length - 1]; $id('atr-last').textContent = last === null ? '—' : nfPrice(last);
    } else destroyMini('atr');
    renderTradeMarkers();
  }

  /* ------------------------------------------------ historial de operaciones fuera de las velas */
  function closedChartTrades() {
    if (typeof state === 'undefined' || !state || !DB.symbol) return [];
    const defs = [
      { source: 'okxLive', venue: 'OKX Real', short: 'OKX REAL' }, { source: 'binanceLive', venue: 'Binance Real', short: 'BINANCE REAL' },
      { source: 'okx', venue: 'OKX Demo', short: 'OKX DEMO' }, { source: 'testnet', venue: 'Binance BT', short: 'BINANCE BT' },
    ];
    const out = [];
    for (const def of defs) {
      const bucket = state[def.source], rows = bucket && Array.isArray(bucket.trades) ? bucket.trades : [];
      for (let i = 0; i < rows.length; i += 1) {
        const t = rows[i] || {}, ts = Number(t.entry_ts || 0); if (!(ts > 0) || chartPositionSymbol(t) !== DB.symbol) continue;
        out.push({ ...def, trade: t, ts, key: `${def.source}:${t.id ?? i}:${ts}` });
      }
    }
    return out.sort((a, b) => a.ts - b.ts);
  }
  function chartTradeIndex(tsMs) {
    const entry = tsMs > 1e11 ? tsMs / 1000 : tsMs; let lo = 0, hi = DB.candles.length - 1, found = -1;
    while (lo <= hi) { const mid = (lo + hi) >> 1; if (DB.candles[mid].time <= entry) { found = mid; lo = mid + 1; } else hi = mid - 1; }
    return found >= 0 ? found : -1;
  }
  function updateChartHistoryUi() {
    const jump = $id('btn-chart-jump'), note = $id('chart-history-note');
    const mapped = DB.showTrades ? DB.historyTrades.length : 0, english = document.documentElement.lang === 'en';
    if (jump) {
      jump.hidden = !mapped;
      if (mapped) {
        $id('chart-jump-count').textContent = String(mapped);
        jump.setAttribute('aria-label', english ? (mapped === 1 ? 'Go to the closed trade on the chart' : `Go to the ${mapped} closed trades on the chart`) : (mapped === 1 ? 'Ir a la operación cerrada en el gráfico' : `Ir a las ${mapped} operaciones cerradas en el gráfico`));
      }
    }
    if (note) {
      const unmapped = DB.showTrades ? DB.historyUnmapped : 0;
      note.hidden = !unmapped;
      note.textContent = unmapped ? (english
        ? `${unmapped} historical ${unmapped === 1 ? 'trade is' : 'trades are'} outside the candle range loaded for ${DB.timeframe}. Try a higher timeframe to ${unmapped === 1 ? 'see it' : 'see them'} on the chart.`
        : `${unmapped} ${unmapped === 1 ? 'operación histórica queda' : 'operaciones históricas quedan'} fuera del rango de velas cargado para ${DB.timeframe}. Prueba una temporalidad mayor para verla${unmapped === 1 ? '' : 's'} en el gráfico.`) : '';
    }
  }
  function focusLatestTrade(item) {
    if (!DB.chart || !item || !DB.candles.length) return;
    const last = DB.candles.length - 1, span = Math.min(last + 1, window.innerWidth < 700 ? 42 : 78);
    let start = Math.max(0, Math.min(item.index - Math.floor(span * 0.3), last - span + 1));
    DB.chart.timeScale().setVisibleLogicalRange({ from: start - 0.5, to: Math.min(last + 5, start + span) + 0.5 });
  }

  const tradeEsc = (value) => String(value ?? '').replace(/[&<>"']/g, (char) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#039;' }[char]));
  const tradeIsEnglish = () => document.documentElement.lang === 'en';
  function tradeSigned(value, suffix = '') {
    const n = Number(value); if (!Number.isFinite(n)) return '—';
    return `${n > 0 ? '+' : ''}${nf2.format(n)}${suffix}`;
  }
  function tradeDuration(ms) {
    const secs = Math.max(0, Math.round(Number(ms || 0) / 1000)), hours = Math.floor(secs / 3600), minutes = Math.floor((secs % 3600) / 60), seconds = secs % 60;
    if (hours >= 24) { const days = Math.floor(hours / 24); return `${days} d ${hours % 24} h ${minutes} min`; }
    const parts = []; if (hours) parts.push(`${hours} h`); if (hours || minutes) parts.push(`${minutes} min`); parts.push(`${seconds} s`);
    return parts.join(' ');
  }
  function tradeTime(ms) {
    const date = new Date(Number(ms || 0)); if (!Number.isFinite(date.getTime())) return '—';
    return new Intl.DateTimeFormat(tradeIsEnglish() ? 'en-US' : 'es-VE', { timeZone: APP_TIMEZONE, timeZoneName: 'shortOffset', day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23' }).format(date);
  }
  function tradeDetailHtml(item) {
    const t = item.trade, en = tradeIsEnglish(), long = Number(t.side) > 0, sideClass = long ? 'long' : 'short', sideLabel = en ? (long ? 'LONG' : 'SHORT') : (long ? 'LARGO' : 'CORTO');
    const pnl = Number(t.pnl), r = Number(t.r_multiple), base = String(t.symbol || '').split('-')[0] || '';
    const pnlClass = pnl > 0 ? 'pos' : pnl < 0 ? 'neg' : '';
    const quantity = new Intl.NumberFormat(en ? 'en-US' : 'es-VE', { maximumFractionDigits: 6 }).format(Number(t.qty) || 0);
    const labels = en ? { kicker: 'CLOSED TRADE DETAIL', net: 'NET RESULT', entry: 'Entry', exit: 'Exit', stop: 'Stop Loss', take: 'Take Profit', qty: 'Base quantity', duration: 'Duration', entryTime: 'Entry · Caracas (GMT-4)', exitTime: 'Exit · Caracas (GMT-4)', reason: 'Close reason', evidence: 'CHART EVIDENCE', hint: 'Opens only when you choose it.' }
      : { kicker: 'DETALLE DE LA OPERACIÓN CERRADA', net: 'RESULTADO NETO', entry: 'Entrada', exit: 'Salida', stop: 'Stop Loss', take: 'Take Profit', qty: 'Cantidad base', duration: 'Duración', entryTime: 'Entrada · Caracas (GMT-4)', exitTime: 'Salida · Caracas (GMT-4)', reason: 'Motivo de cierre', evidence: 'EVIDENCIA GRÁFICA', hint: 'Se abre solo cuando la eliges.' };
    const cell = (label, value) => `<div><dt>${label}</dt><dd>${value}</dd></div>`;
    const evidence = [];
    if (typeof t.review_url === 'string' && /^\/api\/okx(?:-live)?\/reviews\/[A-Za-z0-9_.-]+$/.test(t.review_url)) {
      const title = en ? `Close review · ${item.venue}` : `Revisión al cierre · ${item.venue}`;
      const alt = en ? 'Post-close chart review of the trade' : 'Revisión gráfica posterior al cierre de la operación';
      const eyebrow = en ? 'POST-CLOSE CAPTURE' : 'CAPTURA POSTERIOR AL CIERRE';
      evidence.push(`<a class="trade-detail-link primary okx-snapshot-open okx-review-open" href="${tradeEsc(t.review_url)}" data-snapshot-title="${tradeEsc(title)}" data-snapshot-subtitle="${tradeEsc(`${sideLabel} · ${t.symbol} · ${tradeTime(t.entry_ts)}`)}" data-snapshot-alt="${tradeEsc(alt)}" data-snapshot-eyebrow="${tradeEsc(eyebrow)}">${en ? 'Close review' : 'Revisión al cierre'}</a>`);
    }
    if (typeof t.snapshot_url === 'string' && /^\/api\/okx(?:-live)?\/snapshots\/[A-Za-z0-9_.-]+$/.test(t.snapshot_url)) {
      const title = en ? `Entry capture · ${item.venue}` : `Captura de entrada · ${item.venue}`;
      const alt = en ? 'Immutable capture at entry' : 'Captura inmutable del momento de la entrada';
      const eyebrow = en ? 'ENTRY CAPTURE · CLOSED TRADE' : 'CAPTURA DE ENTRADA · OPERACIÓN CERRADA';
      evidence.push(`<a class="trade-detail-link okx-snapshot-open okx-entry-open" href="${tradeEsc(t.snapshot_url)}" data-snapshot-title="${tradeEsc(title)}" data-snapshot-subtitle="${tradeEsc(`${sideLabel} · ${t.symbol} · ${tradeTime(t.entry_ts)}`)}" data-snapshot-alt="${tradeEsc(alt)}" data-snapshot-eyebrow="${tradeEsc(eyebrow)}">${en ? 'Entry' : 'Entrada'}</a>`);
    }
    return `<article class="trade-detail-card">
      <header class="trade-detail-head"><div class="trade-detail-title"><span class="eyebrow">${labels.kicker} · N.º ${item.number}</span><h4><span class="trade-detail-side ${sideClass}">${sideLabel}</span><span>${tradeEsc(item.venue)} · ${tradeEsc(t.symbol || '—')}</span></h4></div>
      <div class="trade-detail-result ${pnlClass}"><span>${labels.net}</span><strong>${tradeSigned(pnl, ' USDT')}</strong><b>${tradeSigned(r, ' R')}</b></div>
      <button type="button" class="trade-detail-close" data-trade-detail-close aria-label="${en ? 'Close trade details' : 'Cerrar detalle de la operación'}">×</button></header>
      <dl class="trade-detail-grid">
        ${cell(labels.entry, nfPrice(t.entry_price))}${cell(labels.exit, nfPrice(t.exit_price))}${cell(labels.stop, nfPrice(t.stop_price))}${cell(labels.take, nfPrice(t.take_price))}
        ${cell(labels.qty, `${quantity}${base ? ` ${tradeEsc(base)}` : ''}`)}${cell(labels.duration, tradeDuration(Number(t.exit_ts) - Number(t.entry_ts)))}
        ${cell(labels.entryTime, tradeTime(t.entry_ts))}${cell(labels.exitTime, tradeTime(t.exit_ts))}${cell(labels.reason, tradeEsc(t.reason || '—'))}
      </dl>
      ${evidence.length ? `<footer class="trade-detail-evidence"><span><b>${labels.evidence}</b><small>${labels.hint}</small></span><div>${evidence.join('')}</div></footer>` : ''}
    </article>`;
  }
  function syncTradeSelection() {
    const detail = $id('trade-marker-detail'); if (!detail) return;
    const item = DB.activeTradeKey ? DB.historyTrades.find((entry) => entry.key === DB.activeTradeKey) : null;
    for (const button of document.querySelectorAll('#trade-marker-track .trade-marker')) {
      const candidate = DB.historyTrades[Number(button.dataset.tradeIndex)], on = !!(item && candidate && candidate.key === item.key);
      button.classList.toggle('active', on); button.setAttribute('aria-expanded', String(on));
    }
    if (!item) { DB.activeTradeKey = null; DB.detailSig = null; detail.hidden = true; detail.innerHTML = ''; return; }
    const signature = JSON.stringify([item.key, item.venue, item.trade]);
    if (detail.hidden || signature !== DB.detailSig) { detail.innerHTML = tradeDetailHtml(item); DB.detailSig = signature; }
    detail.hidden = false;
  }
  function closeTradeDetail(restoreFocus = false) {
    const key = DB.activeTradeKey; DB.activeTradeKey = null; syncTradeSelection();
    if (restoreFocus && key) for (const button of document.querySelectorAll('#trade-marker-track .trade-marker')) { if (DB.historyTrades[Number(button.dataset.tradeIndex)]?.key === key) { button.focus({ preventScroll: true }); break; } }
  }
  function positionTradeMarkers() {
    const chart = DB.chart, host = $id('price-chart'), track = $id('trade-marker-track'); if (!chart || !host || !track) return;
    const buttons = [...track.querySelectorAll('.trade-marker')]; const lanes = [];
    for (const button of buttons) {
      const item = DB.historyTrades[Number(button.dataset.tradeIndex)]; if (!item) { button.hidden = true; continue; }
      const coordinate = Number(chart.timeScale().timeToCoordinate(item.time)); const visible = Number.isFinite(coordinate) && coordinate >= 0 && coordinate <= host.clientWidth;
      button.hidden = !visible; if (!visible) continue;
      const x = Math.max(23, Math.min(Math.max(23, track.clientWidth - 23), coordinate)), width = button.offsetWidth || 46; let lane = 0;
      while (lanes[lane] !== undefined && x - lanes[lane] < width + 7) lane += 1;
      lanes[lane] = x; button.style.left = `${x}px`; button.style.top = `${lane * 32}px`;
    }
    track.style.height = `${Math.max(29, lanes.length * 32)}px`;
  }
  let tradeRailFrame = 0;
  function scheduleTradeRailPosition() {
    if (tradeRailFrame) return; tradeRailFrame = window.requestAnimationFrame(() => { tradeRailFrame = 0; positionTradeMarkers(); });
  }
  function renderTradeMarkers() {
    const rail = $id('trade-marker-rail'), track = $id('trade-marker-track'), detail = $id('trade-marker-detail');
    if (!rail || !track || !detail) return;
    const all = closedChartTrades(), mapped = [], english = tradeIsEnglish();
    if (DB.showTrades) for (const item of all) {
      const index = chartTradeIndex(item.ts); if (index < 0) continue;
      mapped.push({ ...item, index, number: mapped.length + 1, time: DB.candles[index].time });
    }
    DB.historyTrades = mapped; DB.historyUnmapped = all.length - mapped.length; updateChartHistoryUi();
    if (!DB.showTrades) DB.activeTradeKey = null;
    rail.hidden = !DB.showTrades || mapped.length === 0;
    if (rail.hidden) { track.innerHTML = ''; track.style.height = ''; DB.railSig = null; DB.activeTradeKey = null; syncTradeSelection(); return; }
    if (DB.activeTradeKey && !mapped.some((item) => item.key === DB.activeTradeKey)) DB.activeTradeKey = null;
    const signature = JSON.stringify(mapped.map((item) => [item.key, item.index, item.time, item.venue, item.trade.side, item.trade.r_multiple, item.trade.pnl, item.trade.exit_price, item.trade.exit_ts, item.trade.reason, item.trade.review_url || '', item.trade.snapshot_url || '']));
    if (signature !== DB.railSig) {
      track.innerHTML = mapped.map((item, index) => {
        const side = Number(item.trade.side) > 0 ? 'long' : 'short', sideLabel = english ? (side === 'long' ? 'long' : 'short') : (side === 'long' ? 'largo' : 'corto');
        const aria = english ? `Trade ${item.number}: ${item.venue}, ${sideLabel}. View details.` : `Operación ${item.number}: ${item.venue}, ${sideLabel}. Ver detalle.`;
        return `<button type="button" class="trade-marker ${side}" data-trade-index="${index}" aria-controls="trade-marker-detail" aria-expanded="false" aria-label="${tradeEsc(aria)}" title="${english ? 'View details' : 'Ver detalle'}"><span class="trade-marker-number">${item.number}</span><span class="trade-marker-direction" aria-hidden="true">${side === 'long' ? '▲' : '▼'}</span></button>`;
      }).join(''); DB.railSig = signature;
    }
    syncTradeSelection(); scheduleTradeRailPosition();
    if (DB.showTrades && mapped.length && !DB.tradeFocusDone) {
      DB.tradeFocusDone = true;
      if (!activeChartPositions().length) focusLatestTrade(mapped[mapped.length - 1]);
    }
  }

  /* ------------------------------------------------ dibujos en el gráfico */
  let drawScheduled = false;
  function scheduleDraw() {
    if (drawScheduled) return; drawScheduled = true;
    window.requestAnimationFrame(() => { drawScheduled = false; redrawDrawings(); });
  }
  function toXY(point) {
    if (!point || !DB.chart || !DB.candle) return null;
    const x = DB.chart.timeScale().logicalToCoordinate(point.logical);
    const y = DB.candle.priceToCoordinate(point.price);
    if (x === null || y === null || !Number.isFinite(x) || !Number.isFinite(y)) return null;
    return { x, y };
  }
  function pointFromEvent(event) {
    const svg = $id('drawing-layer'), rect = svg.getBoundingClientRect();
    const logical = DB.chart.timeScale().coordinateToLogical(event.clientX - rect.left);
    const price = DB.candle.coordinateToPrice(event.clientY - rect.top);
    if (logical === null || price === null || !Number.isFinite(price)) return null;
    return { logical: Number(logical), price: Number(price) };
  }
  function svgLine(x1, y1, x2, y2, color, extra = '') { return `<line x1="${x1.toFixed(1)}" y1="${y1.toFixed(1)}" x2="${x2.toFixed(1)}" y2="${y2.toFixed(1)}" stroke="${color}" stroke-width="1.5" ${extra}/>`; }
  function drawShape(type, points, preview = false, meta = {}) {
    const pts = points.map(toXY); if (pts.some((p) => !p)) return '';
    const P = palette();
    const svg = $id('drawing-layer'), width = svg.clientWidth || 700, height = svg.clientHeight || 450, dash = preview ? 'stroke-dasharray="5 4"' : '';
    const color = DRAW_COLORS[type] || DRAW_COLORS.trend;
    if (type === 'horizontal') {
      const y = pts[0].y;
      return `${svgLine(0, y, width, y, color, dash)}<rect x="${width - 82}" y="${y - 19}" width="74" height="17" rx="4" fill="${P.shapeLabelBg}" opacity=".94"/><text x="${width - 14}" y="${y - 7}" text-anchor="end" fill="${color}">${nfPrice(points[0].price)}</text>`;
    }
    if (type === 'vertical') {
      const x = pts[0].x, idx = Math.max(0, Math.min(DB.candles.length - 1, Math.round(points[0].logical))), c = DB.candles[idx];
      const stamp = c ? new Date(c.time * 1000).toLocaleString('es-VE', { timeZone: APP_TIMEZONE, timeZoneName: 'shortOffset', day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }) : '';
      const lx = Math.max(4, Math.min(width - 116, x + 4));
      return `${svgLine(x, 0, x, height, color, dash)}<rect x="${lx.toFixed(1)}" y="5" width="112" height="18" rx="4" fill="${P.shapeLabelBg}" opacity=".94"/><text x="${(lx + 6).toFixed(1)}" y="18" fill="${color}">${stamp}</text>`;
    }
    if (type === 'trend') {
      const [a, b] = pts;
      return `${svgLine(a.x, a.y, b.x, b.y, color, `stroke-width="1.8" ${dash}`)}<circle cx="${a.x.toFixed(1)}" cy="${a.y.toFixed(1)}" r="2.8" fill="${color}"/><circle cx="${b.x.toFixed(1)}" cy="${b.y.toFixed(1)}" r="2.8" fill="${color}"/>`;
    }
    if (type === 'ray') {
      const [a, b] = pts, dx = b.x - a.x, dy = b.y - a.y; if (Math.abs(dx) < 0.01 && Math.abs(dy) < 0.01) return '';
      let t = Number.POSITIVE_INFINITY;
      if (dx > 0) t = Math.min(t, (width - a.x) / dx); else if (dx < 0) t = Math.min(t, (0 - a.x) / dx);
      if (dy > 0) t = Math.min(t, (height - a.y) / dy); else if (dy < 0) t = Math.min(t, (0 - a.y) / dy);
      if (!Number.isFinite(t) || t <= 0) return '';
      const ex = a.x + dx * t, ey = a.y + dy * t;
      return `${svgLine(a.x, a.y, ex, ey, color, `stroke-width="1.7" ${dash}`)}<circle cx="${a.x.toFixed(1)}" cy="${a.y.toFixed(1)}" r="2.8" fill="${color}"/><circle cx="${ex.toFixed(1)}" cy="${ey.toFixed(1)}" r="2.2" fill="${color}"/>`;
    }
    if (type === 'channel') {
      const [a, b, c] = pts; if (!c) return '';
      const dx = b.x - a.x, dy = b.y - a.y, d = { x: c.x + dx, y: c.y + dy };
      return `<polygon points="${a.x.toFixed(1)},${a.y.toFixed(1)} ${b.x.toFixed(1)},${b.y.toFixed(1)} ${d.x.toFixed(1)},${d.y.toFixed(1)} ${c.x.toFixed(1)},${c.y.toFixed(1)}" fill="${P.rectFill}" stroke="none"/><path d="M ${a.x.toFixed(1)} ${a.y.toFixed(1)} L ${b.x.toFixed(1)} ${b.y.toFixed(1)} M ${c.x.toFixed(1)} ${c.y.toFixed(1)} L ${d.x.toFixed(1)} ${d.y.toFixed(1)}" fill="none" stroke="${color}" stroke-width="1.45" ${dash}/><path d="M ${a.x.toFixed(1)} ${a.y.toFixed(1)} L ${c.x.toFixed(1)} ${c.y.toFixed(1)}" fill="none" stroke="${color}" stroke-width="1" stroke-dasharray="2 4" opacity=".5"/>` + [a, b, c, d].map((p) => `<circle cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="2.5" fill="${color}"/>`).join('');
    }
    if (type === 'rect') {
      const [a, b] = pts, x = Math.min(a.x, b.x), y = Math.min(a.y, b.y), w = Math.abs(b.x - a.x), h = Math.abs(b.y - a.y);
      return `<rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${w.toFixed(1)}" height="${h.toFixed(1)}" rx="2" fill="${P.rectFill}" stroke="${color}" stroke-width="1.3" ${dash}/>`;
    }
    if (type === 'fib') {
      const [a, b] = pts, left = Math.min(a.x, b.x), right = Math.max(a.x, b.x); let out = '';
      for (let i = 0; i < FIB_LEVELS.length; i += 1) {
        const level = FIB_LEVELS[i], price = points[1].price + (points[0].price - points[1].price) * level;
        const y = DB.candle.priceToCoordinate(price); if (y === null) continue;
        out += `${svgLine(left, y, right, y, FIB_COLORS[i], `${dash} stroke-width="1.2"`)}<text x="${(right + 5).toFixed(1)}" y="${(y - 4).toFixed(1)}" fill="${FIB_COLORS[i]}">${level.toFixed(3)} · ${nfPrice(price)}</text>`;
      }
      return `${out}${svgLine(a.x, a.y, b.x, b.y, P.fibLink, 'stroke-width="1"')}`;
    }
    if (type === 'measure') {
      const [a, b] = pts, delta = (points[1].price - points[0].price) / points[0].price * 100, bars = Math.round(points[1].logical - points[0].logical);
      const tone = delta >= 0 ? P.measureUp : P.measureDown, label = `${delta >= 0 ? '+' : ''}${nf2.format(delta)} % · ${Math.abs(bars)} velas`;
      const cx = Math.max(86, Math.min(width - 86, (a.x + b.x) / 2));
      return `${svgLine(a.x, a.y, b.x, b.y, color, `stroke-width="1.6" ${dash}`)}<circle cx="${a.x.toFixed(1)}" cy="${a.y.toFixed(1)}" r="2.8" fill="${color}"/><circle cx="${b.x.toFixed(1)}" cy="${b.y.toFixed(1)}" r="2.8" fill="${color}"/><rect x="${(cx - 76).toFixed(1)}" y="${((a.y + b.y) / 2 - 22).toFixed(1)}" width="152" height="19" rx="5" fill="${P.measureBg}" stroke="${tone}" stroke-opacity=".45"/><text x="${cx.toFixed(1)}" y="${((a.y + b.y) / 2 - 8).toFixed(1)}" text-anchor="middle" fill="${tone}">${label}</text>`;
    }
    if (type === 'position') {
      const [a, b] = pts, entry = Number(points[0].price), stop = Number(points[1].price), rr = Math.max(0.1, Number(meta.rr) || 2);
      if (!(entry > 0) || !(stop > 0) || Math.abs(entry - stop) < 1e-12) return '';
      const side = stop < entry ? 1 : -1, risk = Math.abs(entry - stop), target = entry + side * risk * rr;
      const ty = DB.candle.priceToCoordinate(target); if (ty === null || !Number.isFinite(ty)) return '';
      const ey = a.y, sy = b.y, left = Math.max(2, Math.min(a.x, width - 132)), right = Math.max(left + 80, width - 4);
      const riskTop = Math.min(ey, sy), riskH = Math.max(1, Math.abs(ey - sy)), rewardTop = Math.min(ey, ty), rewardH = Math.max(1, Math.abs(ey - ty));
      let out = `<rect x="${left.toFixed(1)}" y="${riskTop.toFixed(1)}" width="${(right - left).toFixed(1)}" height="${riskH.toFixed(1)}" rx="2" fill="${P.measureDown}" opacity=".085"/><rect x="${left.toFixed(1)}" y="${rewardTop.toFixed(1)}" width="${(right - left).toFixed(1)}" height="${rewardH.toFixed(1)}" rx="2" fill="${P.measureUp}" opacity=".07"/>`;
      out += svgLine(left, ey, right, ey, color, `stroke-width="1.45" ${dash}`) + svgLine(left, sy, right, sy, P.measureDown, `stroke-width="1.2" stroke-dasharray="5 4" ${dash}`) + svgLine(left, ty, right, ty, P.measureUp, `stroke-width="1.2" stroke-dasharray="5 4" ${dash}`);
      out += `<circle cx="${left.toFixed(1)}" cy="${ey.toFixed(1)}" r="3.4" fill="${color}" stroke="${P.measureBg}" stroke-width="1.3"/>`;
      const labelW = Math.min(202, Math.max(164, width * 0.34)), labelX = Math.max(4, width - labelW - 4);
      const labels = [
        { y: ey, color, text: `${side > 0 ? 'LARGO' : 'CORTO'} · ENT ${nfPrice(entry)}` },
        { y: sy, color: P.measureDown, text: `SL ${nfPrice(stop)}` },
        { y: ty, color: P.measureUp, text: `TP ${nfPrice(target)} · R:B 1:${rr}` },
      ].sort((a1, b1) => a1.y - b1.y);
      const tops = labels.map((l) => Math.max(2, Math.min(height - 20, l.y - 22)));
      for (let i = 1; i < tops.length; i += 1) if (tops[i] < tops[i - 1] + 20) tops[i] = tops[i - 1] + 20;
      const maxTop = Math.max(2, height - 20); if (tops[tops.length - 1] > maxTop) { tops[tops.length - 1] = maxTop; for (let i = tops.length - 2; i >= 0; i -= 1) if (tops[i] > tops[i + 1] - 20) tops[i] = tops[i + 1] - 20; }
      labels.forEach((l, i) => { const top = Math.max(1, tops[i]); out += `<rect x="${labelX.toFixed(1)}" y="${top.toFixed(1)}" width="${labelW.toFixed(1)}" height="18" rx="4" fill="${P.measureBg}" opacity=".94" stroke="${l.color}" stroke-opacity=".42"/><text x="${(width - 11).toFixed(1)}" y="${(top + 12.1).toFixed(1)}" text-anchor="end" fill="${l.color}">${l.text}</text>`; });
      return out;
    }
    return '';
  }

  /* ------------------------------------------------ operación abierta del bot */
  function chartPositionSymbol(pos) {
    let raw = String(pos && (pos.inst_id || pos.symbol) || '').toUpperCase().replace(/[^A-Z0-9]/g, '');
    if (raw.endsWith('SWAP')) raw = raw.slice(0, -4);
    return raw;
  }
  function activeChartPositions() {
    const out = [];
    if (typeof state === 'undefined' || !state || !DB.symbol) return out;
    const defs = [
      { source: 'okxLive', venue: 'OKX Real', short: 'OKX REAL', kind: 'real', provider: 'okx', accent: '#ff8b9e' },
      { source: 'binanceLive', venue: 'Binance Real', short: 'BINANCE REAL', kind: 'real', provider: 'binance', accent: '#ffad70' },
      { source: 'okx', venue: 'OKX Demo', short: 'OKX DEMO', kind: 'demo', provider: 'okx', accent: '#5bd9f5' },
      { source: 'testnet', venue: 'Binance BT', short: 'BINANCE BT', kind: 'bt', provider: 'binance', accent: '#f3c65e' },
    ];
    for (const def of defs) {
      const bucket = state[def.source], pos = bucket && bucket.position;
      if (!pos || chartPositionSymbol(pos) !== DB.symbol) continue;
      if (![pos.entry_price, pos.stop_price, pos.take_price].every((v) => Number.isFinite(Number(v)))) continue;
      out.push({ ...def, pos });
    }
    return out;
  }
  function chartPositionTime(pos) {
    let t = Number(pos && (pos.signal_time || pos.opened_at) || 0);
    if (t > 1e12) t /= 1000;
    return t;
  }
  function drawPositionOverlay(item) {
    const pos = item.pos, svg = $id('drawing-layer'); if (!svg) return '';
    const entry = Number(pos.entry_price), stop = Number(pos.stop_price), take = Number(pos.take_price);
    if (![entry, stop, take].every(Number.isFinite)) return '';
    const ey = DB.candle.priceToCoordinate(entry), sy = DB.candle.priceToCoordinate(stop), ty = DB.candle.priceToCoordinate(take);
    if (![ey, sy, ty].every((v) => v !== null && Number.isFinite(v))) return '';
    const width = svg.clientWidth || 700, height = svg.clientHeight || 450, P = palette();
    const right = Math.max(12, width - 4);
    const t = chartPositionTime(pos); let anchor = null;
    if (t > 0) { try { anchor = DB.chart.timeScale().timeToCoordinate(t); } catch (_) { anchor = null; } }
    let left = anchor !== null && Number.isFinite(anchor) ? anchor : width * 0.24;
    left = Math.max(2, Math.min(left, right - 110));
    const riskTop = Math.min(ey, sy), riskH = Math.max(1, Math.abs(ey - sy));
    const rewardTop = Math.min(ey, ty), rewardH = Math.max(1, Math.abs(ey - ty));
    let out = '';
    out += `<rect class="position-zone position-risk-zone" x="${left.toFixed(1)}" y="${riskTop.toFixed(1)}" width="${(right - left).toFixed(1)}" height="${riskH.toFixed(1)}" rx="2" fill="${P.measureDown}" opacity=".07"/>`;
    out += `<rect class="position-zone position-reward-zone" x="${left.toFixed(1)}" y="${rewardTop.toFixed(1)}" width="${(right - left).toFixed(1)}" height="${rewardH.toFixed(1)}" rx="2" fill="${P.measureUp}" opacity=".065"/>`;
    out += svgLine(left, ey, right, ey, item.accent, 'class="position-entry-line" stroke-width="1.35" opacity=".96"');
    out += svgLine(left, sy, right, sy, P.measureDown, 'class="position-stop-line" stroke-width="1.2" stroke-dasharray="5 4"');
    out += svgLine(left, ty, right, ty, P.measureUp, 'class="position-take-line" stroke-width="1.2" stroke-dasharray="5 4"');
    out += `<circle class="position-entry-dot" cx="${left.toFixed(1)}" cy="${ey.toFixed(1)}" r="3.7" fill="${item.accent}" stroke="${P.measureBg}" stroke-width="1.4"/>`;
    const labelW = Math.min(224, Math.max(176, width * 0.24)), labelX = Math.max(4, width - labelW - 4);
    const labels = [
      { y: ey, color: item.accent, text: `${item.short} · ENTRADA ${nfPrice(entry)}` },
      { y: sy, color: P.measureDown, text: `SL ${nfPrice(stop)}` },
      { y: ty, color: P.measureUp, text: `TP ${nfPrice(take)}` },
    ].sort((a, b) => a.y - b.y);
    const tops = labels.map((l) => Math.max(2, Math.min(height - 20, l.y - 22)));
    for (let i = 1; i < tops.length; i += 1) if (tops[i] < tops[i - 1] + 20) tops[i] = tops[i - 1] + 20;
    const maxTop = Math.max(2, height - 20);
    if (tops[tops.length - 1] > maxTop) { tops[tops.length - 1] = maxTop; for (let i = tops.length - 2; i >= 0; i -= 1) if (tops[i] > tops[i + 1] - 20) tops[i] = tops[i + 1] - 20; }
    labels.forEach((l, i) => {
      const top = Math.max(1, tops[i]);
      out += `<rect x="${labelX.toFixed(1)}" y="${top.toFixed(1)}" width="${labelW.toFixed(1)}" height="18" rx="4" fill="${P.measureBg}" opacity=".94" stroke="${l.color}" stroke-opacity=".38" stroke-width="1"/>`;
      out += `<text class="position-label" x="${(width - 12).toFixed(1)}" y="${(top + 12.1).toFixed(1)}" text-anchor="end" fill="${l.color}">${l.text}</text>`;
    });
    return out;
  }
  function updatePositionBanner(positions = activeChartPositions()) {
    const banner = $id('chart-position-banner'); if (!banner) return;
    if (!positions.length) { banner.hidden = true; return; }
    const primary = positions[0], pos = primary.pos;
    banner.hidden = false; banner.className = `chart-position-banner ${primary.kind}`;
    $id('cpb-title').textContent = `${primary.venue} · ${Number(pos.side) > 0 ? 'LARGO' : 'CORTO'} · ${DB.symbol}`;
    $id('cpb-entry').textContent = nfPrice(pos.entry_price); $id('cpb-stop').textContent = nfPrice(pos.stop_price); $id('cpb-take').textContent = nfPrice(pos.take_price);
    const extra = $id('cpb-extra'); extra.hidden = positions.length < 2; extra.textContent = positions.length > 1 ? `+${positions.length - 1} posición(es) más en el gráfico` : '';
  }
  function syncPosition() {
    if (!DB.initialized) return;
    const positions = activeChartPositions();
    const signature = JSON.stringify(positions.map((x) => [x.source, x.pos.entry_price, x.pos.stop_price, x.pos.take_price, x.pos.signal_time || x.pos.opened_at]));
    if (signature !== DB.positionSig) {
      const hadPosition = !!DB.positionSig && DB.positionSig !== '[]';
      DB.positionSig = signature; DB.pendingPositionFocus = positions.length > 0; updatePositionBanner(positions); scheduleDraw();
      if (hadPosition || positions.length) refresh(true);
    }
    const trades = closedChartTrades(), tradeSig = JSON.stringify(trades.map((x) => [x.key, x.trade.r_multiple, x.trade.side]));
    if (tradeSig !== DB.tradeInputSig) { DB.tradeInputSig = tradeSig; renderTradeMarkers(); }
  }
  function redrawDrawings() {
    const svg = $id('drawing-layer'); if (!svg || !DB.chart || !DB.candle) return;
    let html = '';
    for (const drawing of DB.drawings) html += drawShape(drawing.type, drawing.points, false, drawing);
    if (DB.pointer && ['horizontal', 'vertical'].includes(DB.tool)) html += drawShape(DB.tool, [DB.pointer], true);
    if (DB.pending.length && DB.pointer) {
      if (DB.tool === 'channel') {
        if (DB.pending.length === 1) html += drawShape('trend', [DB.pending[0], DB.pointer], true);
        else html += drawShape('channel', [DB.pending[0], DB.pending[1], DB.pointer], true);
      } else if (TOOL_POINTS[DB.tool] === 2) html += drawShape(DB.tool, [DB.pending[0], DB.pointer], true, { rr: Number($id('chart-rr-select')?.value || 2) });
    }
    let positionHtml = '';
    for (const item of activeChartPositions()) positionHtml += drawPositionOverlay(item);
    svg.innerHTML = positionHtml + html;
    positionPriceCountdown();
  }

  function setTool(tool) {
    if (!Object.prototype.hasOwnProperty.call(TOOL_POINTS, tool)) tool = 'cursor';
    DB.tool = tool; DB.pending = []; DB.pointer = null;
    for (const button of document.querySelectorAll('[data-chart-tool]')) button.classList.toggle('active', button.dataset.chartTool === tool);
    $id('drawing-layer').classList.toggle('active', tool !== 'cursor');
    $id('chart-rr-control').classList.toggle('active', tool === 'position');
    if (DB.chart) {
      const free = tool === 'cursor';
      DB.chart.applyOptions({
        handleScroll: { mouseWheel: free, pressedMouseMove: free, horzTouchDrag: free, vertTouchDrag: free },
        handleScale: { axisPressedMouseMove: free, mouseWheel: free, pinch: free },
      });
    }
    redrawDrawings();
  }

  function addDrawing(type, points, meta = {}) {
    DB.drawings.push({ id: `${Date.now()}-${Math.random()}`, type, points: points.map((p) => ({ ...p })), ...meta });
    DB.redo = []; saveDrawings(); redrawDrawings();
  }
  function undoDrawing() {
    if (!DB.drawings.length) { toast('No hay dibujos que deshacer.', 'info'); return; }
    DB.redo.push(DB.drawings.pop()); saveDrawings(); redrawDrawings();
  }
  function redoDrawing() {
    if (!DB.redo.length) { toast('No hay dibujos que rehacer.', 'info'); return; }
    DB.drawings.push(DB.redo.pop()); saveDrawings(); redrawDrawings();
  }
  function recenterChart() {
    if (!DB.chart) return; DB.chart.timeScale().fitContent(); DB.chart.timeScale().scrollToRealTime(); DB.tradeFocusDone = true; scheduleDraw();
  }
  function toggleChartFullscreen() {
    const panel = document.querySelector('.chart-panel'); if (!panel) return;
    const open = !panel.classList.contains('is-expanded');
    // Sacar el panel de la vista animada mientras está en pantalla completa evita que
    // el transform de la animación de entrada altere su posición fija (y lo recorta).
    if (open) {
      const marker = document.createComment('chart-panel-original-position');
      panel.parentNode.insertBefore(marker, panel); document.body.appendChild(panel);
      DB.chartHome = { parent: marker.parentNode, marker };
    } else if (DB.chartHome) {
      DB.chartHome.parent.insertBefore(panel, DB.chartHome.marker); DB.chartHome.marker.remove(); DB.chartHome = null;
    }
    panel.classList.toggle('is-expanded', open); document.body.classList.toggle('chart-expanded', open);
    const button = $id('btn-chart-fullscreen'); button.setAttribute('aria-pressed', String(open));
    button.textContent = open ? '⤢ Salir de pantalla completa' : '⛶ Pantalla completa';
    window.setTimeout(resizeCharts, 60); window.setTimeout(resizeCharts, 240);
  }

  function bindChartEvents() {
    const svg = $id('drawing-layer');
    $id('chart-symbol').addEventListener('change', (event) => switchMarket(event.target.value, DB.timeframe));
    for (const button of document.querySelectorAll('[data-chart-tf]')) button.addEventListener('click', () => switchMarket(DB.symbol, button.dataset.chartTf));
    for (const button of document.querySelectorAll('[data-chart-tool]')) button.addEventListener('click', () => setTool(button.dataset.chartTool));
    $id('btn-chart-fit').addEventListener('click', recenterChart);
    $id('btn-chart-fullscreen').addEventListener('click', toggleChartFullscreen);
    $id('btn-chart-jump').addEventListener('click', () => {
      if (DB.historyTrades.length) focusLatestTrade(DB.historyTrades[DB.historyTrades.length - 1]);
      else toast('No hay una operación cerrada dentro del rango cargado.', 'info');
    });
    $id('trade-marker-track').addEventListener('click', (event) => {
      const button = event.target.closest('.trade-marker'); if (!button) return;
      const item = DB.historyTrades[Number(button.dataset.tradeIndex)]; if (!item) return;
      DB.activeTradeKey = DB.activeTradeKey === item.key ? null : item.key;
      syncTradeSelection();
    });
    $id('trade-marker-detail').addEventListener('click', (event) => {
      if (!event.target.closest('[data-trade-detail-close]')) return;
      closeTradeDetail(true);
    });
    $id('btn-indicators').addEventListener('click', (event) => {
      event.stopPropagation(); const menu = $id('indicator-menu'); const show = menu.hidden; menu.hidden = !show; $id('btn-indicators').setAttribute('aria-expanded', String(show));
    });
    document.addEventListener('click', (event) => {
      if (!event.target.closest('.indicator-wrap')) { $id('indicator-menu').hidden = true; $id('btn-indicators').setAttribute('aria-expanded', 'false'); }
    });
    $id('indicator-menu').addEventListener('click', (event) => event.stopPropagation());
    for (const input of document.querySelectorAll('[data-indicator]')) input.addEventListener('change', () => {
      if (input.checked) DB.indicators.add(input.dataset.indicator); else DB.indicators.delete(input.dataset.indicator);
      storageSet(IND_KEY, [...DB.indicators]); renderIndicators(); scheduleDraw();
    });
    $id('chart-trade-markers').addEventListener('change', (event) => {
      DB.showTrades = event.target.checked; storageSet(TRADES_KEY, DB.showTrades);
      if (DB.showTrades) DB.tradeFocusDone = false;
      renderTradeMarkers(); scheduleDraw();
    });
    $id('chart-rr-select').addEventListener('change', () => { if (DB.tool === 'position') scheduleDraw(); });
    svg.addEventListener('pointerdown', (event) => {
      const required = TOOL_POINTS[DB.tool] || 0; if (!required || event.button !== 0) return;
      const point = pointFromEvent(event); if (!point) return;
      event.preventDefault(); DB.pointer = point; DB.pending.push(point);
      if (DB.pending.length < required) { redrawDrawings(); return; }
      if (DB.tool === 'position' && Math.abs(DB.pending[0].price - DB.pending[1].price) < 1e-12) { DB.pending = []; redrawDrawings(); toast('La entrada y el Stop Loss deben estar en precios distintos.', 'warning'); return; }
      addDrawing(DB.tool, DB.pending.slice(), DB.tool === 'position' ? { rr: Number($id('chart-rr-select').value || 2) } : {});
      DB.pending = []; DB.pointer = null; redrawDrawings();
    });
    svg.addEventListener('pointermove', (event) => {
      if (DB.tool === 'cursor') return;
      const point = pointFromEvent(event); if (!point) return;
      DB.pointer = point; if (DB.pending.length || ['horizontal', 'vertical'].includes(DB.tool)) redrawDrawings();
    });
    svg.addEventListener('pointerleave', () => { DB.pointer = null; if (DB.pending.length || ['horizontal', 'vertical'].includes(DB.tool)) redrawDrawings(); });
    svg.addEventListener('pointercancel', () => { DB.pointer = null; redrawDrawings(); });
    document.addEventListener('keydown', (event) => {
      if (event.key === 'Escape') {
        if (DB.activeTradeKey) { closeTradeDetail(true); return; }
        if ($id('indicator-menu') && !$id('indicator-menu').hidden) { $id('indicator-menu').hidden = true; $id('btn-indicators').setAttribute('aria-expanded', 'false'); }
        const panel = document.querySelector('.chart-panel');
        if (panel && panel.classList.contains('is-expanded')) { toggleChartFullscreen(); return; }
        if (DB.tool !== 'cursor') { setTool('cursor'); toast('Herramienta cancelada. Modo cursor.', 'info'); }
        return;
      }
      const typing = event.target && ['INPUT', 'TEXTAREA', 'SELECT'].includes(event.target.tagName);
      if (typing || !(event.ctrlKey || event.metaKey) || event.altKey) return;
      if (event.key.toLowerCase() === 'z') { event.preventDefault(); if (event.shiftKey) redoDrawing(); else undoDrawing(); }
      else if (event.key.toLowerCase() === 'y') { event.preventDefault(); redoDrawing(); }
    });
    $id('btn-draw-undo').addEventListener('click', undoDrawing);
    $id('btn-draw-redo').addEventListener('click', redoDrawing);
    $id('btn-draw-clear').addEventListener('click', async () => {
      if (!DB.drawings.length) { toast('No hay dibujos en este gráfico.', 'info'); return; }
      let ok = true;
      if (typeof askConfirm === 'function') { const result = await askConfirm({ title: '¿Borrar todos los dibujos?', message: `Se eliminarán los ${DB.drawings.length} dibujos guardados para ${DB.symbol} en ${DB.timeframe}. No afecta a tus operaciones ni parámetros.`, confirmLabel: 'Borrar dibujos', eyebrow: 'DIBUJOS DEL GRÁFICO' }); ok = !!result; }
      if (!ok) return;
      DB.drawings = []; DB.redo = []; DB.pending = []; saveDrawings(); redrawDrawings(); toast('Dibujos eliminados.', 'info');
    });
  }

  async function switchMarket(symbol, timeframe) {
    if (symbol === DB.symbol && timeframe === DB.timeframe) return;
    DB.symbol = symbol; DB.timeframe = timeframe; DB.seq += 1; DB.pending = []; DB.pointer = null; DB.hasData = false; DB.tradeFocusDone = false; DB.tradeSig = null;
    storageSet(PREF_KEY, { symbol, timeframe });
    const select = $id('chart-symbol'); if (select.value !== symbol) select.value = symbol;
    for (const button of document.querySelectorAll('[data-chart-tf]')) button.classList.toggle('active', button.dataset.chartTf === timeframe);
    $id('chart-title-symbol').textContent = symbol; $id('chart-legend-symbol').textContent = `${symbol} · ${timeframe}`;
    $id('chart-live-price').textContent = '—'; setTool('cursor'); loadDrawings();
    $id('chart-countdown-price').textContent = '—';
    $id('candle-countdown-time').textContent = '--:--:--';
    $id('candle-countdown').hidden = true;
    DB.overlays.forEach((series) => { try { DB.chart.removeSeries(series); } catch (_) { /* nada */ } }); DB.overlays = [];
    DB.candles = []; DB.candle.setData([]); DB.volume.setData([]); DB.historyTrades = []; DB.historyUnmapped = 0; DB.activeTradeKey = null; DB.railSig = null; DB.detailSig = null; renderTradeMarkers(); updateChartHistoryUi();
    for (const key of MINI_PANES) destroyMini(key);
    for (const key of ['chart-o', 'chart-h', 'chart-l', 'chart-c', 'chart-change', 'chart-v']) $id(key).textContent = '—';
    setMessage(`Cargando ${symbol} · ${timeframe}…`); redrawDrawings();
    await refresh(true);
    updatePositionBanner(activeChartPositions());
    scheduleDraw();
  }

  function refreshTheme() {
    if (!DB.initialized || !DB.chart) return;
    const P = usePalette();
    DB.chart.applyOptions({
      layout: { textColor: P.text },
      grid: { vertLines: { color: P.grid }, horzLines: { color: P.grid } },
      crosshair: {
        vertLine: { color: P.crosshair, labelBackgroundColor: P.labelBg },
        horzLine: { color: P.crosshair, labelBackgroundColor: P.labelBg },
      },
      rightPriceScale: { borderColor: P.border },
      timeScale: { borderColor: P.border },
    });
    const last = DB.candles[DB.candles.length - 1];
    DB.candle.applyOptions({ upColor: P.up, downColor: P.down, wickUpColor: P.up, wickDownColor: P.down, priceLineColor: last && last.close < last.open ? P.down : P.up });
    // Los mini paneles se recrean para aplicar su texto, ejes y líneas de color.
    for (const key of MINI_PANES) destroyMini(key);
    renderIndicators();
    scheduleDraw();
  }

  window.DesDiChart = { init, refresh, refreshTheme, pause, resume, syncPosition, setUser };
})();
