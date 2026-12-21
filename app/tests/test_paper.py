from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from smcdesk.config import DEFAULTS
from smcdesk.service import ServiceError, TradingService
from smcdesk.storage import Storage, now_ms
from smcdesk.strategy import Bar


def make_service(tmp_path):
    s = TradingService(Storage(tmp_path / "paper.sqlite3"), auto_market=False)
    s.history_symbol, s.history_tf = "BTCUSDT", "15m"
    return s


def sig(side=1, ref=100.0, risk=1.0, sl=None, tp=None, bar_time=None):
    if sl is None:
        sl = ref - risk if side == 1 else ref + risk
    if tp is None:
        tp = ref + 3 * risk if side == 1 else ref - 3 * risk
    return {"bar_time": now_ms() if bar_time is None else bar_time, "side": side, "entry_ref": ref, "sl": sl, "tp": tp, "risk_unit": risk, "ob_time": 1234}


def open_at(service, signal):
    cfg = service.store.latest_config_info()["config"]
    service._open_position(signal, cfg, service.store.latest_config_info())
    return service.position


def test_initial_account_and_start_stop_are_idempotent(tmp_path):
    s = make_service(tmp_path)
    snap = s.snapshot()
    assert snap["app"]["mode"] == "PAPER"
    assert snap["account"]["initial_capital"] == 200.0 and snap["account"]["equity"] == 200.0
    assert snap["bot"]["status"] == "stopped_flat" and s.position is None
    s.start_bot(); s.start_bot()
    assert s.snapshot()["bot"]["status"] == "running_flat"
    assert sum(x["event"] == "control.start" for x in s.store.logs()) == 1
    s.stop_bot()
    assert s.snapshot()["bot"]["status"] == "stopped_flat"
    s.store.close()


def test_long_risk_sizing_snapshot_edit_and_stop_loss(tmp_path):
    s = make_service(tmp_path)
    s.market["price"] = 100.0
    s.start_bot()
    pos = open_at(s, sig())
    assert pos["qty"] == pytest.approx(2.0)  # riesgo 2 USD / 1 USD por unidad; tope 5x da 10
    assert pos["entry_price"] == pytest.approx(100.10)  # 1 tick adverso de 0,1 USDT
    assert pos["stop_price"] == pytest.approx(99.0) and pos["take_price"] == pytest.approx(103.0)
    snap_open = s.snapshot()
    assert snap_open["account"]["realized_pnl"] == pytest.approx(0.0)
    assert snap_open["account"]["fees_paid"] > 0
    assert snap_open["account"]["unrealized_pnl"] == pytest.approx((100.0 - 100.10) * 2.0)
    version_before = pos["config_version"]
    # Un cambio guardado mientras hay posición no toca su snapshot ni su stop.
    import asyncio
    asyncio.run(s.update_config({"riesgoPct": 2.0}))
    assert s.position["config_version"] == version_before
    assert json.loads(s.position["config_json"])["riesgoPct"] == 1.0
    pub = s.config_public()
    assert pub["pending_for_next_trade"] is True and pub["pending_changed_keys"] == ["riesgoPct"]
    s.ingest_kline({"s": "BTCUSDT", "i": "15m", "t": s.last_closed_ts + 1, "o": "100", "h": "100", "l": "99", "c": "99", "v": "1", "x": False})
    assert s.position is None
    trade = s.store.trades()[0]
    assert trade["reason"] == "SL" and trade["side"] == 1
    assert trade["exit_price"] == pytest.approx(98.90)
    assert trade["gross_pnl"] == pytest.approx(-2.40)
    assert trade["fees"] == pytest.approx(0.10010 + 0.09890)
    assert trade["pnl"] == pytest.approx(-2.599)
    assert trade["r_multiple"] == pytest.approx(-2.599 / (2 * 1.0))
    assert json.loads(trade["config_json"])["riesgoPct"] == 1.0
    assert s.store.account()["balance"] == pytest.approx(197.401)
    # La orden siguiente (si se abre) usaría la versión nueva; la posición actual ya no existe.
    assert s.snapshot()["bot"]["status"] == "running_flat"
    s.store.close()


def test_long_take_profit_and_short_take_profit(tmp_path):
    s = make_service(tmp_path)
    s.market["price"] = 100.0
    open_at(s, sig())
    s.market["price"] = 103.0
    s.ingest_kline({"s": "BTCUSDT", "i": "15m", "t": s.last_closed_ts + 1, "o": "102", "h": "103", "l": "102", "c": "103", "v": "1", "x": False})
    t = s.store.trades()[0]
    assert t["reason"] == "TP" and t["exit_price"] == 103.0 and t["pnl"] > 0
    # Corto: SL encima, TP debajo; el slippage adverso baja el precio de entrada.
    s2 = make_service(tmp_path / "short")
    s2.market["price"] = 100.0
    pos = open_at(s2, sig(side=-1, risk=1.0, sl=101.0, tp=98.0))
    assert pos["entry_price"] == pytest.approx(99.90) and pos["qty"] == pytest.approx(2.0)
    s2.market["price"] = 98.0
    s2._process_tick(98.0, now_ms())
    tt = s2.store.trades()[0]
    assert tt["reason"] == "TP" and tt["exit_price"] == 98.0 and tt["pnl"] > 0
    s.store.close(); s2.store.close()


def test_break_even_updates_only_after_winning_bar_and_keeps_existing_stop(tmp_path):
    s = make_service(tmp_path)
    s.market["price"] = 100.0
    open_at(s, sig())
    import asyncio
    asyncio.run(s.update_config({"usarBE": True, "beR": 1.0, "beOff": 0.1}))
    # La operación abierta nació con usarBE=false: el cambio es para la próxima, no mueve este stop.
    s.market["price"] = 100.5
    s._handle_closed_bar(Bar(s.last_closed_ts + 1, 100, 101.1, 100, 100.5))
    assert s.position["stop_price"] == pytest.approx(99.0) and not s.position["be_moved"]
    # Cerramos esa operación manualmente y abrimos con la config nueva.
    s.close_all()
    s.ingest_kline({"s": "BTCUSDT", "i": "15m", "t": s.last_closed_ts + 1, "o": "100", "h": "105", "l": "100", "c": "101", "v": "1", "x": False})
    pos = open_at(s, sig())
    pos["opened_at"] = now_ms()
    s.store.save_position(pos)
    s._handle_closed_bar(Bar(s.last_closed_ts + 1, 101, 101.1, 100.5, 100.8))
    assert s.position["be_moved"] is True
    assert s.position["stop_price"] == pytest.approx(100.20)  # entrada real 100.10 + 0.1R de colchón
    # El stop BE se llena con slippage adverso y se etiqueta BE, no SL.
    s._process_tick(100.11, now_ms() + 10)
    assert s.store.trades()[0]["reason"] == "BE"
    s.store.close()


def test_time_exit_and_direction_gate_with_mocked_signal(tmp_path):
    s = make_service(tmp_path)
    s.market["price"] = 100.0
    open_at(s, sig())
    s.position["opened_at"] = now_ms() - 49 * 3600000
    s.store.save_position(s.position)
    s._process_tick(100.5, now_ms())
    tr = s.store.trades()[0]
    assert tr["reason"] == "Tiempo máx." and tr["exit_price"] == pytest.approx(100.40)
    s2 = make_service(tmp_path / "gate")
    s2.history = [Bar(s2.last_closed_ts or 1, 100, 100, 100, 100)]
    bar = Bar(s2.last_closed_ts + 1, 100, 101, 99, 100)
    s2.history.append(bar)
    with patch("smcdesk.service.scan_signals", return_value=[sig(side=-1, bar_time=bar.t)]):
        s2._handle_closed_bar(bar)
        assert s2.position is None  # detenido: no abre
        s2.start_bot()
        import asyncio
        asyncio.run(s2.update_config({"dirOp": "Solo largos"}))
        s2._handle_closed_bar(bar)
        assert s2.position is None
        asyncio.run(s2.update_config({"dirOp": "Ambas"}))
        s2._handle_closed_bar(bar)
        assert s2.position is not None and s2.position["side"] == -1
    s2.stop_bot()
    assert s2.snapshot()["bot"]["status"] == "stopped_in_position"
    s2.market["price"] = 99.0
    s2.close_all()
    assert s2.snapshot()["bot"]["status"] == "stopped_flat"
    assert s2.store.trades()[0]["reason"] == "Manual"
    s.store.close(); s2.store.close()


def test_position_and_bot_enabled_survive_restart_and_guard_reset(tmp_path):
    s = make_service(tmp_path)
    s.market["price"] = 100.0
    s.start_bot()
    open_at(s, sig())
    db = s.store.path
    s.store.close()
    s2 = TradingService(Storage(db), auto_market=False)
    assert s2.position is not None and s2.enabled is True
    assert s2.snapshot()["bot"]["status"] == "running_in_position"
    with pytest.raises(ServiceError):
        s2.reset_account()
    s2.market["price"] = 100.0
    s2.stop_bot()
    assert s2.snapshot()["bot"]["status"] == "stopped_in_position"
    # Detener no cierra por sí solo; los ticks siguen gestionando la posición.
    s2._process_tick(100.0 + 3, now_ms())
    assert s2.position is None and s2.store.trades()[0]["reason"] == "TP"
    s3 = s2.reset_account(250.0)
    assert s3["account"]["initial_capital"] == 250.0 and s3["account"]["equity"] == 250.0
    assert s3["account"]["realized_pnl"] == 0 and s3["stats"]["closed"] == 0
    assert s3["config"]["config"]["capital"] == 250.0
    assert s2.enabled is False and s2.position is None
    s2.store.close()


def test_capital_cannot_change_from_hot_config(tmp_path):
    import asyncio
    s = make_service(tmp_path)
    with pytest.raises(ServiceError) as e:
        asyncio.run(s.update_config({"capital": 500.0}))
    assert e.value.code == "reset_required"
    s.store.close()
