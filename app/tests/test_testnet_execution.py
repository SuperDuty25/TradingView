from __future__ import annotations

from copy import deepcopy
from decimal import Decimal
import time

import pytest

from smcdesk.testnet import (
    BinanceTestnetClient, InstrumentRules, TestnetError, TestnetExecutionAdapter,
    TestnetOrderNotFound, _normalize_order, _rules_from_exchange_info, plain, round_to_step,
)


def rules(symbol="BTCUSDT"):
    if symbol == "ETHUSDT":
        return InstrumentRules(symbol, Decimal("0.01"), Decimal("0.001"), Decimal("0.001"), Decimal("10000"), Decimal("20"), 2, 3)
    return InstrumentRules(symbol, Decimal("0.10"), Decimal("0.0001"), Decimal("0.0001"), Decimal("120"), Decimal("50"), 2, 4)


class SimulatedTestnetExchange:
    """Exchange en memoria con la misma interfaz normalizada que usa el adaptador."""

    def __init__(self):
        self.mode = "ONE_WAY"
        self.mark_price = 47000.0
        self.fill_price = 47000.0
        self.leverage: dict[str, int] = {}
        self.margin_types: dict[str, str] = {}
        self.orders: dict[str, dict] = {}
        self.ids = 100
        self.position_value: dict[str, float] = {}
        self.protection_fail_types: set[str] = set()
        self.accept_then_timeout_suffix: set[str] = set()
        self.timeout_without_accept_suffix: set[str] = set()
        self.close_timeout_without_accept = False
        self.query_calls = 0
        self.cancel_calls = 0

    def instrument_rules(self, symbol):
        return rules(symbol)

    def account_snapshot(self):
        pos = self.position("BTCUSDT")
        return {"wallet_balance": 200.0, "available_balance": 190.0, "unrealized_pnl": 0.0, "positions": [pos] if pos else []}

    def position_mode(self):
        return self.mode

    def open_orders(self, symbol=None):
        return [deepcopy(o) for o in self.orders.values() if o["status"] == "NEW" and (symbol is None or o["symbol"] == symbol)]

    def position(self, symbol):
        amount = self.position_value.get(symbol, 0.0)
        if not amount:
            return None
        return {"symbol": symbol, "amount": amount, "entry_price": self.fill_price, "mark_price": self.mark_price, "unrealized_pnl": (self.mark_price - self.fill_price) * amount, "liquidation_price": 0.0, "leverage": self.leverage.get(symbol, 5), "margin_mode": "cross", "position_side": "BOTH"}

    def set_leverage(self, symbol, leverage):
        self.leverage[symbol] = leverage
        return {"symbol": symbol, "leverage": leverage}

    def ensure_cross_margin(self, symbol):
        self.margin_types[symbol] = "CROSSED"

    def query_order(self, symbol, client_order_id):
        self.query_calls += 1
        for order in self.orders.values():
            if order["symbol"] == symbol and order["client_order_id"] == client_order_id:
                return deepcopy(order)
        raise TestnetOrderNotFound()

    def place_order(self, *, symbol, side, order_type, quantity=None, stop_price=None, close_position=False, reduce_only=False, client_order_id):
        suffix = client_order_id.rsplit("-", 1)[-1]
        if suffix in self.timeout_without_accept_suffix:
            raise TestnetError("Timeout de prueba antes de aceptar.", "testnet_unreachable", 502, uncertain=True)
        if reduce_only and self.close_timeout_without_accept:
            raise TestnetError("Timeout de prueba cerrando.", "testnet_unreachable", 503, uncertain=True)
        if order_type in self.protection_fail_types:
            raise TestnetError("Protección rechazada por el simulador.", "protection_rejected", 409)
        assert client_order_id not in {o["client_order_id"] for o in self.orders.values()}
        self.ids += 1
        fill_price = self.mark_price if order_type == "MARKET" else 0.0
        executed = float(quantity) if order_type == "MARKET" and quantity is not None else 0.0
        order = {
            "symbol": symbol, "order_id": self.ids, "client_order_id": client_order_id,
            "side": "BUY" if side > 0 else "SELL", "type": order_type, "status": "FILLED" if order_type == "MARKET" else "NEW",
            "quantity": float(quantity or 0), "executed_qty": executed, "avg_price": fill_price,
            "stop_price": float(stop_price or 0), "reduce_only": reduce_only, "close_position": close_position,
            "update_time": int(time.time() * 1000),
        }
        if order_type == "MARKET":
            current = self.position_value.get(symbol, 0.0)
            signed_qty = executed * (1 if side > 0 else -1)
            if reduce_only:
                assert current and current * signed_qty < 0
                self.position_value[symbol] = current + signed_qty
                if abs(self.position_value[symbol]) < 1e-12:
                    self.position_value[symbol] = 0.0
            else:
                assert current == 0.0
                self.position_value[symbol] = signed_qty
                self.fill_price = self.mark_price
        self.orders[client_order_id] = order
        if suffix in self.accept_then_timeout_suffix and order_type == "MARKET":
            raise TestnetError("Timeout de prueba después de ejecutar.", "testnet_unreachable", 502, uncertain=True)
        return deepcopy(order)

    def cancel_all_orders(self, symbol):
        self.cancel_calls += 1
        for order in self.orders.values():
            if order["symbol"] == symbol and order["status"] == "NEW":
                order["status"] = "CANCELED"
        return {"code": 200, "msg": "success"}


def config(**overrides):
    base = {"apal": 5, "riesgoPct": 1.0, "enteras": False}
    base.update(overrides)
    return base


def make_plan(adapter, *, side=1, ref=47000.0, stop=46500.0, take=48500.0, equity=200.0):
    return adapter.prepare_entry(symbol="BTCUSDT", side=side, entry_ref=ref, stop_price=stop, take_price=take, equity=equity, cfg=config(), client_base="dbt-20261219-0001", meta={"bar_time": 1797690000000, "config_version": 7})


def test_exchange_rules_parse_precision_and_screen_real_testnet_values():
    payload = {"symbols": [{"symbol": "BTCUSDT", "status": "TRADING", "contractType": "PERPETUAL", "pricePrecision": 2, "quantityPrecision": 4, "filters": [
        {"filterType": "PRICE_FILTER", "tickSize": "0.10"}, {"filterType": "LOT_SIZE", "stepSize": "0.0001", "minQty": "0.0001", "maxQty": "1000"},
        {"filterType": "MARKET_LOT_SIZE", "stepSize": "0.0001", "minQty": "0.0001", "maxQty": "120"}, {"filterType": "MIN_NOTIONAL", "notional": "50"},
    ]}]}
    r = _rules_from_exchange_info(payload, "BTCUSDT")
    assert r.tick_size == Decimal("0.10") and r.step_size == Decimal("0.0001") and r.min_notional == Decimal("50") and r.max_qty == Decimal("120")
    assert plain(round_to_step("0.00456", r.step_size)) == "0.0045"
    with pytest.raises(TestnetError) as exc:
        _rules_from_exchange_info(payload, "ETHUSDT")
    assert exc.value.code == "symbol_not_found"
    with pytest.raises(TestnetError) as exc:
        BinanceTestnetClient("x", "y", base_url="https://fapi.binance.com")
    assert exc.value.code == "not_testnet"


def test_plan_respects_risk_leverage_rounding_and_minimum_notional():
    adapter = TestnetExecutionAdapter(SimulatedTestnetExchange())
    plan = make_plan(adapter, ref=47000.123, stop=46500.123, take=48500.123)
    assert plan.quantity == Decimal("0.0039")
    assert plan.leverage == 5 and plan.notional == Decimal("183.3004797")
    assert plan.expected_loss <= plan.risk_budget + Decimal("0.0000001")
    assert plan.stop_price == Decimal("46500.10") and plan.take_price == Decimal("48500.10")
    with pytest.raises(TestnetError) as exc:
        make_plan(adapter, equity=10.0)  # cantidad/notional por debajo del mínimo de BTCUSDT Testnet
    assert exc.value.code == "below_minimum"
    with pytest.raises(TestnetError) as exc:
        make_plan(adapter, stop=47500.0)  # stop al otro lado de la entrada
    assert exc.value.code == "invalid_signal"


def test_long_entry_sets_leverage_cross_and_both_protections_close_position():
    ex = SimulatedTestnetExchange()
    adapter = TestnetExecutionAdapter(ex)
    plan = make_plan(adapter)
    state = adapter.execute_entry(plan)
    assert state["phase"] == "OPEN_PROTECTED" and state["side_label"] == "LONG"
    assert state["quantity"] == 0.004 and state["entry_price"] == 47000.0 and state["config_base"] == plan.client_base
    assert ex.leverage["BTCUSDT"] == 5 and ex.margin_types["BTCUSDT"] == "CROSSED"
    assert ex.position("BTCUSDT")["amount"] == pytest.approx(0.004)
    market = ex.orders["dbt-20261219-0001-e"]
    assert market["type"] == "MARKET" and market["side"] == "BUY" and market["status"] == "FILLED" and not market["reduce_only"]
    for cid, typ, price in [("dbt-20261219-0001-sl", "STOP_MARKET", 46500.0), ("dbt-20261219-0001-tp", "TAKE_PROFIT_MARKET", 48500.0)]:
        order = ex.orders[cid]
        assert order["type"] == typ and order["side"] == "SELL" and order["stop_price"] == price
        assert order["status"] == "NEW" and order["close_position"] is True and order["reduce_only"] is False and order["quantity"] == 0
    assert {o["client_order_id"] for o in ex.open_orders("BTCUSDT")} == {"dbt-20261219-0001-sl", "dbt-20261219-0001-tp"}
    assert state["meta"] == {"bar_time": 1797690000000, "config_version": 7}


def test_short_entry_uses_buy_protections_and_risk_sizing():
    ex = SimulatedTestnetExchange(); ex.mark_price = 46950.0
    adapter = TestnetExecutionAdapter(ex)
    plan = make_plan(adapter, side=-1, ref=47000.0, stop=48000.0, take=45000.0)
    assert plan.quantity == Decimal("0.0020")  # riesgo2 USDT / distancia1000; cabe en 5x
    state = adapter.execute_entry(plan)
    assert state["side_label"] == "SHORT" and state["side"] == -1
    assert ex.position("BTCUSDT")["amount"] == pytest.approx(-0.002)
    assert all(ex.orders[cid]["side"] == "BUY" and ex.orders[cid]["close_position"] for cid in ("dbt-20261219-0001-sl", "dbt-20261219-0001-tp"))
    assert ex.orders["dbt-20261219-0001-sl"]["stop_price"] == 48000.0
    assert ex.orders["dbt-20261219-0001-tp"]["stop_price"] == 45000.0


def test_protection_failure_flattens_and_leaves_no_naked_position():
    ex = SimulatedTestnetExchange(); ex.protection_fail_types.add("TAKE_PROFIT_MARKET")
    adapter = TestnetExecutionAdapter(ex)
    with pytest.raises(TestnetError) as exc:
        adapter.execute_entry(make_plan(adapter))
    assert exc.value.code == "protection_failed"
    assert exc.value.details["cause"] == "protection_rejected" and exc.value.details["flatten"]["closed"] is True
    assert ex.position("BTCUSDT") is None and ex.open_orders("BTCUSDT") == []
    assert ex.cancel_calls >= 1
    closing = ex.orders["dbt-20261219-0001-close"]
    assert closing["type"] == "MARKET" and closing["reduce_only"] is True and closing["side"] == "SELL" and closing["status"] == "FILLED"


def test_failed_emergency_close_is_reported_as_uncertain_and_not_hidden():
    ex = SimulatedTestnetExchange(); ex.protection_fail_types.add("STOP_MARKET"); ex.close_timeout_without_accept = True
    adapter = TestnetExecutionAdapter(ex)
    with pytest.raises(TestnetError) as exc:
        adapter.execute_entry(make_plan(adapter))
    assert exc.value.code == "emergency_unconfirmed" and exc.value.uncertain is True
    assert exc.value.details["flatten_error"] == "close_uncertain"
    assert ex.position("BTCUSDT") is not None and ex.position("BTCUSDT")["amount"] == pytest.approx(0.004)


def test_entry_timeout_after_exchange_accept_queries_same_order_without_duplicate():
    ex = SimulatedTestnetExchange(); ex.accept_then_timeout_suffix.add("e")
    adapter = TestnetExecutionAdapter(ex)
    state = adapter.execute_entry(make_plan(adapter))
    assert state["phase"] == "OPEN_PROTECTED"
    assert ex.query_calls >= 1
    assert len([o for o in ex.orders.values() if o["type"] == "MARKET" and not o["reduce_only"]]) == 1
    assert {o["client_order_id"] for o in ex.open_orders("BTCUSDT")} == {"dbt-20261219-0001-sl", "dbt-20261219-0001-tp"}


def test_entry_timeout_without_accept_stops_uncertain_and_does_not_resubmit():
    ex = SimulatedTestnetExchange(); ex.timeout_without_accept_suffix.add("e")
    adapter = TestnetExecutionAdapter(ex, query_attempts=3)
    with pytest.raises(TestnetError) as exc:
        adapter.execute_entry(make_plan(adapter))
    assert exc.value.code == "entry_uncertain" and exc.value.uncertain is True
    assert ex.query_calls == 3
    assert ex.position("BTCUSDT") is None and ex.orders == {}


def test_manual_close_cancels_orders_then_reduce_only_market_and_confirms_flat():
    ex = SimulatedTestnetExchange(); adapter = TestnetExecutionAdapter(ex)
    adapter.execute_entry(make_plan(adapter))
    ex.mark_price = 47220.0
    result = adapter.close_position("BTCUSDT", client_base="dbt-manual-0001")
    assert result["closed"] is True and result["already_flat"] is False and result["exit_price"] == 47220.0
    assert ex.cancel_calls == 1 and ex.open_orders("BTCUSDT") == [] and ex.position("BTCUSDT") is None
    closing = ex.orders["dbt-manual-0001-close"]
    assert closing["type"] == "MARKET" and closing["reduce_only"] is True and closing["side"] == "SELL" and closing["executed_qty"] == pytest.approx(0.004)
    # Un cierre repetido es idempotente desde el punto de vista de posición.
    again = adapter.close_position("BTCUSDT", client_base="dbt-manual-0002")
    assert again["already_flat"] is True and again["closed"] is True
    assert "dbt-manual-0002-close" not in ex.orders


def test_recover_classifies_protected_unprotected_and_flat_without_trading():
    ex = SimulatedTestnetExchange(); adapter = TestnetExecutionAdapter(ex)
    adapter.execute_entry(make_plan(adapter))
    before = len(ex.orders)
    recovered = adapter.recover("BTCUSDT")
    assert recovered["state"] == "OPEN_PROTECTED" and len(recovered["stop_orders"]) == 1 and len(recovered["take_orders"]) == 1
    ex.orders["dbt-20261219-0001-tp"]["status"] = "CANCELED"
    assert adapter.recover("BTCUSDT")["state"] == "OPEN_UNPROTECTED"
    adapter.close_position("BTCUSDT", client_base="dbt-recover-close")
    flat = adapter.recover("BTCUSDT")
    assert flat["state"] == "FLAT" and flat["position"] is None and flat["warning"] is None
    assert len(ex.orders) == before + 1  # solo la entrada + protecciones + el cierre; recover no envió nada


def test_hedge_mode_and_existing_positions_are_refused_before_any_order():
    ex = SimulatedTestnetExchange(); ex.mode = "HEDGE"; adapter = TestnetExecutionAdapter(ex)
    with pytest.raises(TestnetError) as exc:
        adapter.execute_entry(make_plan(adapter))
    assert exc.value.code == "hedge_mode" and ex.orders == {} and ex.leverage == {}
    ex = SimulatedTestnetExchange(); ex.position_value["BTCUSDT"] = 0.01
    adapter = TestnetExecutionAdapter(ex)
    with pytest.raises(TestnetError) as exc:
        adapter.execute_entry(make_plan(adapter))
    assert exc.value.code == "not_flat" and ex.orders == {} and ex.leverage == {}


def test_normalized_order_accepts_boolean_strings_from_testnet():
    order = _normalize_order({"symbol": "BTCUSDT", "orderId": 9, "clientOrderId": "abc", "side": "SELL", "type": "STOP_MARKET", "status": "NEW", "origQty": "0", "executedQty": "0", "avgPrice": "0", "stopPrice": "46000.0", "closePosition": "true", "reduceOnly": "false", "updateTime": 123})
    assert order["close_position"] is True and order["reduce_only"] is False and order["stop_price"] == 46000.0
