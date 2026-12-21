from __future__ import annotations

import sqlite3
from unittest.mock import patch

from smcdesk.binance_live_service import BinanceLiveClient, BinanceLiveTradingService
from smcdesk.strategy import Bar
from smcdesk.testnet import TestnetExecutionAdapter
from test_testnet_execution import SimulatedTestnetExchange

KEY = "BINANCELIVEKEY1234567890"
SECRET = "BINANCELIVESECRET1234567890"


def make_ex(perms=None):
    ex = SimulatedTestnetExchange()
    ex.api_key_permissions = lambda: perms if perms is not None else {"enableFutures": True, "enableWithdrawals": False, "enableReading": True}
    return ex


def wire(app, ex):
    app.state.binance_live.client_factory = lambda key, secret: ex
    return app.state.binance_live


def test_live_client_only_accepts_real_binance_host():
    for bad in ("http://fapi.binance.com", "https://testnet.binancefuture.com", "https://example.com"):
        try:
            BinanceLiveClient(KEY, SECRET, base_url=bad)
        except Exception as exc:
            assert getattr(exc, "code", "") == "invalid_live_host"
        else:
            raise AssertionError(f"host no permitido {bad}")


def test_permissions_are_checked_before_saving_any_credential(app, client, authed):
    ex = make_ex({"enableFutures": False, "enableWithdrawals": False}); svc = wire(app, ex)
    assert client.get("/api/binance-live", headers=authed).json()["provider"] == "binance_live"
    r = client.post("/api/binance-live/connect", headers=authed, json={"api_key": KEY, "api_secret": SECRET})
    assert r.status_code == 409 and r.json()["error"]["code"] == "binance_live_futures_permission_missing"
    ex.api_key_permissions = lambda: {"enableFutures": True, "enableWithdrawals": True}
    r = client.post("/api/binance-live/connect", headers=authed, json={"api_key": KEY, "api_secret": SECRET})
    assert r.status_code == 409 and r.json()["error"]["code"] == "binance_live_withdrawals_enabled"
    ex.api_key_permissions = lambda: {"enableFutures": True, "enableWithdrawals": False}
    original_snapshot = ex.account_snapshot
    ex.account_snapshot = lambda: {**original_snapshot(), "can_trade": False}
    r = client.post("/api/binance-live/connect", headers=authed, json={"api_key": KEY, "api_secret": SECRET})
    assert r.status_code == 409 and r.json()["error"]["code"] == "binance_live_trade_not_allowed"
    db = sqlite3.connect(svc.base_store.path)
    for table in ("binance_live_credentials", "testnet_credentials", "okx_live_credentials", "exchange_credentials"):
        assert db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0, table
    db.close()


def test_connect_is_isolated_from_testnet_and_requires_explicit_real_confirmation(app, client, authed):
    ex = make_ex(); svc = wire(app, ex)
    r = client.post("/api/binance-live/connect", headers=authed, json={"api_key": KEY, "api_secret": SECRET})
    assert r.status_code == 200, r.text
    data = r.json(); assert data["connected"] and data["enabled"] is False and data["phase"] == "idle"
    assert data["provider"] == "binance_live" and data["execution"]["money"] == "real"
    assert data["account"]["account_type"] == "Binance USDⓈ-M · Cuenta Real"
    assert data["phase_label"] == "Binance - Cuenta Real conectado · detenido"
    assert KEY not in r.text and SECRET not in r.text and data["api_key_hint"].endswith("7890")
    db = sqlite3.connect(svc.base_store.path)
    enc = db.execute("SELECT api_key_enc,api_secret_enc FROM binance_live_credentials").fetchone()
    assert KEY.encode() not in bytes(enc[0]) and SECRET.encode() not in bytes(enc[1])
    assert db.execute("SELECT count(*) FROM testnet_credentials").fetchone()[0] == 0
    assert db.execute("SELECT count(*) FROM okx_live_credentials").fetchone()[0] == 0
    assert db.execute("SELECT count(*) FROM exchange_credentials").fetchone()[0] == 0
    db.close()
    assert client.get("/api/testnet", headers=authed).json()["connected"] is False
    assert client.get("/api/binance-live/start", headers=authed).status_code in (404, 405)
    assert client.post("/api/binance-live/start", headers=authed, json={}).status_code == 409
    assert client.post("/api/binance-live/start", headers=authed, json={"confirm_real": False}).status_code == 409
    assert client.get("/api/binance-live", headers=authed).json()["enabled"] is False
    r = client.post("/api/binance-live/start", headers=authed, json={"confirm_real": True})
    assert r.status_code == 200 and r.json()["enabled"] is True and r.json()["phase"] == "armed_flat"
    assert r.json()["phase_label"] == "Binance - Cuenta Real · armado"
    # El proveedor Demo activo sigue siendo OKX; Binance Real no depende de ese selector.
    assert app.state.store.get_meta("execution_provider") == "okx"
    assert client.get("/api/testnet", headers=authed).json()["connected"] is False
    assert client.delete("/api/binance-live", headers=authed).status_code == 409
    assert client.post("/api/binance-live/stop", headers=authed).json()["enabled"] is False
    assert client.delete("/api/binance-live", headers=authed).status_code == 200


def test_signal_uses_binance_live_tables_and_close_is_recorded_only_there(app, client, authed):
    ex = make_ex(); svc = wire(app, ex)
    assert client.post("/api/binance-live/connect", headers=authed, json={"api_key": KEY, "api_secret": SECRET}).status_code == 200
    assert client.post("/api/binance-live/start", headers=authed, json={"confirm_real": True}).status_code == 200
    cfg_info = svc.store.latest_config_info(); cfg = cfg_info["config"]
    bar_t = 1797690000000; bar = Bar(bar_t, 47000.0, 47100.0, 46950.0, 47000.0, 100.0)
    svc.history = [bar]; svc.history_symbol = "BTCUSDT"; svc.history_tf = cfg["chartTf"]
    signal = {"side": 1, "entry_ref": 47000.0, "sl": 46500.0, "tp": 48500.0, "risk_unit": 500.0, "bar_time": bar_t, "ob_time": 123}
    with patch("smcdesk.testnet_service.scan_signals", return_value=[signal]):
        svc._on_closed_bar(bar, cfg, cfg_info, ex, TestnetExecutionAdapter(ex, venue_label="Binance Real"))
    assert svc.position is not None and ex.position("BTCUSDT") is not None
    data = svc.status(); assert data["provider"] == "binance_live" and data["enabled"] is True
    assert data["position"]["side_label"] == "LARGO" and data["position"]["stop_price"] == 46500.0
    assert any(o["type"] == "STOP_MARKET" and o["close_position"] for o in ex.orders.values())
    assert any(o["type"] == "TAKE_PROFIT_MARKET" and o["close_position"] for o in ex.orders.values())
    db = sqlite3.connect(svc.base_store.path)
    assert db.execute("SELECT count(*) FROM binance_live_position").fetchone()[0] == 1
    assert db.execute("SELECT count(*) FROM testnet_position").fetchone()[0] == 0
    events = [r[0] for r in db.execute("SELECT event FROM logs ORDER BY id DESC LIMIT 20").fetchall() if r[0].startswith("binance_live.")]
    assert any("trade_open" in e for e in events); db.close()
    assert client.post("/api/binance-live/close-all", headers=authed, json={"confirm": False}).status_code == 409
    ex.mark_price = 47200.0
    r = client.post("/api/binance-live/close-all", headers=authed, json={"confirm": True})
    assert r.status_code == 200, r.text
    out = r.json(); assert out["position"] is None and len(out["trades"]) == 1 and out["trades"][0]["reason"] == "Manual"
    db = sqlite3.connect(svc.base_store.path)
    assert db.execute("SELECT count(*) FROM binance_live_trades").fetchone()[0] == 1
    assert db.execute("SELECT count(*) FROM testnet_trades").fetchone()[0] == 0
    assert db.execute("SELECT count(*) FROM binance_live_position").fetchone()[0] == 0; db.close()


def test_restart_disarms_new_entries_but_keeps_existing_protected_position(app):
    ex = make_ex(); svc = BinanceLiveTradingService(app.state.store, auto_market=False, client_factory=lambda k, s: ex)
    svc.connect(KEY, SECRET); svc.start_bot(confirm_real=True)
    adapter = TestnetExecutionAdapter(ex, venue_label="Binance Real")
    plan = adapter.prepare_entry(symbol="BTCUSDT", side=1, entry_ref=47000.0, stop_price=46500.0, take_price=48500.0, equity=200.0, cfg={"apal": 5, "riesgoPct": 1.0, "enteras": False}, client_base="bnlive0001")
    state = adapter.execute_entry(plan); state.update({"base": plan.client_base, "config_json": "{}", "config_version": 1, "config_hash": "x", "risk_budget": 2.0, "signal_time": 1})
    svc.position = state; svc.store.save_testnet_position(state); svc.enabled = True; svc.store.set_meta("testnet_enabled", "1")
    restarted = BinanceLiveTradingService(app.state.store, auto_market=False, client_factory=lambda k, s: ex)
    assert restarted.enabled is False and restarted.position is not None
    assert "live_restart_disarmed" in " ".join(x["event"] for x in restarted.store.logs())
    assert svc.base_store.get_meta("testnet_enabled") != "1"
    assert app.state.store.get_meta("okx_live_okx_enabled") != "1"
