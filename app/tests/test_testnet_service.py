from __future__ import annotations

from pathlib import Path
import json
import sqlite3
import sys
import time
from unittest.mock import patch

import pytest

from smcdesk.service import ServiceError
from smcdesk.strategy import Bar
from smcdesk.testnet import TestnetExecutionAdapter
from smcdesk.testnet_service import TestnetTradingService

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_testnet_execution import SimulatedTestnetExchange

KEY = "TESTNETKEY1234567890ABCD"
SECRET = "TESTNETSECRET1234567890ABCDEF"


def wire(app, ex):
    app.state.testnet.client_factory = lambda key, secret: ex
    app.state.store.set_meta("execution_provider", "binance")
    return app.state.testnet


def test_api_connect_encrypts_separately_and_controls_are_exclusive(app, client, authed):
    ex = SimulatedTestnetExchange(); svc = wire(app, ex)
    assert client.get("/api/testnet", headers=authed).json()["phase"] == "not_connected"
    assert client.post("/api/testnet/connect", json={"api_key": KEY, "api_secret": SECRET}).status_code == 403
    bad = client.post("/api/testnet/connect", headers=authed, json={"api_key": "corta", "api_secret": "x"})
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "invalid_credentials_input"
    r = client.post("/api/testnet/connect", headers=authed, json={"api_key": KEY, "api_secret": SECRET})
    assert r.status_code == 200, r.text
    data = r.json(); assert data["connected"] and data["api_key_hint"] == "••••ABCD" and data["phase"] == "idle"
    assert data["account"]["summary"]["wallet_balance"] == 200.0 and data["execution"]["money"] == "ficticio"
    assert KEY not in r.text and SECRET not in r.text
    db = sqlite3.connect(svc.store.path)
    enc = db.execute("SELECT api_key_enc,api_secret_enc FROM testnet_credentials").fetchone()
    assert KEY.encode() not in bytes(enc[0]) and SECRET.encode() not in bytes(enc[1])
    assert db.execute("SELECT count(*) FROM exchange_credentials").fetchone()[0] == 0
    db.close()
    r = client.post("/api/testnet/start", headers=authed); assert r.status_code == 200 and r.json()["enabled"] and r.json()["phase"] == "armed_flat"
    assert client.post("/api/control/start", headers=authed).status_code == 409
    assert client.delete("/api/testnet", headers=authed).status_code == 409
    r = client.post("/api/testnet/stop", headers=authed); assert r.status_code == 200 and not r.json()["enabled"]
    r = client.delete("/api/testnet", headers=authed); assert r.status_code == 200 and r.json()["phase"] == "not_connected"
    assert svc.store.testnet_credential_meta() is None
    assert client.get("/api/real-account", headers=authed).json()["connected"] is False


def test_settings_validate_and_persist_risk_limits(app, client, authed):
    ex = SimulatedTestnetExchange(); svc = wire(app, ex)
    client.post("/api/testnet/connect", headers=authed, json={"api_key": KEY, "api_secret": SECRET})
    r = client.patch("/api/testnet/settings", headers=authed, json={"daily_loss_limit": 2.5, "max_trades_per_day": 2})
    assert r.status_code == 200 and r.json()["risk"]["daily_loss_limit"] == 2.5 and r.json()["risk"]["max_trades_per_day"] == 2
    assert client.patch("/api/testnet/settings", headers=authed, json={"daily_loss_limit": 0, "max_trades_per_day": 2}).status_code == 422
    assert client.patch("/api/testnet/settings", headers=authed, json={"daily_loss_limit": 2.5, "max_trades_per_day": 0}).status_code == 422


def test_signal_opens_protected_position_and_close_all_records_estimated_trade(app, authed):
    ex = SimulatedTestnetExchange(); svc = wire(app, ex)
    svc.connect(KEY, SECRET); svc.start_bot()
    cfg_info = svc.store.latest_config_info(); cfg = cfg_info["config"]
    bar_t = 1797690000000; bar = Bar(bar_t, 47000.0, 47100.0, 46950.0, 47000.0, 100.0)
    svc.history = [bar]; svc.history_symbol = "BTCUSDT"; svc.history_tf = "15m"
    signal = {"side": 1, "entry_ref": 47000.0, "sl": 46500.0, "tp": 48500.0, "risk_unit": 500.0, "bar_time": bar_t, "ob_time": 123}
    with patch("smcdesk.testnet_service.scan_signals", return_value=[signal]):
        svc._on_closed_bar(bar, cfg, cfg_info, ex, TestnetExecutionAdapter(ex))
    assert svc.position is not None and svc.enabled
    public = svc.status(); assert public["phase"] == "running_in_position" and public["position"]["side_label"] == "LARGO"
    assert public["position"]["quantity"] == pytest.approx(0.004) and public["position"]["stop_price"] == 46500.0
    assert ex.orders["tn" + svc.position["base"][2:] + "-sl"]["close_position"] is True if False else any(o["type"] == "STOP_MARKET" and o["close_position"] for o in ex.orders.values())
    assert len(ex.open_orders("BTCUSDT")) == 2
    with pytest.raises(ServiceError) as exc:
        svc.close_all(confirmed=False)
    assert exc.value.code == "confirmation_required"
    ex.mark_price = 47200.0
    data = svc.close_all(confirmed=True)
    assert data["position"] is None and data["enabled"] is True and data["phase"] == "armed_flat"
    assert len(data["trades"]) == 1 and data["trades"][0]["reason"] == "Manual"
    trade = data["trades"][0]; assert trade["gross_pnl"] == pytest.approx((47200.0 - 47000.0) * 0.004)
    assert trade["fees"] == pytest.approx((47000.0 + 47200.0) * 0.004 * 0.05 / 100)
    assert data["risk"]["trades_today"] == 1
    assert ex.position("BTCUSDT") is None and ex.open_orders("BTCUSDT") == []


def test_exchange_stop_detected_as_sl_and_time_exit_is_recorded(app):
    ex = SimulatedTestnetExchange(); svc = TestnetTradingService(app.state.store); svc.client_factory = lambda key, secret: ex
    svc.connect(KEY, SECRET); svc.start_bot(); adapter = TestnetExecutionAdapter(ex)
    ex.mark_price = 47000.0
    plan = adapter.prepare_entry(symbol="BTCUSDT", side=1, entry_ref=47000.0, stop_price=46500.0, take_price=48500.0, equity=200.0, cfg={"apal": 5, "riesgoPct": 1.0, "enteras": False}, client_base="tnunittest0001")
    state = adapter.execute_entry(plan); state.update({"base": plan.client_base, "config_json": json.dumps(svc.store.latest_config_info()["config"]), "config_version": 1, "config_hash": "x", "risk_budget": 2.0, "signal_time": 1})
    svc.position = state; svc.store.save_testnet_position(state); svc.enabled = True
    stop = next(o for o in ex.orders.values() if o["type"] == "STOP_MARKET"); stop["status"] = "FILLED"; stop["avg_price"] = 46500.0; stop["executed_qty"] = 0.004; ex.position_value["BTCUSDT"] = 0.0
    svc._monitor_position(ex, adapter, int(time.time() * 1000))
    assert svc.position is None and svc.blocked_reason == "" and svc.enabled is True
    latest = svc.store.testnet_trades(1)[0]; assert latest["reason"] == "SL" and latest["exit_price"] == 46500.0 and latest["pnl"] < 0
    for order in ex.orders.values():
        if order["status"] == "NEW":
            order["status"] = "CANCELED"  # una protección closePosition restante se cancela al quedar plano
    # Segunda operación: el cierre por tiempo máximo debe enviar reduceOnly por el adaptador.
    ex.mark_price = 47000.0; ex.position_value["BTCUSDT"] = 0.0
    plan2 = adapter.prepare_entry(symbol="BTCUSDT", side=1, entry_ref=47000.0, stop_price=46500.0, take_price=48500.0, equity=200.0, cfg={"apal": 5, "riesgoPct": 1.0, "enteras": False}, client_base="tnunittest0002")
    state2 = adapter.execute_entry(plan2); state2.update({"base": plan2.client_base, "config_json": json.dumps(svc.store.latest_config_info()["config"]), "config_version": 1, "config_hash": "x", "risk_budget": 2.0, "signal_time": 2, "opened_at": 1})
    svc.position = state2; svc.store.save_testnet_position(state2)
    svc._monitor_position(ex, adapter, 1797700000000)
    assert svc.position is None and svc.store.testnet_trades(1)[0]["reason"] == "Tiempo máx."
    assert ex.position("BTCUSDT") is None


def test_restart_keeps_protected_position_but_unprotected_is_emergency_closed_and_blocked(app):
    ex = SimulatedTestnetExchange(); svc = TestnetTradingService(app.state.store); svc.client_factory = lambda key, secret: ex
    svc.connect(KEY, SECRET); svc.start_bot(); adapter = TestnetExecutionAdapter(ex)
    plan = adapter.prepare_entry(symbol="BTCUSDT", side=1, entry_ref=47000.0, stop_price=46500.0, take_price=48500.0, equity=200.0, cfg={"apal": 5, "riesgoPct": 1.0, "enteras": False}, client_base="tnrestart0001")
    state = adapter.execute_entry(plan); state.update({"base": plan.client_base, "config_json": json.dumps(svc.store.latest_config_info()["config"]), "config_version": 1, "config_hash": "x", "risk_budget": 2.0, "signal_time": 1})
    svc.position = state; svc.store.save_testnet_position(state); svc.enabled = True; svc.store.set_meta("testnet_enabled", "1")
    restarted = TestnetTradingService(app.state.store); restarted.client_factory = lambda key, secret: ex
    restarted._recover_startup()
    assert restarted.position is not None and restarted.enabled is True and restarted.blocked_reason == ""
    # Simular pérdida de una protección mientras estuvo caído.
    for o in ex.orders.values():
        if o["type"] == "TAKE_PROFIT_MARKET": o["status"] = "CANCELED"
    ex.mark_price = 47100.0
    restarted._recover_startup()
    assert restarted.position is None and restarted.blocked_reason == "protection_lost" and restarted.enabled is False
    assert ex.position("BTCUSDT") is None
    last = app.state.store.testnet_trades(1)[0]; assert last["reason"] == "Protección ausente"
    assert restarted.status()["phase"] == "blocked"


def test_daily_loss_and_trade_count_limits_block_new_signals(app):
    ex = SimulatedTestnetExchange(); svc = TestnetTradingService(app.state.store); svc.client_factory = lambda key, secret: ex
    svc.connect(KEY, SECRET); svc.start_bot(); svc.update_settings(daily_loss_limit=1.0, max_trades_per_day=1)
    now = int(time.time() * 1000)
    base = {"symbol": "BTCUSDT", "side": 1, "qty": 0.004, "entry_price": 47000.0, "exit_price": 46500.0, "entry_ts": now - 1000, "exit_ts": now, "stop_price": 46500.0, "take_price": 48500.0, "gross_pnl": -2.0, "fees": 0.0, "pnl": -2.0, "r_multiple": -1.0, "reason": "SL", "entry_order_id": "x", "exit_order_id": "y", "config_version": 1}
    svc.store.insert_testnet_trade(base)
    allowed, why = svc._risk_allows(); assert allowed is False and "pérdida diaria" in why
    assert svc.status()["risk"]["loss_limit_reached"] is True
    svc.update_settings(daily_loss_limit=100.0, max_trades_per_day=1)
    allowed, why = svc._risk_allows(); assert allowed is False and "máximo de 1" in why


def test_be_is_not_enabled_until_dynamic_stop_is_supported(app, client, authed):
    ex = SimulatedTestnetExchange(); svc = wire(app, ex); svc.connect(KEY, SECRET)
    cfg = svc.store.latest_config_info()["config"]
    svc.store.save_config({**cfg, "usarBE": True}, "test")
    with pytest.raises(ServiceError) as exc:
        svc.start_bot()
    assert exc.value.code == "testnet_be_unsupported" and not svc.enabled


def test_step_once_skips_historical_bars_and_trades_only_new_testnet_candle(app):
    store = app.state.store
    ex = SimulatedTestnetExchange()
    history = [Bar(1000, 47000.0, 47100.0, 46900.0, 47000.0, 100.0), Bar(2000, 47000.0, 47100.0, 46900.0, 47000.0, 100.0)]
    recent = [{"s": "BTCUSDT", "i": "15m", "t": 2000, "o": "47000", "h": "47100", "l": "46900", "c": "47000", "v": "100", "x": True}]
    svc = TestnetTradingService(store, client_factory=lambda key, secret: ex, fetch_history=lambda symbol, tf, limit: history, fetch_recent_fn=lambda symbol, tf, limit: recent)
    svc.connect(KEY, SECRET); svc.start_bot()
    sig_old = {"side": 1, "entry_ref": 47000.0, "sl": 46500.0, "tp": 48500.0, "risk_unit": 500.0, "bar_time": 2000, "ob_time": 1}
    with patch("smcdesk.testnet_service.scan_signals", return_value=[sig_old]):
        svc.step_once(now=1797691000000)
    assert svc.position is None and svc.history_symbol == "BTCUSDT" and len(svc.history) == 2
    assert store.get_meta("testnet_last_bar:BTCUSDT:15m") == "2000"
    # Llega una vela nueva cerrada; la anterior en formación no debe operarse.
    recent[:] = [
        {"s": "BTCUSDT", "i": "15m", "t": 2000, "o": "47000", "h": "47100", "l": "46900", "c": "47000", "v": "100", "x": True},
        {"s": "BTCUSDT", "i": "15m", "t": 3000, "o": "47000", "h": "47100", "l": "46900", "c": "47000", "v": "120", "x": True},
        {"s": "BTCUSDT", "i": "15m", "t": 4000, "o": "47000", "h": "47010", "l": "46990", "c": "47000", "v": "2", "x": False},
    ]
    sig_new = {"side": 1, "entry_ref": 47000.0, "sl": 46500.0, "tp": 48500.0, "risk_unit": 500.0, "bar_time": 3000, "ob_time": 2}
    with patch("smcdesk.testnet_service.scan_signals", return_value=[sig_new]) as scan:
        svc.step_once(now=1797692000000)
    assert scan.called and svc.position is not None and svc.position["signal_time"] == 3000
    assert store.get_meta("testnet_last_bar:BTCUSDT:15m") == "3000"
    assert len(svc.history) == 3 and svc.history[-1].t == 3000
    assert svc.market["connected"] is True and svc.market["price"] == 47000.0
    assert any(o["type"] == "STOP_MARKET" and o["close_position"] for o in ex.orders.values())
    assert any(o["type"] == "TAKE_PROFIT_MARKET" and o["close_position"] for o in ex.orders.values())
