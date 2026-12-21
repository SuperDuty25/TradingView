from __future__ import annotations

import xml.etree.ElementTree as ET
from unittest.mock import patch

from smcdesk.okx import OkxExecutionAdapter
from smcdesk.snapshots import render_entry_snapshot
from smcdesk.strategy import Bar
from test_okx_service import KEY, PHRASE, SECRET, SimulatedOkxDemo, wire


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
    closed = client.post("/api/okx/close-all", headers=authed, json={"confirm": True})
    assert closed.status_code == 200, closed.text
    trade = closed.json()["trades"][0]; assert trade["snapshot_url"] == p["snapshot_url"]
    client.cookies.clear()
    assert client.get(p["snapshot_url"]).status_code == 401