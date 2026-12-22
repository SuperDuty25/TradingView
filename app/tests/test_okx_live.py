from __future__ import annotations

import sqlite3
from unittest.mock import patch

from smcdesk.okx import OkxLiveClient
from smcdesk.okx_live_service import OkxLiveTradingService
from smcdesk.strategy import Bar
from smcdesk.okx import OkxExecutionAdapter
from test_okx_service import KEY, PHRASE, SECRET, SimulatedOkxDemo, review_bars


class SimulatedOkxLive(SimulatedOkxDemo):
    def __init__(self, perm="read_only,trade"):
        super().__init__(); self.perm = perm

    def _account_config(self): return {"perm": self.perm, "posMode": "net_mode"}


def wire_live(app, ex):
    app.state.okx_live.client_factory = lambda k, s, p: ex
    return app.state.okx_live


def test_live_client_never_sends_demo_header(monkeypatch):
    from smcdesk import okx as okx_module
    captured = {}
    class Response:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return b'{"code":"0","data":[]}'
    def fake_urlopen(req, timeout):
        captured["headers"] = {k.lower(): v for k, v in req.header_items()}; return Response()
    monkeypatch.setattr(okx_module.urllib.request, "urlopen", fake_urlopen)
    OkxLiveClient(KEY, SECRET, PHRASE)._request("GET", "/api/v5/account/balance", signed=True)
    assert "x-simulated-trading" not in captured["headers"] and "OK-ACCESS-SIGN" in " ".join(captured["headers"]).lower() or "ok-access-sign" in captured["headers"]
    assert "ok-access-sign" in captured["headers"]
    okx_module.OkxDemoClient(KEY, SECRET, PHRASE)._request("GET", "/api/v5/account/balance", signed=True)
    assert captured["headers"].get("x-simulated-trading") == "1"


def test_live_requires_trade_permission_and_explicit_confirmation_then_uses_own_tables(app, client, authed):
    ex = SimulatedOkxLive("read_only"); svc = wire_live(app, ex)
    assert client.get("/api/okx-live", headers=authed).json()["connected"] is False
    assert client.get("/api/okx", headers=authed).json()["connected"] is False
    r = client.post("/api/okx-live/connect", headers=authed, json={"api_key": KEY, "api_secret": SECRET, "passphrase": PHRASE})
    assert r.status_code == 409 and r.json()["error"]["code"] == "okx_live_trade_permission_missing"
    db = sqlite3.connect(svc.base_store.path); assert db.execute("SELECT count(*) FROM okx_live_credentials").fetchone()[0] == 0; db.close()
    ex.perm = "read_only,trade"
    r = client.post("/api/okx-live/connect", headers=authed, json={"api_key": KEY, "api_secret": SECRET, "passphrase": PHRASE})
    assert r.status_code == 200, r.text
    assert r.json()["connected"] and r.json()["enabled"] is False and r.json()["provider"] == "okx_live"
    assert KEY not in r.text and SECRET not in r.text and PHRASE not in r.text
    assert client.post("/api/okx-live/start", headers=authed, json={}).status_code == 409
    assert client.get("/api/okx-live", headers=authed).json()["enabled"] is False
    r = client.post("/api/okx-live/start", headers=authed, json={"confirm_real": True})
    assert r.status_code == 200 and r.json()["enabled"] is True, r.text
    # Entrada real simulada: posición, OCO y snapshot en tablas live; OKX Demo intacto.
    bar = Bar(1797701400000, 47000.0, 47100.0, 46900.0, 47000.0, 100.0)
    svc.history = [Bar(bar.t-120000,46900.0,47070.0,46850.0,46950.0,80.0),Bar(bar.t-60000,46950.0,47120.0,46920.0,47020.0,110.0),bar]
    svc.history_inst = "BTC-USDT-SWAP"; svc.history_tf = "5m"; info = svc.store.latest_config_info(); cfg = {**info["config"], "chartTf": "5m"}
    sig = {"side": 1, "entry_ref": 47000.0, "sl": 46500.0, "tp": 48500.0, "risk_unit": 500.0, "bar_time": bar.t, "ob_time": 1}
    with patch("smcdesk.okx_service.scan_signals", return_value=[sig]): svc._on_closed_bar(bar, cfg, info, ex, OkxExecutionAdapter(ex))
    st = client.get("/api/okx-live", headers=authed).json(); p = st["position"]
    assert p and p["snapshot_url"].startswith("/api/okx-live/snapshots/") and ex.pos and len(ex.algos) == 1
    assert client.get(p["snapshot_url"], headers=authed).status_code == 200
    assert client.get("/api/okx").json()["connected"] is False
    db = sqlite3.connect(svc.base_store.path)
    assert db.execute("SELECT count(*) FROM okx_live_trades").fetchone()[0] == 0 and db.execute("SELECT count(*) FROM okx_live_position").fetchone()[0] == 1
    assert db.execute("SELECT count(*) FROM okx_position").fetchone()[0] == 0; db.close()
    # Reinicio: una instancia nueva desarma nuevas entradas pero conserva la posición para gestionarla.
    restarted = OkxLiveTradingService(svc.base_store, auto_market=False)
    assert restarted.enabled is False and restarted.position is not None
    assert "restart_disarmed" in " ".join(x["event"] for x in restarted.store.logs())


def test_live_close_requires_confirmation_and_disconnect_blocked_while_active(app, client, authed):
    ex = SimulatedOkxLive(); svc = wire_live(app, ex)
    assert client.post("/api/okx-live/connect", headers=authed, json={"api_key": KEY, "api_secret": SECRET, "passphrase": PHRASE}).status_code == 200
    assert client.post("/api/okx-live/start", headers=authed, json={"confirm_real": True}).status_code == 200
    assert client.delete("/api/okx-live", headers=authed).status_code == 409
    assert client.post("/api/okx-live/close-all", headers=authed, json={"confirm": False}).status_code == 409
    assert client.post("/api/okx-live/stop", headers=authed).status_code == 200
    assert client.delete("/api/okx-live", headers=authed).status_code == 200


def test_live_manual_close_saves_review_in_isolated_live_table(app, client, authed):
    ex = SimulatedOkxLive(); svc = wire_live(app, ex)
    assert client.post("/api/okx-live/connect", headers=authed, json={"api_key": KEY, "api_secret": SECRET, "passphrase": PHRASE}).status_code == 200
    assert client.post("/api/okx-live/start", headers=authed, json={"confirm_real": True}).status_code == 200
    bar = Bar(1797701400000, 47000.0, 47100.0, 46900.0, 47000.0, 100.0); svc.history = [bar]; svc.history_inst = "BTC-USDT-SWAP"; svc.history_tf = "5m"; info = svc.store.latest_config_info(); cfg = {**info["config"], "chartTf": "5m"}
    sig = {"side": 1, "entry_ref": 47000.0, "sl": 46500.0, "tp": 48500.0, "risk_unit": 500.0, "bar_time": bar.t, "ob_time": 1}
    with patch("smcdesk.okx_service.scan_signals", return_value=[sig]): svc._on_closed_bar(bar, cfg, info, ex, OkxExecutionAdapter(ex))
    with patch("smcdesk.okx_service.OkxReadOnlyMarket.review_window", side_effect=review_bars):
        r = client.post("/api/okx-live/close-all", headers=authed, json={"confirm": True})
    assert r.status_code == 200, r.text
    trade = r.json()["trades"][0]; assert trade["review_url"].startswith("/api/okx-live/reviews/") and (trade["snapshot_url"] is None or trade["snapshot_url"].startswith("/api/okx-live/snapshots/"))
    review = client.get(trade["review_url"], headers=authed)
    assert review.status_code == 200 and review.headers["content-type"].startswith("image/svg+xml") and "CIERRE MANUAL".encode() in review.content
    db = sqlite3.connect(svc.base_store.path)
    assert db.execute("SELECT count(*) FROM okx_live_trade_reviews").fetchone()[0] == 1 and db.execute("SELECT count(*) FROM okx_trade_reviews").fetchone()[0] == 0
    db.close()
