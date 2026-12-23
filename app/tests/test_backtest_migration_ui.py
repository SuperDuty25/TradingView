from __future__ import annotations


def test_backtest_migration_controls_are_visible_before_the_trade_table(client):
    html = client.get("/").text
    js = client.get("/app.js").text
    for control in ("bt-apply-panel", "bt-apply-hint", "bt-apply", "bt-go-config", "bt-apply-status"):
        assert f'id="{control}"' in html, control
    assert html.index('id="bt-apply-panel"') < html.index('class="panel bt-trades-panel"')
    assert "Aplicar a Parámetros" in html and "Usar estos parámetros en Demo o Real" in html
    assert "/api/backtest/apply" in js and "async function applyBacktestConfig()" in js
    assert "name !== 'capital'" in js
    assert "state.lastBacktest = res" in js
    assert "syncBacktestApplyState();" in js
    assert "if (state.backtestApplyBusy || state.backtestBusy) return;" in js
    # La interfaz explica las dos salvaguardas antes de ejecutar la migración.
    assert "No se copia el capital inicial" in html
    assert "No se copia el capital inicial ni se arma ninguna cuenta" in html


def test_backtest_select_values_do_not_depend_on_translation(client):
    html = client.get("/").text
    for option in (
        '<option value="Ninguno">Ninguno</option>',
        '<option value="Premium/Discount">Premium/Discount</option>',
        '<option value="Borde">Borde</option>',
        '<option value="Ambas">Ambas</option>',
        '<option value="Más conservador">Más conservador</option>',
    ):
        assert option in html, option


def test_english_dictionary_covers_backtest_migration(client):
    dictionary = client.get("/i18n-en.js").text
    for source, translation in {
        "Aplicar a Parámetros": "Apply to Parameters",
        "¿Usar los parámetros de este backtest?": "Use these backtest parameters?",
        "Parámetros aplicados": "Parameters applied",
        "Parámetros del backtest guardados en Configuración.": "Backtest parameters saved in Settings.",
        "Guardando parámetros…": "Saving parameters…",
    }.items():
        assert f'"{source}":"{translation}"' in dictionary, source


def test_mobile_navigation_uses_one_typography_and_a_legible_okx_wordmark(client):
    html = client.get("/").text
    css = client.get("/testnet.css").text
    svg = client.get("/brand/exchanges/okx.svg").text
    assert '.nav .nav-item[data-view="testnet"]' not in css
    assert ".nav .nav-item > span:not(.nav-exchange-logo):not(.testnet-nav-dot) { font-size:7px; line-height:1.5; letter-spacing:0; }" in css
    assert ".nav-item .nav-exchange-logo.okx { width:30px; height:18px; flex-basis:30px; margin:0 -6px; }" in css
    assert ".nav-item .nav-exchange-logo.okx { width:30px; height:15px; flex-basis:15px; margin:0; }" in css
    # El viewBox recorta el aire vertical del wordmark ancho sin deformar el trazado.
    assert 'viewBox="0 8.625 24 6.75"' in svg
    assert 'viewBox="0 0 24 24"' not in svg
    for word in ("Resumen", "Parámetros", "Actividad", "Backtest", "OKX", "Binance"):
        assert f"<span>{word}</span>" in html or f">{word}</span>" in html, word


def test_venue_tab_hover_never_replaces_the_active_background(client):
    css = client.get("/testnet.css").text
    assert ".venue-tab:not(.active):hover" in css
    assert ".venue-tab:hover {" not in css
    assert ".venue-tab.active {" in css and "background:linear-gradient(135deg,#7af0d2,#31cfa8)" in css
    assert ".venue-tab.active.venue-real" in css
