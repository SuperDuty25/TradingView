from __future__ import annotations

from hashlib import sha256
from pathlib import Path
import struct

APP = Path(__file__).resolve().parents[1]


def png_size(path: Path) -> tuple[int, int]:
    data = path.read_bytes()[:24]
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    return struct.unpack(">II", data[16:24])


def jpeg_size(data: bytes) -> tuple[int, int]:
    assert data[:2] == b"\xff\xd8"
    position = 2
    while position < len(data):
        while data[position] == 0xFF:
            position += 1
        marker = data[position]; position += 1
        if marker in (0xD8, 0xD9):
            continue
        length = struct.unpack(">H", data[position:position + 2])[0]
        if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
            height, width = struct.unpack(">HH", data[position + 3:position + 7])
            return width, height
        position += length
    raise AssertionError("JPEG sin dimensiones")


def test_social_share_card_and_open_graph_metadata(client):
    html = client.get("/").text
    card_url = "https://desdibot.com/brand/social/desdibot-og-1200x630.jpg"
    title = "DesDiBot · Trading con disciplina"
    description = "Mercado bajo control: gráfico técnico, gestión de riesgo y ejecución multicuenta en una sola mesa de control."
    for meta in [
        '<meta property="og:type" content="website">', '<meta property="og:site_name" content="DesDiBot">',
        '<meta property="og:locale" content="es_VE">', '<meta property="og:url" content="https://desdibot.com/">',
        f'<meta property="og:title" content="{title}">', f'<meta property="og:description" content="{description}">',
        f'<meta property="og:image" content="{card_url}">', f'<meta property="og:image:secure_url" content="{card_url}">',
        '<meta property="og:image:type" content="image/jpeg">', '<meta property="og:image:width" content="1200">',
        '<meta property="og:image:height" content="630">', '<meta name="twitter:card" content="summary_large_image">',
        f'<meta name="twitter:title" content="{title}">', f'<meta name="twitter:description" content="{description}">',
        f'<meta name="twitter:image" content="{card_url}">', 'property="og:image:alt"', 'name="twitter:image:alt"',
    ]:
        assert meta in html, meta
    assert html.count('property="og:image"') == 1 and html.count('name="twitter:image"') == 1
    assert 'name="description" content="DesDiBot: gráfico técnico, gestión de riesgo y ejecución multicuenta en una sola mesa de control. Trading con disciplina."' in html
    card = client.get("/brand/social/desdibot-og-1200x630.jpg")
    assert card.status_code == 200 and card.headers["content-type"].startswith("image/jpeg")
    assert len(card.content) == 87331 and len(card.content) < 100_000
    assert jpeg_size(card.content) == (1200, 630)
    # La tarjeta se genera localmente desde HTML + los recursos oficiales de marca;
    # cualquier cambio visual debe volver a capturarse y subir SW/cache.
    source = (APP / "tools/social-card/desdibot-og.html").read_text(encoding="utf-8")
    for expected in ['desdibot-wordmark-dark.png', 'Mercado<br>bajo <span class="accent">control.</span>', 'mock-chart', 'price-pill', 'RIESGO DEFINIDO', 'DESDIBOT.COM']:
        assert expected in source, expected


def test_theme_shell_assets_and_toggle_controls(client):
    html = client.get("/").text
    for expected in ['data-theme="dark"', 'id="btn-theme"', 'id="btn-theme-auth"', 'id="theme-color-meta"', 'href="/theme.css?v=0.30.1"', 'src="/theme-init.js?v=0.30.1"', 'id="favicon"']:
        assert expected in html
    assert html.count('class="logo-for-light"') == 4 and html.count('class="logo-for-dark"') == 4
    for path in ["/styles.css", "/theme.css", "/theme-init.js", "/brand/favicon-light.png", "/brand/favicon-dark.png", "/brand/desdibot-wordmark-light.png", "/brand/desdibot-wordmark-dark.png", "/favicon.ico"]:
        response = client.get(path)
        assert response.status_code == 200 and len(response.content) > 200, path
    script = client.get("/theme-init.js").text
    assert "desdibot_theme" in script and "dataset.theme" in script and "favicon-" in script
    css = client.get("/theme.css").text
    assert 'html[data-theme="light"] .theme-toggle .sun' in css and 'html[data-theme="dark"] .theme-toggle .moon' in css
    assert 'html[data-theme="light"] .chart-panel' in css and 'html[data-theme="light"] .real-panel' in css
    assert "const CACHE = 'desdibot-shell-v65'" in client.get("/sw.js").text and '/chart-studio.css' in client.get("/sw.js").text
    # cache-busting de app.js y testnet.css explícitamente
    assert 'src="/app.js?v=0.30.1"' in html and 'href="/testnet.css?v=0.30.1"' in html
    assert 'href="/account.css?v=0.30.1"' in html and 'href="/chart-studio.css?v=0.30.1"' in html and '/account.css' in client.get("/sw.js").text
    assert "ignoreSearch: true" in client.get("/sw.js").text
    # Regresión v0.4.1: una respuesta 401 tardía no reinicia el acceso ni borra lo escrito.
    app_js = client.get("/app.js").text
    assert "const alreadyAsking = state.authReady" in app_js and "if (!state.authReady) showAuth" in app_js
    chart_js = client.get("/chart.js").text
    assert "window.DesDiChart = { init, refresh, refreshTheme, pause, resume, syncPosition, setUser }" in chart_js
    # v0.14.0: acceso con usuario y administración de cuentas.
    assert 'id="auth-username"' in html and "$('auth-username')" in app_js
    assert 'id="access-dialog"' in html and 'id="users-list"' in html and 'id="user-create-form"' in html
    assert 'function renderUsers' in app_js and 'function submitPasswordChange' in app_js
    # v0.14.6: los logos de la app vuelven al Resumen sin recargar; solo el del acceso recarga.
    assert html.count('data-home-link') == 2 and html.count('data-reload-auth') == 1
    assert 'data-reload-app' not in html and 'brand-reload' not in html
    for marker in ('class="brand brand-large brand-link"', 'class="brand brand-link brand-home"', 'class="mobile-brand brand-link brand-home"'):
        assert marker in html
    assert html.count('href="/#dashboard" data-home-link aria-label="Volver al inicio de DesDiBot" title="Volver al inicio"') == 2
    assert "for (const link of document.querySelectorAll('[data-home-link]')) {" in app_js
    assert "closePanelMenu();\n      setView('dashboard');\n      pollState();" in app_js
    assert "for (const link of document.querySelectorAll('[data-reload-auth]')) {" in app_js
    assert "link.addEventListener('click', (event) => { event.preventDefault(); window.location.reload(); });" in app_js
    assert 'id="sidebar-avatar"' in html and 'class="account-details"' in html and 'class="account-chevron"' in html
    assert 'Administración de usuarios' in app_js and 'Usuarios y mi cuenta' not in html and 'Usuarios y mi cuenta' not in app_js
    assert '.account-link {' in client.get("/account.css").text and '.brand-link' in client.get("/account.css").text
    assert '.brand-reload' not in client.get("/account.css").text
    # v0.14.7: pantalla de arranque antes de revelar login/app (evita el destello del login).
    desktop_css = client.get("/styles.css").text
    testnet_css = client.get("/testnet.css").text
    assert 'id="boot-screen"' in html and 'Comprobando sesión…' in html
    assert '<section id="auth-screen" class="auth-screen" aria-labelledby="auth-title" hidden>' in html
    assert "boot-screen').hidden = true" in app_js
    assert '.boot-screen {' in desktop_css and '@keyframes bootSlide' in desktop_css
    # v0.14.7: iconos de la barra inferior acordes a cada sección.
    nav_html = html[html.index('<nav class="nav"'):html.index('</nav>')]
    for needle in ['<span class="pm-logo okx nav-exchange-logo" aria-hidden="true"></span><span>OKX</span>', '<span class="pm-logo binance nav-exchange-logo" aria-hidden="true"></span><span>Binance</span>', '<path d="M3 12h4l2.5-6 4.5 12 2.5-6h3.5"/>', '<path d="M3 12a9 9 0 1 0 3-6.7L3 8"/><path d="M3 3v5h5"/><path d="M12 7v5l3 2"/>']:
        assert needle in nav_html, needle
    assert '<path d="M9 3h6M10 3v6l-5 9a2 2 0 001.8 3h10.4A2 2 0 0019 18l-5-9V3M7.5 14h9"/>' not in nav_html
    assert '<rect x="4" y="4" width="16" height="16" rx="4"/><path d="M8.5 12h7M12 8.5v7"/>' not in nav_html
    assert '.nav-item .nav-exchange-logo { width:18px; height:18px; flex:0 0 18px; }' in testnet_css
    assert '.nav-item.active .nav-exchange-logo { background-color:var(--mint); }' in testnet_css
    # v0.15.1: grupos de parámetros cerrados al entrar y pestañas OKX/Binance separadas en móvil.
    assert "details.open = false;" in app_js and "details.open = groupIndex < 2" not in app_js
    assert '.venue-switch { display:flex; align-items:stretch; width:100%; max-width:100%; gap:8px; padding:0; border:0;' in testnet_css
    assert '.venue-tab { flex:1 1 0; min-width:0; padding:10px 9px; border:1px solid var(--line); border-radius:12px; background:var(--panel-2);' in testnet_css
    assert '.venue-tab.active { border-color:rgba(255,255,255,.18); }' in testnet_css
    # v0.14.2: acceso móvil con marca propia, gráfico decorativo animado y reduced-motion.
    account_css = client.get("/account.css").text
    assert 'class="auth-motion"' in html and 'id="authSparkFill"' in html and 'auth-motion-line-base' in html
    desktop_css = client.get("/styles.css").text
    assert '.auth-story { display: none; }' in desktop_css  # regla antigua móvil, sobreescrita después
    for needle in ['@keyframes authGlowDriftA', '@keyframes authLineFlow', '@keyframes authDotPulse', '@keyframes authRingPulse', '@keyframes authBarPulse', '@keyframes authButtonSheen', 'prefers-reduced-motion: reduce', '.auth-screen::before', '.auth-story .brand-large .brand-logo img { height: 38px; }']:
        assert needle in account_css, needle
    assert 'animation: none !important;' in account_css
    # v0.14.3: etiquetas del menú de cuentas con el acento de su entorno y pill DEMO en vez de FICTICIO.
    testnet_css = client.get("/testnet.css").text
    assert 'class="pm-pill pm-demo">DEMO</span>' in html
    assert 'class="pm-pill pm-demo">FICTICIO</span>' not in html
    for needle in ['.pm-item[data-venue="okx-demo"] { --acc:#7ee6ff; }', '.pm-item[data-venue="okx-real"], .pm-item[data-venue="binance-real"] { --acc:#ff9bab; }', '.pm-item[data-venue="binance-bt"] { --acc:#f4d078; }', '.pm-item[data-venue] .pm-copy strong { color:var(--acc); }', '.pm-item[data-venue] .pm-copy small { color:color-mix(in srgb,var(--acc) 72%,var(--faint)); }', 'html[data-theme="light"] .pm-item[data-venue="okx-demo"] { --acc:#076f8f; }', 'html[data-theme="light"] .pm-item[data-venue="okx-real"], html[data-theme="light"] .pm-item[data-venue="binance-real"] { --acc:#b02f48; }', 'html[data-theme="light"] .pm-item[data-venue="binance-bt"] { --acc:#765507; }']:
        assert needle in testnet_css, needle
    # v0.14.4: títulos de las seis vistas compartidos, tarjetas estables ante SSE
    # y menú de cuentas dentro del viewport en pantallas estrechas/bajas.
    assert "const VIEW_TITLES = {" in app_js
    for view in ['dashboard', 'config', 'activity', 'backtest', 'okx', 'testnet']:
        assert f"  {view}: ['" in app_js, view
    assert "const title = VIEW_TITLES[state.view] || VIEW_TITLES.dashboard;" in app_js
    assert "const title = VIEW_TITLES[view] || VIEW_TITLES.dashboard;" in app_js
    assert "titles[state.view]" not in app_js
    assert "renderChrome(data);\n  // El dashboard paper clásico fue retirado de la interfaz en v0.14.5." in app_js
    assert "renderChrome(data);\n  renderDashboard(data);" not in app_js
    assert "const host = $('ov-accounts');" in app_js and "host.dataset.cards !== cardSignature || host.children.length !== cards.length" in app_js
    assert "setCardText(card, '.ov-venue-state', x.status);" in app_js
    assert "if (menu.hidden || window.innerWidth > 700)" in app_js and "window.addEventListener('resize', positionPanelMenu)" in app_js
    assert "@media(max-width:700px){ .panel-menu { position:fixed; top:64px; right:12px; width:min(310px, calc(100vw - 24px)); max-height:calc(100vh - 76px); overflow-y:auto; overscroll-behavior:contain; }" in testnet_css
    assert "@media(max-height:600px){ .panel-menu { max-height:calc(100vh - 96px); overflow-y:auto; overscroll-behavior:contain; } }" in testnet_css
    # v0.14.5: retirado de la interfaz el paper clásico (hero, métricas, controles,
    # dashboard-grid, reinicio de cuenta y selector de modo). v0.29.0 retira
    # también el archivo paper de Actividad; el motor/API interna se conserva.
    for retired in ['id="btn-toggle"', 'id="btn-close-all"', 'id="btn-reset-account"', 'id="mode-dialog"', 'id="reset-fields"', 'class="hero-card"', 'class="metrics-grid"', 'class="dashboard-grid"']:
        assert retired not in html, retired
    for retired_fn in ['function renderDashboard(', 'function renderSparkline(', 'function recentTradeRow(', 'async function toggleBot(', 'async function closeAll(', 'async function resetAccount(', 'function openModeDialog(', 'function showModePanel(']:
        assert retired_fn not in app_js, retired_fn
    for retired_binding in ["$('btn-toggle').addEventListener", "$('btn-close-all').addEventListener", "$('btn-reset-account').addEventListener", "$('mode-option-demo').addEventListener", "$('mode-dialog').addEventListener"]:
        assert retired_binding not in app_js, retired_binding
    assert 'function askConfirm(' in app_js and 'function settleConfirm(' in app_js
    assert 'id="ov-accounts"' in html and 'id="price-chart"' in html and 'id="btn-refresh-activity"' in html
    for retired_activity in ('Historial paper (archivo)', 'id="trades-count"', 'id="all-trades-body"', 'id="all-trades-empty"', 'No hay operaciones paper archivadas.'):
        assert retired_activity not in html, retired_activity
    assert '/api/trades?limit=200' not in app_js and "await api('/api/logs?limit=200')" in app_js
    assert "renderLogs(logsData.logs || [], $('all-logs'))" in app_js
    assert 'Eventos del backend y registro operativo de las cuentas.' in html
    assert '.activity-grid { display: grid; grid-template-columns: minmax(0, 1fr);' in client.get("/styles.css").text
    assert 'Paper · Demo · Testnet · Real' not in html and 'DEMO · PAPER' not in html and 'Paper, Demo, Testnet' not in html
    assert "$id('market-tf')" not in chart_js
    # el lateral del feed público no debe sugerir una cuenta Binance conectada
    assert 'id="sidebar-feed-copy"' in html and 'Binance USDⓈ-M · público' not in html
    assert 'Mercado público activo' in app_js and 'Solo precios · no opera' in app_js
    # nomenclatura exacta de las cuatro cuentas en pestañas
    assert 'data-okx-venue="demo" role="tab" aria-selected="true">OKX - Demo</button>' in html
    assert 'data-binance-venue="bt" role="tab" aria-selected="true">Binance - Testnet</button>' in html
    # pestañas reales legibles: nombre corto + insignia separada
    assert 'data-binance-venue="real" role="tab" aria-selected="false">Binance - Cuenta Real <span>DINERO REAL</span>' in html
    assert 'data-okx-venue="real" role="tab" aria-selected="false">OKX - Cuenta Real <span>DINERO REAL</span>' in html
    # menú superior de panel y cuentas
    assert 'id="panel-menu"' in html and 'id="btn-mode-top"' in html and 'function closePanelMenu' in app_js
    for venue in ['okx-demo', 'okx-real', 'binance-bt', 'binance-real']: assert f'data-venue="{venue}"' in html
    # v0.13.5: el chip superior muestra la sección actual; no es un estado fijo «PANEL».
    assert 'id="top-mode-label">RESUMEN</span>' in html
    assert 'aria-label="Estás en Resumen. Abrir menú de panel y cuentas"' in html
    assert "const TOP_MENU_SECTIONS = { dashboard: 'Resumen', config: 'Parámetros', activity: 'Actividad', backtest: 'Backtest', okx: 'OKX', testnet: 'Binance' };" in app_js
    assert "function syncTopMenuLabel()" in app_js and "state.view = view;\n  syncTopMenuLabel();" in app_js
    # Solo syncTopMenuLabel accede al texto; los refrescos de estado no lo pisan con «PANEL».
    assert app_js.count("$('top-mode-label')") == 1
    assert '/brand/exchanges/okx.svg' in client.get("/sw.js").text
    # vista real Binance con confirmación y paneles separados
    assert 'id="bnbl-dashboard"' in html and 'id="bnbl-connect-form"' in html and 'id="bnbl-logs"' in html
    assert 'function renderBinanceLive' in app_js and '/api/binance-live/start' in app_js
    assert 'id="bnbl-connect-consent"' in html and 'realidad' not in html
    # animación viva del SVG decorativo, con reduced-motion
    css = client.get("/testnet.css").text
    for needle in ["@keyframes ovCandleLive", "@keyframes ovVolumeLive", "@keyframes ovRingPulse", "@keyframes ovScanLive", "prefers-reduced-motion:reduce"]: assert needle in css
    assert html.count('class="volbar"') == 38 and "ov-art-scan" in html and "last-ring ring-one" in html
    # barra inferior respeta safe-area y no tiene altura fija recortable
    assert ".sidebar { height:auto; min-height:65px; padding-bottom:calc(7px + env(safe-area-inset-bottom, 0px))" in css
    assert "padding-bottom:calc(100px + env(safe-area-inset-bottom, 0px))" in css
    # overlay de posición abierta en el gráfico real
    assert 'id="chart-position-banner"' in html and 'function drawPositionOverlay' in chart_js and 'function activeChartPositions' in chart_js
    assert "provider=" in chart_js and "setVisibleLogicalRange" in chart_js
    assert "if (!$id('auth-screen').hidden) return;" in chart_js


def test_chart_studio_mobile_viewer_active_menu_and_trade_history(client):
    html = client.get("/").text; app_js = client.get("/app.js").text; chart_js = client.get("/chart.js").text; css = client.get("/chart-studio.css").text; dictionary = client.get("/i18n-en.js").text
    # Visor dentro de la app: sin pestaña nueva, con cabecera fija y controles táctiles de zoom/cierre.
    assert 'id="snapshot-dialog"' in html and 'id="snapshot-close"' in html and 'id="snapshot-fit"' in html
    assert 'id="okx-snapshot-open" class="okx-snapshot-open">Ampliar captura</a>' in html
    assert 'id="okx-snapshot-link" target="_blank"' not in html and 'id="okxl-snapshot-link" target="_blank"' not in html
    for needle in ['function openSnapshotDialog', 'function closeSnapshotDialog', 'function bindSnapshotViewer', 'dialog.showModal()', 'resetSnapshotView(', "snapshotViewer.zoom + 0.25", "snapshot-dialog"]:
        assert needle in app_js, needle
    assert html.count('target="_blank" rel="noopener">Ver captura') == 0
    assert '.snapshot-dialog[open]' in css and '.snapshot-close' in css and 'height: 100dvh' in css and 'env(safe-area-inset-bottom' in css
    # El menú resalta la cuenta/entorno actual y devuelve el foco al cerrarse el visor.
    assert 'function syncPanelMenuSelection()' in app_js and "item.setAttribute('aria-current', 'true')" in app_js
    assert "syncPanelMenuSelection();\n  if (real)" in app_js and "if (open) syncPanelMenuSelection();" in app_js
    assert '.pm-item.active' in css and 'var(--acc, var(--mint))' in css
    # Resumen era un estilo destacado permanente; solo debe recibir ese fondo cuando está activo.
    testnet_css = client.get("/testnet.css").text
    assert ".pm-home { margin-bottom:6px; }" in testnet_css and ".pm-home { background:" not in testnet_css
    assert "@media (hover: none)" in css and ".pm-item:hover:not(.active)" in css
    # Estudio: más capas técnicas, herramientas avanzadas e historial en franja propia fuera de las velas.
    for indicator in ('ema200', 'keltner', 'stoch', 'atr', 'chart-trade-markers'):
        assert f'data-indicator="{indicator}"' in html or f'id="{indicator}"' in html, indicator
    for tool in ('channel', 'ray', 'vertical', 'position', 'btn-draw-redo', 'btn-chart-fullscreen', 'btn-chart-jump'):
        assert f'data-chart-tool="{tool}"' in html or f'id="{tool}"' in html, tool
    for needle in ['function atrValues', 'function keltner', 'function stochastic', 'function closedChartTrades', 'function renderTradeMarkers', 'function tradeDetailHtml', 'function syncTradeSelection', 'function positionTradeMarkers', 'timeToCoordinate(item.time)', 'data-trade-detail-close', 'aria-controls="trade-marker-detail"', "type === 'channel'", "type === 'position'", 'function redoDrawing', 'function focusLatestTrade']:
        assert needle in chart_js, needle
    assert 'createSeriesMarkers' not in chart_js and 'markerPlugin' not in chart_js
    for needle in ['const APP_TIMEZONE = \'America/Caracas\'', 'timeZone: APP_TIMEZONE', 'tickMarkFormatter: caracasTick', 'timeFormatter: caracasChartTime', 'Entrada · Caracas (GMT-4)', 'Salida · Caracas (GMT-4)']:
        assert needle in chart_js, needle
    for needle in ('id="trade-marker-rail"', 'id="trade-marker-track"', 'id="trade-marker-detail"', 'Elige un marcador para ver el detalle'):
        assert needle in html, needle
    for selector in ('.trade-marker-rail', '.trade-marker-track', '.trade-marker.active', '.trade-detail-card', '.trade-detail-evidence', '.trade-detail-link.primary'):
        assert selector in css, selector
    for entry in ('"Elige un marcador para ver el detalle":"Choose a marker to see details"', '"Detalle de la operación cerrada":"Closed trade details"', '"Las operaciones cerradas se numeran en la franja bajo las velas.":"Closed trades are numbered in the strip below the candles."'):
        assert entry in dictionary, entry
    assert 'const CACHE = \'desdibot-shell-v65\'' in client.get("/sw.js").text and "'/chart-studio.css'" in client.get("/sw.js").text
    for entry in ('"Canal":"Channel"', '"Rayo":"Ray"', '"Riesgo/Beneficio":"Risk/Reward"', '"Estudio técnico":"Technical studio"', '"Cerrar captura":"Close capture"'):
        assert entry in dictionary, entry
    # Tras el cierre se ofrecen dos evidencias separadas: la entrada inmutable y la revisión con el desarrollo.
    assert html.count('<th>Capturas</th>') == 2 and 'okx-snapshot-open okx-review-open' in app_js and 'okx-snapshot-open okx-entry-open' in app_js
    for needle in ['function tradeCaptureLinks', 't.review_url', 'Revisión al cierre', 'CAPTURA POSTERIOR AL CIERRE', 'api\\/okx(?:-live)?\\/(?:snapshots|reviews)\\/', "review: link.classList.contains('okx-review-open')", '!snapshotViewer.review ? 1.75 : 1']:
        assert needle in app_js, needle
    assert '.trade-captures .okx-review-open' in css and '.trade-captures .okx-entry-open' in css
    for entry in ('"Revisión al cierre":"Close review"', '"Capturas":"Snapshots"', '"Revisión al cierre · OKX - Demo":"Close review · OKX - Demo"'):
        assert entry in dictionary, entry


def test_okx_daily_risk_controls_use_losing_trades_and_capital_percentage(client):
    html = client.get("/").text; app_js = client.get("/app.js").text; css = client.get("/chart-studio.css").text; dictionary = client.get("/i18n-en.js").text
    for control in ('okx-max-losses', 'okx-loss-pct', 'okxl-max-losses', 'okxl-loss-pct'):
        assert f'id="{control}"' in html, control
    for old in ('okx-daily-loss', 'okx-max-trades', 'okxl-daily-loss', 'okxl-max-trades'):
        assert f'id="{old}"' not in html, old
    assert html.count('Máximo de operaciones perdedoras por día') >= 2 and html.count('% del capital') >= 2
    assert html.count('id="okx-max-losses"') == 1 and 'id="okx-max-losses" class="param-control" type="number" min="1" max="5" step="1"' in html
    assert 'id="okx-loss-pct" class="param-control" type="number" min="0.1" max="5" step="0.5"' in html
    for needle in ('function riskPolicySummary', "daily_loss_limit_pct: pct, max_losing_trades_per_day: maxLosses", "riskPolicySummary(risk, 'ficticios')", "riskPolicySummary(risk, 'reales')", 'capital de referencia', 'losing_trades_today'):
        assert needle in app_js, needle
    assert "const APP_TIMEZONE = 'America/Caracas'" in app_js and "timeZone: APP_TIMEZONE, timeZoneName: 'shortOffset'" in app_js
    assert 'Hoy (UTC)' not in app_js and 'Hoy (${APP_TZ_LABEL})' in app_js
    assert 'fmtTime(Date.parse(t.entry_time))' in app_js and 'fmtTime(Date.parse(t.exit_time))' in app_js
    assert '#okx-risk-form, #okxl-risk-form { grid-template-columns: 1fr 1fr; }' in css and '#okx-risk-form .btn, #okxl-risk-form .btn { grid-column: 1 / -1; justify-self: end; }' in css
    for entry in ('"Máximo de operaciones perdedoras por día":"Maximum losing trades per day"', '"Límite de pérdida diaria (% del capital)":"Daily loss limit (% of capital)"', '"pérdidas/día":"losses/day"'):
        assert entry in dictionary, entry


def test_supplied_logos_archived_and_derivatives_pwa_icons(client):
    originals = APP / "assets" / "brand" / "originals"
    expected_hashes = {
        "desdibot-wordmark-light.png": "9efd5a7edf10a0100cd98f23cc4e788b70d46e52986664ab385d3829a95f7123",
        "desdibot-wordmark-dark.png": "709e72b0320043420ba493f07b5f8c6e0fe714ddacae404f73acc72d0a67e754",
        "desdibot-monogram-light.png": "73cff01be993566f3240dc7e3167eccc76365128e6a7fb28edd8fba944b08498",
        "desdibot-monogram-dark.png": "c3e6525fc3c8f739b79ad9866487312d2c0f4fe628cff6582a927a51f6f7bdc2",
    }
    for name, digest in expected_hashes.items():
        original = originals / name
        assert original.is_file() and sha256(original.read_bytes()).hexdigest() == digest
    brand = APP / "static" / "brand"
    assert png_size(brand / "desdibot-wordmark-light.png") == (741, 128)
    assert png_size(brand / "desdibot-wordmark-dark.png") == (741, 128)
    assert png_size(brand / "desdibot-monogram-light.png") == (512, 512)
    assert png_size(brand / "desdibot-monogram-dark.png") == (512, 512)
    for theme in ["light", "dark"]:
        assert png_size(brand / f"favicon-{theme}.png") == (64, 64)
    icons = APP / "static" / "icons"
    assert png_size(icons / "icon-180.png") == (180, 180)
    assert png_size(icons / "icon-192.png") == (192, 192)
    assert png_size(icons / "icon-512.png") == (512, 512)
    assert not (icons / "favicon.svg").exists()
    assert (APP / "static" / "favicon.ico").read_bytes()[:4] == b"\x00\x00\x01\x00"
    manifest = client.get("/manifest.webmanifest").json()
    for icon in manifest["icons"]:
        assert client.get(icon["src"]).status_code == 200
        assert client.get(icon["src"]).headers["content-type"] == "image/png"


def test_english_locale_routes_assets_and_device_default(client):
    html = client.get("/").text
    for path in ("/en", "/en/"):
        response = client.get(path)
        assert response.status_code == 200 and response.headers["content-type"].startswith("text/html")
        assert 'id="btn-lang-auth"' in response.text and 'id="btn-lang"' in response.text
    assert html.count('id="btn-lang-auth"') == 1 and html.count('id="btn-lang"') == 1
    assert html.count('class="lang-toggle') == 2
    for expected in ['src="/locale-init.js?v=0.30.1"', 'src="/i18n-en.js?v=0.30.1"', 'src="/i18n.js?v=0.30.1"']:
        assert expected in html, expected
    locale = client.get("/locale-init.js").text
    assert "navigator.language" in locale and "location.replace('/en'" in locale
    assert "localStorage.getItem(key)" in locale and "document.cookie" in locale
    i18n = client.get("/i18n.js").text
    assert "window.DesDiI18nData" in i18n and "MutationObserver" in i18n
    assert "localStorage.setItem('desdibot_lang'" in i18n and "location.assign" in i18n
    dictionary = client.get("/i18n-en.js").text
    assert "window.DesDiI18nData =" in dictionary and '"Hola de nuevo":"Welcome back"' in dictionary
    assert '"Resumen":"Overview"' in dictionary and '"Guardar cambios":"Save changes"' in dictionary
    sw = client.get("/sw.js").text
    for asset in ("/en", "/locale-init.js", "/i18n.js", "/i18n-en.js"):
        assert f"'{asset}'" in sw, asset
    assert "const CACHE = 'desdibot-shell-v65'" in sw
    assert 'id="btn-lang"' in html and 'id="btn-lang-auth"' in html
    assert 'lang-toggle' in client.get("/theme.css").text


def test_web_push_pwa_controls_and_service_worker(client):
    html = client.get("/").text; app_js = client.get("/app.js").text; sw = client.get("/sw.js").text; css = client.get("/account.css").text; dictionary = client.get("/i18n-en.js").text
    for control in ('push-section', 'push-title', 'btn-push-enable', 'btn-push-test', 'btn-push-disable', 'push-status-label', 'push-help', 'push-device-note'):
        assert f'id="{control}"' in html, control
    for needle in ['function enablePush', 'function disablePush', 'function sendPushTest', 'function refreshPushStatus', '/api/push/subscribe', '/api/push/unsubscribe', '/api/push/test', 'PushManager', 'Notification.requestPermission()', 'applicationServerKey: pushKeyBytes', 'pushSubscriptionPayload', 'detachPushFromServer', "addEventListener('message'", 'desdibot:navigate']:
        assert needle in app_js, needle
    for needle in ["addEventListener('push'", 'showNotification(title, options)', "addEventListener('notificationclick'", 'clients.matchAll', 'client.postMessage', 'clients.openWindow']:
        assert needle in sw, needle
    for selector in ('.push-shell', '.push-dot', '.push-actions', '.push-device-note'):
        assert selector in css, selector
    for entry in ('"Enviar aviso de prueba":"Send test notification"', '"Avisos activos en este dispositivo.":"Notifications are active on this device."', '"No se pudo entregar el aviso. Vuelve a activar los avisos o revisa los permisos de notificaciones del sistema.":"Could not deliver the notification. Re-enable notifications or check system notification permissions."'):
        assert entry in dictionary, entry


def test_mobile_indicator_menu_countdown_and_theme_contrast_guards(client):
    html = client.get("/").text; chart_js = client.get("/chart.js").text; styles = client.get("/styles.css").text; theme = client.get("/theme.css").text; testnet = client.get("/testnet.css").text; dictionary = client.get("/i18n-en.js").text
    # Un ancestro con transform (aunque sea identidad por animation-fill-mode) atrapa position:fixed.
    # La animación de la vista no debe conservar el transform: el menú de indicadores debe quedar fijo al viewport.
    assert '.view { animation: view-in .26s ease; }' in styles and 'animation: view-in .26s ease both' not in styles
    for needle in ['id="candle-countdown"', 'id="candle-countdown-time"', 'class="price-countdown-price" id="chart-countdown-price"', 'aria-label="Precio actual y tiempo restante de la vela"']:
        assert needle in html, needle
    assert 'CIERRA EN</' not in html
    for needle in ['const TF_MS =', 'function formatCountdown', 'function tickCandleCountdown', 'function positionPriceCountdown', 'priceToCoordinate(last.close)', 'box.style.top =', 'const height = box.offsetHeight || 30;', 'Math.min(y - height / 2, host.clientHeight - height - 2)', "clockOffset = Number(data.fetched_at", 'window.setInterval(tickCandleCountdown, 250)', 'countdownTimer', "candle-countdown-time').textContent = '--:--:--'", "chart-countdown-price').textContent = '—'", 'priceLineVisible: true, priceLineColor: P.up, priceLineWidth: 1, priceLineStyle: L.LineStyle.Dotted,', 'lastValueVisible: false', 'DB.candle.applyOptions({ priceLineColor: direction === \'up\' ? P.up : P.down })', 'priceLineColor: last && last.close < last.open ? P.down : P.up']:
        assert needle in chart_js, needle
    for selector in ('.chart-price-countdown', '.chart-price-countdown[data-direction="down"]', '.chart-price-countdown .price-countdown-price', '.chart-price-countdown .price-countdown-time'):
        assert selector in styles, selector
    assert '.chart-price-countdown { position: absolute; right: 3px; z-index: 6;' in styles and 'background: #35d6a4;' in styles and 'color: #04241b;' in styles
    assert '.chart-price-countdown[data-direction="down"] { background: #ff7f8d; color: #2b0810; }' in styles
    for selector in ('html[data-theme="light"] .chart-price-countdown { color: #fff; background: #087f6c;', 'html[data-theme="light"] .chart-price-countdown[data-direction="down"] { background: #cf4258;'):
        assert selector in theme, selector
    # El chip activo tenía texto oscuro sobre fondo oscuro (#09261e sobre rgba verde) y 1.3:1.
    assert '.mode-chip.testnet-active { color: #dcfff6;' in testnet and '.mode-chip.testnet-active { color: #09261e;' not in testnet
    assert 'html[data-theme="light"] .mode-chip.testnet-active { color: #fff; background: #087f6c; }' in testnet
    assert 'html[data-theme="light"] #btn-mode-top[aria-expanded="true"] { color:#fff; background:#087f6c; border-color:#065f51;' in testnet
    assert 'html[data-theme="light"] .pm-icon.binance { color:#7a5100; }' in testnet
    assert '--faint: #819b91;' in styles and '--faint: #58756b;' in styles
    for entry in ('"Tiempo restante de la vela actual":"Time remaining in the current candle"', '"Precio actual y tiempo restante de la vela":"Current price and time remaining in candle"'):
        assert entry in dictionary, entry
