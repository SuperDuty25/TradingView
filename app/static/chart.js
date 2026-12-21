/* DesDiBot — gráfico de velas local: indicadores y dibujos sin servicios externos. */
(function () {
  'use strict';
  const $id = (id) => document.getElementById(id);
  const nf2 = new Intl.NumberFormat('es-ES', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const nfPrice = (value) => {
    const n = Number(value);
    if (!Number.isFinite(n)) return '—';
    const dec = Math.abs(n) >= 1000 ? 2 : Math.abs(n) >= 1 ? 4 : 6;
    return new Intl.NumberFormat('es-ES', { minimumFractionDigits: 2, maximumFractionDigits: dec }).format(n);
  };
  const DB = {
    initialized: false, chart: null, candle: null, volume: null, candles: [],
    symbol: 'BTCUSDT', timeframe: '15m', hasData: false, seq: 0,
    tool: 'cursor', pending: null, pointer: null, drawings: [],
    overlays: [], mini: { rsi: null, macd: null }, indicatorSeq: 0,
    timer: null, resizeObserver: null, indicators: new Set(['volume', 'ema20', 'ema50']), positionSig: null, feedProvider: null, pendingPositionFocus: false,
  };
  const IND_KEY = 'desdibot_chart_indicators_v1';
  const PREF_KEY = 'desdibot_chart_preferences_v1';
  const DRAW_PREFIX = 'desdibot_chart_drawings_v1';
  const FIB_LEVELS = [0, 0.236, 0.382, 0.5, 0.618, 0.786, 1];
  const CHART_PALETTES = {
    dark: {
      text: '#829f94', grid: 'rgba(28, 55, 46, .38)', crosshair: 'rgba(109, 173, 154, .5)', labelBg: '#1a3b32', border: '#193229',
      up: '#35d6a4', down: '#ff7f8d', volumeUp: 'rgba(53,214,164,.36)', volumeDown: 'rgba(255,127,141,.34)',
      colors: { ema20: '#f7c85a', ema50: '#7ec8f4', sma200: '#bc9cf7', boll: '#69d8ce', bollMid: 'rgba(105,216,206,.45)', vwap: '#ffa363', rsi: '#c991ff', macd: '#6b9ff8', signal: '#ffb36b' },
      draws: { trend: '#66efd1', horizontal: '#f5c45b', rect: '#66efd1', fib: '#79c9f2', measure: '#f0d083' },
      fib: ['#7f9d93', '#73c9d3', '#76b9e8', '#a5a6f5', '#c997df', '#e5a0b2', '#d9b878'], fibLink: 'rgba(121,201,242,.28)', rectFill: 'rgba(102,239,209,.10)',
      rsiHigh: 'rgba(255,127,141,.34)', rsiLow: 'rgba(53,214,164,.32)', macdPos: 'rgba(53,214,164,.55)', macdNeg: 'rgba(255,127,141,.5)',
      measureUp: '#35d6a4', measureDown: '#ff7f8d', shapeLabelBg: '#1b3328', measureBg: '#10231d',
    },
    light: {
      text: '#557468', grid: 'rgba(31, 87, 70, .12)', crosshair: 'rgba(15, 105, 86, .46)', labelBg: '#125c4d', border: '#c7dcd2',
      up: '#079476', down: '#cf4258', volumeUp: 'rgba(7,148,118,.31)', volumeDown: 'rgba(207,66,88,.28)',
      colors: { ema20: '#a56800', ema50: '#1d6fa7', sma200: '#6a49a8', boll: '#008d87', bollMid: 'rgba(0,141,135,.42)', vwap: '#b85a11', rsi: '#7844aa', macd: '#2362b8', signal: '#a2510a' },
      draws: { trend: '#087f6c', horizontal: '#9b6003', rect: '#087f6c', fib: '#1e6f9f', measure: '#8a5b06' },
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
    if (Array.isArray(saved)) DB.indicators = new Set(saved.filter((name) => ['volume', 'ema20', 'ema50', 'sma200', 'bollinger', 'vwap', 'rsi', 'macd'].includes(name)));
  }
  function syncIndicatorInputs() { for (const input of document.querySelectorAll('[data-indicator]')) input.checked = DB.indicators.has(input.dataset.indicator); }
  function loadDrawings() { const saved = storageGet(drawingKey()); DB.drawings = Array.isArray(saved) ? saved.filter((item) => item && DRAW_COLORS[item.type] && Array.isArray(item.points)) : []; }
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
    const currentTf = $id('market-tf') && $id('market-tf').textContent;
    if (savedTf) DB.timeframe = savedTf; else if (['1m', '5m', '15m', '1h', '4h', '1d'].includes(currentTf)) DB.timeframe = currentTf;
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
  }

  function resume() {
    if (!DB.initialized || !DB.chart || DB.timer) return;
    DB.timer = window.setInterval(() => refresh(), 3000);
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
      },
      localization: { locale: 'es-ES', priceFormatter: (price) => nfPrice(price) },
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
      priceLineVisible: false, lastValueVisible: true, priceFormat: { type: 'price', precision: 2, minMove: 0.01 },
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
      if (!range) return;
      for (const key of ['rsi', 'macd']) {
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
    for (const key of ['rsi', 'macd']) {
      const mini = DB.mini[key]; if (!mini || !mini.chart) continue;
      const h = $id(`${key}-chart`); if (h && h.clientWidth) mini.chart.applyOptions({ width: h.clientWidth, height: h.clientHeight });
    }
    scheduleDraw();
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
      DB.candle.setData(DB.candles.map((c) => ({ time: c.time, open: c.open, high: c.high, low: c.low, close: c.close })));
      const wasEmpty = !DB.hasData; DB.hasData = true;
      if (wasEmpty) { DB.chart.timeScale().fitContent(); DB.chart.timeScale().scrollToRealTime(); }
      $id('chart-legend-symbol').textContent = `${DB.symbol} · ${DB.timeframe}`;
      $id('chart-source').textContent = `${data.source} · actualizado ${new Date(data.fetched_at).toLocaleTimeString('es-VE', { hour12: false })}`;
      setMessage('');
      renderIndicators();
      updateReadout(DB.candles[DB.candles.length - 1]);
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
    } else {
      series = chart.addSeries(L.HistogramSeries, { priceLineVisible: false, lastValueVisible: false, base: 0 });
      extra = [chart.addSeries(L.LineSeries, { color: COLORS.macd, lineWidth: 1.5, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false }), chart.addSeries(L.LineSeries, { color: COLORS.signal, lineWidth: 1.4, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false })];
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
    if (on.has('sma200')) addOverlay(COLORS.sma200, sma(closes, 200), { lineWidth: 1.6 });
    if (on.has('vwap')) addOverlay(COLORS.vwap, vwap(DB.candles), { lineWidth: 1.6, dashed: true });
    if (on.has('bollinger')) {
      const b = bollinger(closes, 20, 2);
      addOverlay(COLORS.boll, b.upper, { lineWidth: 1.2 }); addOverlay(COLORS.bollMid, b.mid, { lineWidth: 1, dashed: true }); addOverlay(COLORS.boll, b.lower, { lineWidth: 1.2 });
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
  function drawShape(type, points, preview = false) {
    const pts = points.map(toXY); if (pts.some((p) => !p)) return '';
    const P = palette();
    const svg = $id('drawing-layer'), width = svg.clientWidth || 700, dash = preview ? 'stroke-dasharray="5 4"' : '';
    const color = DRAW_COLORS[type];
    if (type === 'horizontal') {
      const y = pts[0].y;
      return `${svgLine(0, y, width, y, color, dash)}<rect x="${width - 82}" y="${y - 19}" width="74" height="17" rx="4" fill="${P.shapeLabelBg}" opacity=".94"/><text x="${width - 14}" y="${y - 7}" text-anchor="end" fill="${color}">${nfPrice(points[0].price)}</text>`;
    }
    if (type === 'trend') {
      const [a, b] = pts;
      return `${svgLine(a.x, a.y, b.x, b.y, color, `stroke-width="1.8" ${dash}`)}<circle cx="${a.x.toFixed(1)}" cy="${a.y.toFixed(1)}" r="2.8" fill="${color}"/><circle cx="${b.x.toFixed(1)}" cy="${b.y.toFixed(1)}" r="2.8" fill="${color}"/>`;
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
    if (signature === DB.positionSig) return;
    const hadPosition = !!DB.positionSig && DB.positionSig !== '[]';
    DB.positionSig = signature; DB.pendingPositionFocus = positions.length > 0; updatePositionBanner(positions); scheduleDraw();
    if (hadPosition || positions.length) refresh(true);
  }
  function redrawDrawings() {
    const svg = $id('drawing-layer'); if (!svg || !DB.chart || !DB.candle) return;
    let html = '';
    for (const drawing of DB.drawings) html += drawShape(drawing.type, drawing.points, false);
    if (DB.tool === 'horizontal' && DB.pointer) html += drawShape('horizontal', [DB.pointer], true);
    if (DB.pending && DB.pointer && ['trend', 'rect', 'fib', 'measure'].includes(DB.tool)) html += drawShape(DB.tool, [DB.pending, DB.pointer], true);
    let positionHtml = '';
    for (const item of activeChartPositions()) positionHtml += drawPositionOverlay(item);
    svg.innerHTML = positionHtml + html;
  }

  function setTool(tool) {
    if (!['cursor', 'trend', 'horizontal', 'rect', 'fib', 'measure'].includes(tool)) tool = 'cursor';
    DB.tool = tool; DB.pending = null; DB.pointer = null;
    for (const button of document.querySelectorAll('[data-chart-tool]')) button.classList.toggle('active', button.dataset.chartTool === tool);
    $id('drawing-layer').classList.toggle('active', tool !== 'cursor');
    if (DB.chart) {
      const free = tool === 'cursor';
      DB.chart.applyOptions({
        handleScroll: { mouseWheel: free, pressedMouseMove: free, horzTouchDrag: free, vertTouchDrag: free },
        handleScale: { axisPressedMouseMove: free, mouseWheel: free, pinch: free },
      });
    }
    redrawDrawings();
  }

  function bindChartEvents() {
    const svg = $id('drawing-layer');
    $id('chart-symbol').addEventListener('change', (event) => switchMarket(event.target.value, DB.timeframe));
    for (const button of document.querySelectorAll('[data-chart-tf]')) button.addEventListener('click', () => switchMarket(DB.symbol, button.dataset.chartTf));
    for (const button of document.querySelectorAll('[data-chart-tool]')) button.addEventListener('click', () => setTool(button.dataset.chartTool));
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
    svg.addEventListener('pointerdown', (event) => {
      if (DB.tool === 'cursor' || event.button !== 0) return;
      const point = pointFromEvent(event); if (!point) return;
      event.preventDefault(); DB.pointer = point;
      if (DB.tool === 'horizontal') { DB.drawings.push({ id: `${Date.now()}-${Math.random()}`, type: 'horizontal', points: [point] }); saveDrawings(); redrawDrawings(); return; }
      if (!DB.pending) { DB.pending = point; redrawDrawings(); return; }
      DB.drawings.push({ id: `${Date.now()}-${Math.random()}`, type: DB.tool, points: [DB.pending, point] }); DB.pending = null; saveDrawings(); redrawDrawings();
    });
    svg.addEventListener('pointermove', (event) => {
      if (DB.tool === 'cursor') return;
      const point = pointFromEvent(event); if (!point) return;
      DB.pointer = point; if (DB.pending || DB.tool === 'horizontal') redrawDrawings();
    });
    svg.addEventListener('pointerleave', () => { DB.pointer = null; if (DB.pending || DB.tool === 'horizontal') redrawDrawings(); });
    document.addEventListener('keydown', (event) => { if (event.key === 'Escape' && DB.tool !== 'cursor') { setTool('cursor'); toast('Herramienta cancelada. Modo cursor.', 'info'); } });
    $id('btn-draw-undo').addEventListener('click', () => {
      if (!DB.drawings.length) { toast('No hay dibujos que deshacer.', 'info'); return; }
      DB.drawings.pop(); saveDrawings(); redrawDrawings();
    });
    $id('btn-draw-clear').addEventListener('click', async () => {
      if (!DB.drawings.length) { toast('No hay dibujos en este gráfico.', 'info'); return; }
      let ok = true;
      if (typeof askConfirm === 'function') { const result = await askConfirm({ title: '¿Borrar todos los dibujos?', message: `Se eliminarán los ${DB.drawings.length} dibujos guardados para ${DB.symbol} en ${DB.timeframe}. No afecta a tus operaciones ni parámetros.`, confirmLabel: 'Borrar dibujos', eyebrow: 'DIBUJOS DEL GRÁFICO' }); ok = !!result; }
      if (!ok) return;
      DB.drawings = []; DB.pending = null; saveDrawings(); redrawDrawings(); toast('Dibujos eliminados.', 'info');
    });
  }

  async function switchMarket(symbol, timeframe) {
    if (symbol === DB.symbol && timeframe === DB.timeframe) return;
    DB.symbol = symbol; DB.timeframe = timeframe; DB.seq += 1; DB.pending = null; DB.pointer = null; DB.hasData = false;
    storageSet(PREF_KEY, { symbol, timeframe });
    const select = $id('chart-symbol'); if (select.value !== symbol) select.value = symbol;
    for (const button of document.querySelectorAll('[data-chart-tf]')) button.classList.toggle('active', button.dataset.chartTf === timeframe);
    $id('chart-title-symbol').textContent = symbol; $id('chart-legend-symbol').textContent = `${symbol} · ${timeframe}`;
    $id('chart-live-price').textContent = '—'; setTool('cursor'); loadDrawings();
    DB.overlays.forEach((series) => { try { DB.chart.removeSeries(series); } catch (_) { /* nada */ } }); DB.overlays = [];
    DB.candles = []; DB.candle.setData([]); DB.volume.setData([]);
    destroyMini('rsi'); destroyMini('macd');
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
    DB.candle.applyOptions({ upColor: P.up, downColor: P.down, wickUpColor: P.up, wickDownColor: P.down });
    // Los mini paneles se recrean para aplicar su texto, ejes y líneas de color.
    destroyMini('rsi'); destroyMini('macd');
    renderIndicators();
    scheduleDraw();
  }

  window.DesDiChart = { init, refresh, refreshTheme, pause, resume, syncPosition, setUser };
})();
