from __future__ import annotations

import json
from unittest.mock import patch

import pytest

from smcdesk.storage import now_ms
from test_okx_service import KEY, PHRASE, SECRET, SimulatedOkxDemo, wire


OLD = {"symbol": "BTC-USDT-SWAP", "side": -1, "qty": 0.77, "entry_price": 44841.78, "exit_price": 45325.7, "entry_ts": 1797901502958, "exit_ts": 1797906802624, "stop_price": 45476.2, "take_price": 42900.3, "gross_pnl": -372.61839999999864, "fees": 34.71447980000001, "pnl": -407.33287979999864, "r_multiple": -0.8338383720563659, "reason": "SL/TP OKX", "entry_order_id": "4207695673058127873", "exit_order_id": "4207695686848999425", "config_version": 2}
EXPECTED = {"exit_price": 45325.7, "exit_ts": 1797906802624, "gross_pnl": -372.61839999999864, "fees": 34.71447980000001, "pnl": -407.33287979999864, "r_multiple": -0.8338383720563659}
# Datos autoritativos de OKX Demo positions-history para cTime=1797901502958 (short BTC-USDT-SWAP).
EXCHANGE = {"closeAvgPx": "45509.3352051948051948", "pnl": "-514.017508", "fee": "-34.785179354", "fundingFee": "0", "liqPenalty": "0", "realizedPnl": "-548.802687354", "uTime": "1797906800711", "openAvgPx": "44841.78", "closeTotalPos": "77"}
CORRECTED = {"exit_price": 45509.335205194805, "exit_ts": 1797906800711, "gross_pnl": -514.017508, "fees": 34.785179354, "pnl": -548.802687354, "r_multiple": -1.1234367813079704}


def test_trade_correction_uses_exchange_values_and_keeps_before_after_audit(app):
    store = app.state.okx.store; trade_id = store.insert_okx_trade(OLD)
    updated = store.correct_okx_trade_execution(trade_id, expected=EXPECTED, corrected=CORRECTED, source="OKX Demo positions-history cTime=1797901502958", note="La salida real de OKX fue 45509.335205; el registro anterior usó el cierre de vela 45325.70.")
    assert updated["id"] == trade_id and updated["exit_price"] == CORRECTED["exit_price"] and updated["exit_ts"] == CORRECTED["exit_ts"]
    assert updated["pnl"] == CORRECTED["pnl"] and updated["r_multiple"] == CORRECTED["r_multiple"] and updated["gross_pnl"] == CORRECTED["gross_pnl"] and updated["fees"] == CORRECTED["fees"]
    # Los datos del exchange concilian con la aritmética local del trade.
    assert float(EXCHANGE["realizedPnl"]) == updated["pnl"]
    assert float(EXCHANGE["realizedPnl"]) == pytest.approx(float(EXCHANGE["pnl"]) + float(EXCHANGE["fee"]))
    audit = store.okx_trade_corrections(trade_id); assert len(audit) == 1
    before = json.loads(audit[0]["before_json"]); after = json.loads(audit[0]["after_json"])
    assert before["exit_price"] == 45325.7 and before["pnl"] == OLD["pnl"] and before["exit_ts"] == OLD["exit_ts"]
    assert after["exit_price"] == CORRECTED["exit_price"] and after["pnl"] == CORRECTED["pnl"] and audit[0]["source"].startswith("OKX Demo positions-history")
    # Una segunda corrección con la misma expectativa antigua ya no coincide y no crea otra auditoría.
    with pytest.raises(ValueError, match="no coincide"): store.correct_okx_trade_execution(trade_id, expected=EXPECTED, corrected=CORRECTED, source="x", note="y")
    assert len(store.okx_trade_corrections(trade_id)) == 1
    store.clear_okx_journal(); assert store.okx_trade_corrections(trade_id) == [] and store.okx_trades() == []


def test_trade_correction_rejects_non_reconciling_values_without_writing(app):
    store = app.state.okx.store; trade_id = store.insert_okx_trade(OLD)
    with pytest.raises(ValueError, match="no concilia"): store.correct_okx_trade_execution(trade_id, expected=EXPECTED, corrected={**CORRECTED, "pnl": -400.0}, source="test", note="wrong")
    with pytest.raises(ValueError): store.correct_okx_trade_execution(trade_id, expected={**EXPECTED, "exit_price": 45509.0}, corrected=CORRECTED, source="test", note="wrong expected")
    with pytest.raises(ValueError): store.correct_okx_trade_execution(trade_id, expected=EXPECTED, corrected={**CORRECTED, "reason": "manual"}, source="test", note="field not allowed")
    row = store.okx_trades()[0]; assert row["exit_price"] == 45325.7 and row["pnl"] == OLD["pnl"] and store.okx_trade_corrections(trade_id) == []


def test_corrected_trade_and_anchor_recalculate_two_new_daily_limits(app, client, authed):
    svc = wire(app, SimulatedOkxDemo()); assert client.post("/api/okx/connect", headers=authed, json={"api_key": KEY, "api_secret": SECRET, "passphrase": PHRASE}).status_code == 200
    store = svc.store; trade_id = store.insert_okx_trade(OLD); wallet = 49044.79902472223
    store.update_okx_account(now_ms(), {"summary": {"wallet_balance": wallet}}); moment = 1797906801000  # 21-dic 22:33:21 en Caracas, mismo día de la operación
    svc._remember_daily_capital(wallet, moment, reset=True)
    with patch("smcdesk.okx_service.now_ms", return_value=moment): old = svc._risk()
    assert old["capital_reference"] == pytest.approx(49452.13190452) and old["loss_used"] == pytest.approx(407.33287979999864)
    store.correct_okx_trade_execution(trade_id, expected=EXPECTED, corrected=CORRECTED, source="OKX Demo positions-history", note="auditoría")
    svc._remember_daily_capital(wallet, moment, reset=True)  # el ancla se reconstruye con la pérdida real ya corregida
    with patch("smcdesk.okx_service.now_ms", return_value=moment): risk = svc._risk()
    assert risk["realized_pnl_today"] == pytest.approx(-548.802687354) and risk["loss_used"] == pytest.approx(548.802687354)
    assert risk["capital_reference"] == pytest.approx(49593.60171207623) and risk["daily_loss_limit_usdt"] == pytest.approx(2479.6800856038115)
    assert risk["remaining_loss_budget"] == pytest.approx(1930.8773982498115) and risk["loss_pct_used"] == pytest.approx(1.1065997798267684)
    assert risk["losing_trades_today"] == 1 and risk["max_losing_trades_per_day"] == 5 and risk["loss_limit_reached"] is False and risk["losing_trades_limit_reached"] is False
    trade = client.get("/api/okx", headers=authed).json()["trades"][0]
    assert trade["exit_price"] == CORRECTED["exit_price"] and trade["exit_ts"] == CORRECTED["exit_ts"] and trade["pnl"] == CORRECTED["pnl"] and trade["r_multiple"] == CORRECTED["r_multiple"]
    assert trade["symbol"] == "BTC-USDT-SWAP" and trade["entry_price"] == 44841.78 and trade["qty"] == 0.77 and trade["reason"] == "SL/TP OKX"
