from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import patch

from smcdesk.okx import OkxExecutionAdapter
from smcdesk.storage import now_ms
from smcdesk.strategy import Bar
from smcdesk.timeutil import caracas_day_start_ms
from test_okx_service import KEY, PHRASE, SECRET, SimulatedOkxDemo, wire
from test_okx_live import SimulatedOkxLive, wire_live


def _closed(store, pnl: float, index: int, *, exit_ts: int | None = None) -> None:
    store.insert_okx_trade({"symbol": "BTC-USDT-SWAP", "side": -1, "qty": 0.1, "entry_price": 45000.0, "exit_price": 45000.0 - pnl * 10, "entry_ts": now_ms() - 120_000 - index, "exit_ts": exit_ts or now_ms() + index, "stop_price": 45500.0, "take_price": 43000.0, "gross_pnl": pnl, "fees": 0.0, "pnl": pnl, "r_multiple": pnl / 10.0, "reason": "SL/TP OKX", "entry_order_id": f"risk-test-{index}", "exit_order_id": "x", "config_version": 1})


def _wallet(store, value: float) -> None:
    store.update_okx_account(now_ms(), {"summary": {"wallet_balance": value}})


def test_okx_risk_api_defaults_percent_ceiling_and_anchor(app, client, authed):
    svc = wire(app, SimulatedOkxDemo())
    defaults = client.get("/api/okx", headers=authed).json()["risk"]
    assert defaults["daily_loss_limit_pct"] == 5.0 and defaults["max_losing_trades_per_day"] == 5
    assert "daily_loss_limit" not in defaults and "max_trades_per_day" not in defaults
    assert client.post("/api/okx/connect", headers=authed, json={"api_key": KEY, "api_secret": SECRET, "passphrase": PHRASE}).status_code == 200
    risk = client.get("/api/okx", headers=authed).json()["risk"]
    assert risk["capital_reference"] == 1000.0 and risk["daily_loss_limit_usdt"] == 50.0
    assert risk["loss_used"] == 0.0 and risk["remaining_loss_budget"] == 50.0 and risk["loss_limit_reached"] is False
    r = client.patch("/api/okx/settings", headers=authed, json={"daily_loss_limit_pct": 4.0, "max_losing_trades_per_day": 3})
    assert r.status_code == 200, r.text
    risk = r.json()["risk"]; assert risk["daily_loss_limit_pct"] == 4.0 and risk["max_losing_trades_per_day"] == 3 and risk["daily_loss_limit_usdt"] == 40.0
    assert svc.store.get_meta("okx_daily_loss_limit_pct") == "4.0" and svc.store.get_meta("okx_max_losing_trades_per_day") == "3"
    for bad in ({"daily_loss_limit_pct": 5.01, "max_losing_trades_per_day": 5}, {"daily_loss_limit_pct": 0, "max_losing_trades_per_day": 5}, {"daily_loss_limit_pct": 5, "max_losing_trades_per_day": 6}, {"daily_loss_limit_pct": 5, "max_losing_trades_per_day": 0}):
        assert client.patch("/api/okx/settings", headers=authed, json=bad).status_code == 422, bad
    # El contrato antiguo de USDT fijos ya no puede modificar el riesgo de OKX.
    assert client.patch("/api/okx/settings", headers=authed, json={"daily_loss_limit": 99999, "max_trades_per_day": 100}).status_code == 422


def test_okx_risk_counts_only_losing_trades_and_uses_reference_capital(app, client, authed):
    svc = wire(app, SimulatedOkxDemo()); assert client.post("/api/okx/connect", headers=authed, json={"api_key": KEY, "api_secret": SECRET, "passphrase": PHRASE}).status_code == 200
    day = caracas_day_start_ms(now_ms()); svc.store.set_meta("okx_risk_anchor_day", str(day)); svc.store.set_meta("okx_risk_anchor_capital", "10000")
    _wallet(svc.store, 9700.0)
    for i, pnl in enumerate((-50.0, -30.0, -20.0)): _closed(svc.store, pnl, i)
    _closed(svc.store, 25.0, 3)
    risk = svc._risk()
    assert risk["losing_trades_today"] == 3 and risk["trades_today"] == 4 and risk["remaining_losing_trades"] == 2
    assert risk["loss_used"] == 300.0 and risk["remaining_loss_budget"] == 200.0 and risk["daily_loss_limit_usdt"] == 500.0
    assert risk["loss_pct_used"] == 3.0 and risk["loss_limit_reached"] is False and risk["losing_trades_limit_reached"] is False
    assert svc._risk_allows() == (True, "")
    # La ganancia no cuenta como operación perdedora; el quinto cierre negativo sí alcanza el máximo aunque quede margen monetario.
    _closed(svc.store, -5.0, 4); _closed(svc.store, -5.0, 5); _wallet(svc.store, 9680.0)
    risk = svc._risk()
    assert risk["losing_trades_today"] == 5 and risk["trades_today"] == 6 and risk["loss_used"] == 320.0
    assert risk["loss_limit_reached"] is False and risk["losing_trades_limit_reached"] is True and risk["remaining_loss_budget"] == 180.0
    allowed, why = svc._risk_allows(); assert allowed is False and "5 operaciones perdedoras" in why


def test_okx_risk_percentage_cap_blocks_before_five_losses_and_anchor_stays_fixed(app, client, authed):
    svc = wire(app, SimulatedOkxDemo()); assert client.post("/api/okx/connect", headers=authed, json={"api_key": KEY, "api_secret": SECRET, "passphrase": PHRASE}).status_code == 200
    day = caracas_day_start_ms(now_ms()); svc.store.set_meta("okx_risk_anchor_day", str(day)); svc.store.set_meta("okx_risk_anchor_capital", "10000")
    _wallet(svc.store, 9500.0); _closed(svc.store, -300.0, 1); _closed(svc.store, -200.0, 2)
    risk = svc._risk()
    assert risk["losing_trades_today"] == 2 and risk["loss_limit_reached"] is True and risk["losing_trades_limit_reached"] is False
    assert risk["loss_used"] == 500.0 and risk["remaining_loss_budget"] == 0.0 and risk["loss_pct_used"] == 5.0
    allowed, why = svc._risk_allows(); assert allowed is False and "límite de pérdida diaria" in why and "5.00 %" in why
    # El ancla del día no baja al perder capital; recién se renueva con el nuevo día UTC.
    svc._remember_daily_capital(9500.0, now_ms()); assert float(svc.store.get_meta("okx_risk_anchor_capital")) == 10000.0
    svc._remember_daily_capital(9500.0, now_ms() + 86_400_000); assert float(svc.store.get_meta("okx_risk_anchor_capital")) == 9500.0


def test_okx_entry_is_skipped_if_worst_case_with_fees_would_exceed_remaining_daily_budget(app, client, authed):
    ex = SimulatedOkxDemo(); svc = wire(app, ex)
    assert client.post("/api/okx/connect", headers=authed, json={"api_key": KEY, "api_secret": SECRET, "passphrase": PHRASE}).status_code == 200
    assert client.post("/api/okx/start", headers=authed).status_code == 200
    _closed(svc.store, -42.0, 1); _wallet(svc.store, 1000.0)
    bar = Bar(1797701400000, 47000.0, 47100.0, 46900.0, 47000.0, 100.0); svc.history = [bar]; svc.history_inst = "BTC-USDT-SWAP"; svc.history_tf = "15m"; info = svc.store.latest_config_info(); cfg = info["config"]
    sig = {"side": 1, "entry_ref": 47000.0, "sl": 46500.0, "tp": 48500.0, "risk_unit": 500.0, "bar_time": bar.t, "ob_time": 1}
    with patch("smcdesk.okx_service.scan_signals", return_value=[sig]): svc._on_closed_bar(bar, cfg, info, ex, OkxExecutionAdapter(ex))
    risk = svc._risk()
    assert risk["losing_trades_today"] == 1 and risk["loss_used"] == 42.0 and risk["remaining_loss_budget"] == 8.0 and risk["losing_trades_limit_reached"] is False
    logs = svc.store.logs(20); blocked = [x for x in logs if x["event"] == "okx.risk_block"]
    assert blocked and "presupuesto diario insuficiente" in blocked[0]["message"] and "comisiones" in blocked[0]["message"]
    assert ex.pos is None and svc.position is None and not any(x["event"] == "okx.trade_open" for x in logs)


def test_okx_live_risk_policy_is_separate_and_uses_same_percentage_cap(app, client, authed):
    svc = wire_live(app, SimulatedOkxLive())
    assert client.post("/api/okx-live/connect", headers=authed, json={"api_key": KEY, "api_secret": SECRET, "passphrase": PHRASE}).status_code == 200
    live = client.get("/api/okx-live", headers=authed).json()["risk"]
    assert live["daily_loss_limit_pct"] == 5.0 and live["max_losing_trades_per_day"] == 5 and live["capital_reference"] == 1000.0 and live["daily_loss_limit_usdt"] == 50.0
    r = client.patch("/api/okx-live/settings", headers=authed, json={"daily_loss_limit_pct": 3.5, "max_losing_trades_per_day": 2})
    assert r.status_code == 200, r.text
    live = r.json()["risk"]; assert live["daily_loss_limit_pct"] == 3.5 and live["max_losing_trades_per_day"] == 2 and live["daily_loss_limit_usdt"] == 35.0
    assert float(svc.base_store.get_meta("okx_live_okx_risk_anchor_capital")) == 1000.0
    demo = client.get("/api/okx", headers=authed).json()["risk"]
    assert demo["daily_loss_limit_pct"] == 5.0 and demo["max_losing_trades_per_day"] == 5 and demo["capital_reference"] == 0.0


def test_caracas_risk_day_starts_at_0400_utc_and_previous_night_loss_is_not_today(app, client, authed):
    moment = int(datetime(2026, 12, 22, 16, 14, tzinfo=timezone.utc).timestamp() * 1000)
    start = caracas_day_start_ms(moment)
    assert start == int(datetime(2026, 12, 22, 4, 0, tzinfo=timezone.utc).timestamp() * 1000)
    svc = wire(app, SimulatedOkxDemo()); assert client.post("/api/okx/connect", headers=authed, json={"api_key": KEY, "api_secret": SECRET, "passphrase": PHRASE}).status_code == 200
    # Cierre real: 22-dic 02:33 UTC = 21-dic 22:33 en Caracas; pertenece al día anterior.
    _closed(svc.store, -548.802687354, 1, exit_ts=1797906800711)
    svc.store.update_okx_account(moment, {"summary": {"wallet_balance": 49044.79902472223}})
    svc.store.set_meta("okx_risk_anchor_day", str(start)); svc.store.set_meta("okx_risk_anchor_capital", "49044.79902472223")
    with patch("smcdesk.okx_service.now_ms", return_value=moment):
        risk = svc._risk()
    assert risk["risk_timezone"] == "America/Caracas" and risk["risk_utc_offset"] == "-04:00"
    assert risk["capital_reference_day"] == str(start) and risk["capital_reference"] == 49044.79902472223
    assert risk["trades_today"] == 0 and risk["losing_trades_today"] == 0 and risk["loss_used"] == 0.0 and risk["remaining_loss_budget"] == 49044.79902472223 * 0.05
    assert risk["loss_limit_reached"] is False and risk["losing_trades_limit_reached"] is False
