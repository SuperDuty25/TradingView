from __future__ import annotations

from decimal import Decimal
import sqlite3
import time
from unittest.mock import patch

import pytest

from smcdesk.okx import OkxError, OkxExecutionAdapter, OkxInstrumentRules
from smcdesk.strategy import Bar

KEY, SECRET, PHRASE = "OKXDEMOKEY123456", "OKXDEMOSECRET123456", "Passphrase1"


class SimulatedOkxDemo:
    __test__ = False

    def __init__(self):
        self.pos = None; self.algos = []; self.orders = {}; self.lev = None; self.price = 47000.0; self.n = 0; self.algo_result = {"state": "effective"}; self.closed_history = {}

    def instrument_rules(self, inst):
        return OkxInstrumentRules(inst, Decimal("0.01") if inst.startswith("BTC") else Decimal("0.1"), Decimal("1"), Decimal("0.01"), Decimal("0.01"), Decimal("35000"), Decimal("0.1"), 100)

    def position_mode(self): return "NET"
    def account_snapshot(self): return {"wallet_balance": 1000.0, "available_balance": 990.0, "unrealized_pnl": 0.0, "positions": [self.pos] if self.pos else []}
    def position(self, inst): return self.pos if self.pos and self.pos["inst_id"] == inst else None
    def open_orders(self, inst=None): return list(self.algos)
    def set_leverage(self, inst, lev): self.lev = lev; return {}

    def place_order(self, **kw):
        self.n += 1; cid = kw["client_order_id"]; q = float(kw["quantity"]); side = kw["side"]
        self.orders[cid] = {"order_id": str(self.n), "client_order_id": cid, "avg_price": self.price, "update_time": int(time.time() * 1000), "status": "filled"}
        if kw.get("reduce_only"):
            if self.pos: self.pos = None
        else:
            self.pos = {"symbol": kw["symbol"], "inst_id": kw["symbol"], "contracts": q * side, "amount": q * side * 0.01, "entry_price": self.price, "mark_price": self.price, "unrealized_pnl": 0, "leverage": self.lev, "margin_mode": "cross", "position_side": "net"}
        return self.orders[cid]

    def place_protection(self, **kw):
        a = {"kind": "algo", "symbol": kw["inst_id"], "inst_id": kw["inst_id"], "algo_id": "ALGO1", "order_id": "ALGO1", "client_order_id": kw["algo_client_id"], "type": "OCO", "status": "live", "quantity": float(kw["contracts"]), "stop_price": float(kw["stop_price"]), "take_price": float(kw["take_price"]), "side": "SELL" if kw["side"] < 0 else "BUY"}
        self.algos = [a]; return a

    def query_order(self, inst, cid):
        if cid in self.orders: return self.orders[cid]
        raise OkxError("no", "order_not_found", 404)
    def cancel_algo(self, inst, aid): self.algos = []
    def query_algo(self, inst, aid): return self.algo_result
    def position_history(self, inst, opened_at): return self.closed_history.get((inst, int(opened_at)))


def wire(app, ex):
    app.state.okx.client_factory = lambda k, s, p: ex
    return app.state.okx


def review_bars(inst_id, timeframe, start_ms, end_ms):
    """Ventana pública mínima para probar la revisión sin salir a Internet."""
    mid = (int(start_ms) + int(end_ms)) // 2
    return [Bar(int(start_ms), 47000.0, 47120.0, 46850.0, 47020.0, 80.0), Bar(mid, 47020.0, 47200.0, 46900.0, 47150.0, 110.0), Bar(int(end_ms), 47150.0, 47400.0, 46950.0, 47123.45, 95.0)]


def test_okx_contract_sizing_and_protected_roundtrip(app, client, authed):
    ex = SimulatedOkxDemo(); svc = wire(app, ex)
    assert client.get("/api/providers", headers=authed).json()["active"] == "okx"
    assert client.get("/api/providers", headers=authed).json()["providers"][1]["paused"] is True
    r = client.post("/api/okx/connect", headers=authed, json={"api_key": KEY, "api_secret": SECRET, "passphrase": PHRASE})
    assert r.status_code == 200, r.text
    data = r.json(); assert data["provider"] == "okx" and data["connected"] and data["account"]["summary"]["wallet_balance"] == 1000.0
    assert KEY not in r.text and SECRET not in r.text and PHRASE not in r.text
    db = sqlite3.connect(svc.store.path); enc = db.execute("SELECT api_key_enc,api_secret_enc,passphrase_enc FROM okx_credentials").fetchone()
    assert all(v.encode() not in bytes(e) for v, e in zip((KEY, SECRET, PHRASE), enc)); assert db.execute("SELECT count(*) FROM exchange_credentials").fetchone()[0] == 0; db.close()
    assert client.post("/api/okx/start", headers=authed).json()["phase"] == "armed_flat"
    bar = Bar(1797701400000, 47000.0, 47100.0, 46900.0, 47000.0, 100.0); svc.history = [bar]; svc.history_inst = "BTC-USDT-SWAP"; svc.history_tf = "15m"; info = svc.store.latest_config_info(); cfg = info["config"]
    sig = {"side": 1, "entry_ref": 47000.0, "sl": 46500.0, "tp": 48500.0, "risk_unit": 500.0, "bar_time": bar.t, "ob_time": 1}
    with patch("smcdesk.okx_service.scan_signals", return_value=[sig]): svc._on_closed_bar(bar, cfg, info, ex, OkxExecutionAdapter(ex))
    st = client.get("/api/okx", headers=authed).json(); assert st["phase"] == "running_in_position" and not st["blocked_reason"], st["logs"]
    p = st["position"]; assert p["contracts"] > 0 and abs(p["quantity"] - round(p["contracts"] * 0.01, 6)) < 1e-9 and p["algo_id"] == "ALGO1" and p["leverage"] == cfg["apal"]
    assert ex.pos and ex.pos["contracts"] == p["contracts"] and len(ex.algos) == 1 and ex.algos[0]["type"] == "OCO"
    assert ex.algos[0]["stop_price"] == 46500.0 and ex.algos[0]["take_price"] == 48500.0 and ex.lev == cfg["apal"]
    assert all(x not in str(st) for x in (KEY, SECRET, PHRASE))
    assert client.post("/api/okx/close-all", headers=authed, json={"confirm": False}).status_code == 409
    r = client.post("/api/okx/stop", headers=authed); assert r.json()["phase"] == "stopped_in_position"
    with patch("smcdesk.okx_service.OkxReadOnlyMarket.review_window", side_effect=review_bars):
        r = client.post("/api/okx/close-all", headers=authed, json={"confirm": True}); assert r.status_code == 200, r.text
    st = r.json(); assert st["position"] is None and st["trades"][0]["symbol"] == "BTC-USDT-SWAP" and ex.pos is None
    r = client.delete("/api/okx", headers=authed); assert r.status_code == 200, r.text
    assert r.json()["connected"] is False
    assert client.delete("/api/okx", headers=authed).status_code == 200


def test_okx_binance_remains_stored_and_paused(app, client, authed):
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from test_testnet_execution import SimulatedTestnetExchange
    exb = SimulatedTestnetExchange(); wire(app, exb)
    app.state.testnet.client_factory = lambda key, secret: exb
    r = client.post("/api/testnet/connect", headers=authed, json={"api_key": "TESTNETKEY1234567890ABCD", "api_secret": "TESTNETSECRET1234567890ABCDEF"})
    # Con OKX activo, Binance sigue siendo un adaptador accesible pero start está pausado.
    assert r.status_code == 200
    assert client.post("/api/testnet/start", headers=authed).status_code == 409
    assert client.post("/api/providers/switch", headers=authed, json={"provider": "binance"}).json()["active"] == "binance"
    assert client.post("/api/okx/connect", headers=authed, json={"api_key": KEY, "api_secret": SECRET, "passphrase": PHRASE}).status_code == 200
    # Cambiar proveedor con una cuenta conectada pero detenida conserva ambas credenciales y solo deja una activa.
    assert client.get("/api/providers", headers=authed).json()["providers"][0]["active"] is False
    assert client.get("/api/okx", headers=authed).json()["active_provider"] is False


def test_okx_short_is_managed_and_real_mismatch_is_not_logged_repeatedly(app, client, authed):
    """Regresión del incidente 2026-12-22: OKX devuelve pos negativo en net-mode para un corto."""
    ex = SimulatedOkxDemo(); svc = wire(app, ex)
    assert client.post("/api/okx/connect", headers=authed, json={"api_key": KEY, "api_secret": SECRET, "passphrase": PHRASE}).status_code == 200
    assert client.post("/api/okx/start", headers=authed).json()["phase"] == "armed_flat"
    bar = Bar(1797701400000, 47000.0, 47100.0, 46900.0, 47000.0, 100.0); svc.history = [bar]; svc.history_inst = "BTC-USDT-SWAP"; svc.history_tf = "15m"; info = svc.store.latest_config_info(); cfg = info["config"]
    sig = {"side": -1, "entry_ref": 47000.0, "sl": 47500.0, "tp": 45500.0, "risk_unit": 500.0, "bar_time": bar.t, "ob_time": 1}
    with patch("smcdesk.okx_service.scan_signals", return_value=[sig]): svc._on_closed_bar(bar, cfg, info, ex, OkxExecutionAdapter(ex))
    st = client.get("/api/okx", headers=authed).json(); p = st["position"]
    assert p and p["side"] == -1 and p["contracts"] == 2.0 and ex.pos["contracts"] == -2.0
    # El monitor debe comparar la magnitud observada con la registrada, conservando el signo solo para la dirección.
    svc._monitor_position(ex, OkxExecutionAdapter(ex), now=bar.t + 5000)
    assert not svc.blocked_reason and svc.enabled and svc.position
    # Un desajuste real sí bloquea; el mismo estado no debe generar un log por cada sondeo.
    ex.pos["contracts"] = -1.0
    svc._monitor_position(ex, OkxExecutionAdapter(ex), now=bar.t + 10000)
    svc._monitor_position(ex, OkxExecutionAdapter(ex), now=bar.t + 15000)
    assert svc.blocked_reason == "position_mismatch" and not svc.enabled and svc.position
    blocked = svc.store.conn.execute("SELECT count(*) FROM logs WHERE event='okx.blocked' AND level='error'").fetchone()[0]
    assert blocked == 1
    assert client.post("/api/okx/stop", headers=authed).status_code == 200


def test_okx_oco_close_records_real_exchange_execution_price(app, client, authed):
    ex = SimulatedOkxDemo(); svc = wire(app, ex)
    assert client.post("/api/okx/connect", headers=authed, json={"api_key": KEY, "api_secret": SECRET, "passphrase": PHRASE}).status_code == 200
    assert client.post("/api/okx/start", headers=authed).json()["phase"] == "armed_flat"
    bar = Bar(1797701400000, 47000.0, 47100.0, 46900.0, 47000.0, 100.0); svc.history = [bar]; svc.history_inst = "BTC-USDT-SWAP"; svc.history_tf = "15m"; info = svc.store.latest_config_info(); cfg = info["config"]
    sig = {"side": -1, "entry_ref": 47000.0, "sl": 47500.0, "tp": 45500.0, "risk_unit": 500.0, "bar_time": bar.t, "ob_time": 1}
    with patch("smcdesk.okx_service.scan_signals", return_value=[sig]): svc._on_closed_bar(bar, cfg, info, ex, OkxExecutionAdapter(ex))
    p = client.get("/api/okx", headers=authed).json()["position"]; opened = int(p["opened_at"])
    # El OCO se ejecutó al alza: el último cierre de vela (47000) ya no es el precio de salida real.
    ex.pos = None; ex.algos = []; ex.algo_result = {"state": "effective", "ordId": "CLOSE-ORD-1"}
    ex.closed_history[("BTC-USDT-SWAP", opened)] = {"instId": "BTC-USDT-SWAP", "cTime": str(opened), "uTime": str(opened + 9000), "closeAvgPx": "47123.45"}
    with patch("smcdesk.okx_service.OkxReadOnlyMarket.review_window", side_effect=review_bars):
        svc._monitor_position(ex, OkxExecutionAdapter(ex), now=opened + 30000)
    t = client.get("/api/okx", headers=authed).json()["trades"][0]
    expected_gross = (47123.45 - 47000.0) * 0.02 * -1
    expected_fees = (47000.0 + 47123.45) * 0.02 * 0.0005
    assert t["exit_price"] == pytest.approx(47123.45) and t["exit_ts"] == opened + 9000
    assert t["gross_pnl"] == pytest.approx(expected_gross) and t["fees"] == pytest.approx(expected_fees)
    assert t["pnl"] == pytest.approx(expected_gross - expected_fees) and t["r_multiple"] == pytest.approx((expected_gross - expected_fees) / 10.0)
    assert t["exit_order_id"] == "CLOSE-ORD-1" and t["reason"] == "SL/TP OKX"
    assert svc.position is None and not any(x["event"] == "okx.close_price_estimated" for x in svc.store.logs(20))


def test_okx_real_account_is_separate_encrypted_and_read_only(app, client, authed):
    class Reader:
        def fetch_readonly_account(self):
            return {"fetched_at": 1000, "position_mode": "net_mode", "summary": {"wallet_balance": 50.0, "available_balance": 40.0, "margin_balance": 50.0, "unrealized_pnl": 0.0}, "positions": [], "open_orders_count": 0}
    app.state.okx_real_account.client_factory = lambda k, s, p: Reader()
    assert client.post("/api/okx-real-account/connect", json={"api_key": KEY, "api_secret": SECRET, "passphrase": PHRASE}).status_code == 403
    r = client.post("/api/okx-real-account/connect", headers=authed, json={"api_key": KEY, "api_secret": SECRET, "passphrase": PHRASE})
    assert r.status_code == 200, r.text
    data = r.json(); assert data["connected"] and data["read_only"] is True and data["execution_enabled"] is False and data["account"]["summary"]["wallet_balance"] == 50.0
    assert all(x not in r.text for x in (KEY, SECRET, PHRASE)) and "method" not in data
    db = sqlite3.connect(app.state.store.path); enc = db.execute("SELECT api_key_enc,api_secret_enc,passphrase_enc FROM okx_real_credentials").fetchone()
    assert all(v.encode() not in bytes(e) for v, e in zip((KEY, SECRET, PHRASE), enc)); db.close()
    assert not hasattr(__import__("smcdesk.okx_real", fromlist=["OkxReadOnlyClient"]).OkxReadOnlyClient, "place_order")
    r = client.post("/api/okx-real-account/refresh", headers=authed); assert r.status_code == 200 and r.json()["connected"]
    r = client.delete("/api/okx-real-account", headers=authed); assert r.status_code == 200 and r.json()["connected"] is False


def test_1m_timeframe_and_50x_leverage_are_available():
    from smcdesk.config import DEFAULTS, INTERVALS, public_schema, validate_config
    assert INTERVALS["1m"] == 60
    schema = public_schema()
    def walk(o):
        if isinstance(o, dict):
            if o.get("name") == "chartTf": assert any(x["value"] == "1m" for x in o.get("options", []))
            if o.get("name") == "apal": assert o.get("max") == 50
            for v in o.values(): walk(v)
        elif isinstance(o, list):
            for v in o: walk(v)
    walk(schema)
    valid = validate_config({**DEFAULTS, "chartTf": "1m", "htfTf": "4h", "apal": 50})
    assert valid["chartTf"] == "1m" and valid["apal"] == 50
