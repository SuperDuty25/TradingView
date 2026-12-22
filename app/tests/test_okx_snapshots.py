from __future__ import annotations

import xml.etree.ElementTree as ET
from unittest.mock import patch

from smcdesk.okx import OkxExecutionAdapter
from smcdesk.snapshots import render_entry_snapshot, render_trade_review, review_plan
from smcdesk.strategy import Bar
from test_okx_service import KEY, PHRASE, SECRET, SimulatedOkxDemo, review_bars, wire


def _bars(last_t):
    return [Bar(last_t - 120000, 46900.0, 47070.0, 46850.0, 46950.0, 80.0), Bar(last_t - 60000, 46950.0, 47120.0, 46920.0, 47020.0, 110.0), Bar(last_t, 47020.0, 47130.0, 46900.0, 47000.0, 95.0)]


def test_render_entry_snapshot_is_valid_svg_and_escapes_text():
    bars = _bars(1797701400000)
    svg = render_entry_snapshot(bars, inst_id="BTC-USDT-SWAP", timeframe="5m", side=1, entry=47000.0, stop=46500.0, take=48500.0, signal_time=bars[-1].t, opened_at=bars[-1].t + 3000, config_version=4)
    root = ET.fromstring(svg)
    assert root.tag.endswith("svg") and root.attrib["width"] == "1200"
    text = svg.decode("utf-8")
    for expected in ("BTC-USDT-SWAP", "LARGO", "ENTRADA 47,000.00", "SL 46,500.00", "TP 48,500.00", "Objetivo 3.00R", "SEÑAL", "Config v4"):
        assert expected in text, expected
    assert "GMT-4" in text and "horas de Caracas" in text and " UTC" not in text
    assert text.count('<rect x="') > len(bars) * 2
    assert b"<script" not in svg.lower()


def test_confirmed_entry_saves_snapshot_serves_authenticated_and_links_closed_trade(app, client, authed):
    ex = SimulatedOkxDemo(); svc = wire(app, ex)
    assert client.post("/api/okx/connect", headers=authed, json={"api_key": KEY, "api_secret": SECRET, "passphrase": PHRASE}).status_code == 200
    assert client.post("/api/okx/start", headers=authed).status_code == 200
    bar = Bar(1797701400000, 47000.0, 47100.0, 46900.0, 47000.0, 100.0)
    svc.history = _bars(bar.t); svc.history_inst = "BTC-USDT-SWAP"; svc.history_tf = "5m"
    info = svc.store.latest_config_info(); cfg = info["config"]; cfg = {**cfg, "chartTf": "5m"}
    sig = {"side": 1, "entry_ref": 47000.0, "sl": 46500.0, "tp": 48500.0, "risk_unit": 500.0, "bar_time": bar.t, "ob_time": 1}
    with patch("smcdesk.okx_service.scan_signals", return_value=[sig]): svc._on_closed_bar(bar, cfg, info, ex, OkxExecutionAdapter(ex))
    st = client.get("/api/okx", headers=authed).json(); p = st["position"]
    assert p and p["snapshot_id"] and p["snapshot_url"].startswith("/api/okx/snapshots/")
    r = client.get(p["snapshot_url"], headers=authed)
    assert r.status_code == 200 and r.headers["content-type"].startswith("image/svg+xml")
    assert r.content.startswith(b"<svg") and b"Captura de entrada" in r.content and ex.pos
    assert client.get("/api/okx/snapshots/no-existe", headers=authed).status_code == 404
    with patch("smcdesk.okx_service.OkxReadOnlyMarket.review_window", side_effect=review_bars):
        closed = client.post("/api/okx/close-all", headers=authed, json={"confirm": True})
    assert closed.status_code == 200, closed.text
    trade = closed.json()["trades"][0]; assert trade["snapshot_url"] == p["snapshot_url"]
    assert trade["review_url"].startswith("/api/okx/reviews/")
    review = client.get(trade["review_url"], headers=authed)
    assert review.status_code == 200 and review.headers["content-type"].startswith("image/svg+xml")
    assert b"Revisi\xc3\xb3n al cierre" in review.content and b"ENTRADA" in review.content and b"CIERRE MANUAL" in review.content
    original = client.get(p["snapshot_url"], headers=authed)
    assert b"Captura de entrada" in original.content and original.content != review.content
    client.cookies.clear()
    assert client.get(p["snapshot_url"]).status_code == 401
    assert client.get(trade["review_url"]).status_code == 401


def test_render_trade_review_shows_entry_stop_moment_and_more_candles():
    entry_ts, exit_ts = 1797901502958, 1797906800711
    timeframe, start_ms, end_ms = review_plan(entry_ts, exit_ts)
    assert timeframe == "1m" and start_ms <= entry_ts - 40 * 60_000 and end_ms == (exit_ts // 60_000) * 60_000
    bars = []
    for i, t in enumerate(range(start_ms, end_ms + 60_000, 60_000)):
        base = 44800 + (i % 37) * 14
        high = max(base + 88, 45565 if t == end_ms else base + 88)
        bars.append(Bar(t, base, high, base - 70, base + (23 if i % 2 else -21), 80 + i))
    svg = render_trade_review(bars, inst_id="BTC-USDT-SWAP", timeframe=timeframe, side=-1, entry=44841.78, stop=45476.2, take=42900.3, exit_price=45509.335205194805, entry_ts=entry_ts, exit_ts=exit_ts, reason="SL/TP OKX", trigger_kind="sl", pnl=-548.802687354, r_multiple=-1.123437, config_version=2)
    root = ET.fromstring(svg); assert root.tag.endswith("svg") and root.attrib["width"] == "1200"
    text = svg.decode("utf-8")
    for expected in ("Revisión al cierre", "CORTO", "ENTRADA · 21:05:02 GMT-4", "ENTRADA 21:05:02 GMT-4", "STOP LOSS EJECUTADO 22:33:20 GMT-4", "SL 45,476.20", "SALIDA 45,509.34", "ENTRADA 44,841.78", "−548,80 USDT · −1,12R", "DURACIÓN", "1 h 28 min 18 s", "129 velas 1m", "Horas de Caracas (GMT-4)", "horas reales del fill"):
        assert expected in text, expected
    assert " UTC" not in text and "21/12 20:25 GMT-4" in text
    assert b"<script" not in svg.lower() and text.count("<line x1=\"64.0\" y1=\"") >= 6
    estimate = render_trade_review(bars, inst_id="BTC-USDT-SWAP", timeframe="1m", side=-1, entry=44841.78, stop=45476.2, take=42900.3, exit_price=45325.7, entry_ts=entry_ts, exit_ts=exit_ts + 2000, reason="SL/TP OKX", pnl=-407.33, r_multiple=-0.83, exit_verified=False).decode("utf-8")
    assert "mejor estimación disponible" in estimate and "Horas de Caracas (GMT-4)" in estimate
