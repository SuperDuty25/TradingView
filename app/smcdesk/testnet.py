"""Núcleo de ejecución para Binance USDⓈ-M Futures Testnet.

Este módulo NO está conectado aún al bot Demo ni al modo real. Solo conoce el
host oficial de Testnet, usa el cifrado/credenciales en una fase posterior y
convierte cualquier fallo de protección en un cierre de emergencia verificable.
El dinero real está fuera de su alcance por diseño.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation, ROUND_DOWN, ROUND_HALF_UP
import hashlib
import hmac
import json
import re
import time
from typing import Any, Callable
import urllib.error
import urllib.parse
import urllib.request
import uuid

TESTNET_BASE = "https://testnet.binancefuture.com"
TESTNET_HOST = "testnet.binancefuture.com"
ZERO = Decimal("0")
ONE = Decimal("1")


class TestnetError(RuntimeError):
    __test__ = False

    def __init__(self, message: str, code: str = "testnet_error", status_code: int = 502, *, binance_code: int | None = None, uncertain: bool = False, details: dict[str, Any] | None = None):
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code
        self.binance_code = binance_code
        self.uncertain = uncertain
        self.details = details or {}


class TestnetOrderNotFound(TestnetError):
    __test__ = False

    def __init__(self, message: str = "Binance Testnet no encontró la orden indicada."):
        super().__init__(message, "order_not_found", 404, binance_code=-2013)


@dataclass(frozen=True)
class InstrumentRules:
    symbol: str
    tick_size: Decimal
    step_size: Decimal
    min_qty: Decimal
    max_qty: Decimal
    min_notional: Decimal
    price_precision: int
    quantity_precision: int


@dataclass(frozen=True)
class TestOrderPlan:
    __test__ = False

    symbol: str
    side: int
    quantity: Decimal
    entry_reference: Decimal
    stop_price: Decimal
    take_price: Decimal
    leverage: int
    notional: Decimal
    risk_budget: Decimal
    expected_loss: Decimal
    expected_reward: Decimal
    client_base: str
    meta: dict[str, Any] = field(default_factory=dict)


def dec(value: Any) -> Decimal:
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        raise TestnetError(f"Valor numérico inválido para Testnet: {value!r}", "invalid_number", 422)


def _truthy(value: Any) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in ("true", "1", "yes")
    return bool(value)


def plain(value: Decimal | int | float | str) -> str:
    """Número decimal sin notación científica ni ceros innecesarios para la API."""
    d = value if isinstance(value, Decimal) else dec(value)
    text = format(d, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


def round_to_step(value: Any, step: Decimal, rounding: str = ROUND_DOWN) -> Decimal:
    d, s = dec(value), dec(step)
    if s <= 0:
        raise TestnetError("El filtro de precisión del símbolo es inválido.", "invalid_rules")
    return (d / s).to_integral_value(rounding=rounding) * s


def _rules_from_exchange_info(payload: dict[str, Any], symbol: str) -> InstrumentRules:
    item = next((s for s in payload.get("symbols", []) if s.get("symbol") == symbol), None)
    if not item:
        raise TestnetError(f"Testnet no ofrece el símbolo {symbol}.", "symbol_not_found", 404)
    if item.get("status") != "TRADING" or item.get("contractType") != "PERPETUAL":
        raise TestnetError(f"{symbol} no es un perpetuo operable en Testnet.", "symbol_not_tradable", 409)
    filters = {f.get("filterType"): f for f in item.get("filters", [])}
    lot = filters.get("MARKET_LOT_SIZE") or filters.get("LOT_SIZE") or {}
    price_filter = filters.get("PRICE_FILTER") or {}
    min_notional = filters.get("MIN_NOTIONAL") or {}
    if not price_filter.get("tickSize") or not lot.get("stepSize"):
        raise TestnetError("Testnet no informó filtros de precio/cantidad para el símbolo.", "invalid_rules")
    return InstrumentRules(
        symbol=symbol, tick_size=dec(price_filter["tickSize"]), step_size=dec(lot["stepSize"]),
        min_qty=dec(lot.get("minQty", "0")), max_qty=dec(lot.get("maxQty", "0")),
        min_notional=dec(min_notional.get("notional", "0")),
        price_precision=int(item.get("pricePrecision", 2)), quantity_precision=int(item.get("quantityPrecision", 4)),
    )


def _normalize_order(raw: dict[str, Any]) -> dict[str, Any]:
    def f(key: str, default: Any = 0) -> float:
        try:
            return float(raw.get(key) or default)
        except (TypeError, ValueError):
            return 0.0
    return {
        "symbol": raw.get("symbol"), "order_id": raw.get("orderId"), "client_order_id": raw.get("clientOrderId"),
        "side": raw.get("side"), "type": raw.get("type"), "status": raw.get("status"),
        "quantity": f("origQty"), "executed_qty": f("executedQty"), "avg_price": f("avgPrice"),
        "stop_price": f("stopPrice"), "reduce_only": _truthy(raw.get("reduceOnly", False)),
        "close_position": _truthy(raw.get("closePosition", False)), "update_time": int(raw.get("updateTime") or raw.get("time") or 0),
    }


def _normalize_positions(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for p in rows:
        try:
            amount = float(p.get("positionAmt") or 0)
        except (TypeError, ValueError):
            continue
        if amount == 0:
            continue
        out.append({
            "symbol": p.get("symbol"), "amount": amount, "entry_price": float(p.get("entryPrice") or 0),
            "mark_price": float(p.get("markPrice") or 0), "unrealized_pnl": float(p.get("unRealizedProfit", p.get("unrealizedProfit")) or 0),
            "liquidation_price": float(p.get("liquidationPrice") or 0), "leverage": int(float(p.get("leverage") or 0)),
            "margin_mode": "isolated" if _truthy(p.get("isolated")) else "cross", "position_side": p.get("positionSide") or "BOTH",
        })
    return out


class BinanceTestnetClient:
    """Cliente REST HMAC exclusivo de Binance Futures Testnet.

    Los métodos de órdenes solo existen aquí y rechazan cualquier host distinto
    de ``testnet.binancefuture.com``. No se importa en el ejecutor Demo/real.
    """

    def __init__(self, api_key: str, api_secret: str, *, timeout: int = 15, base_url: str = TESTNET_BASE):
        parsed = urllib.parse.urlparse(base_url)
        if parsed.scheme != "https" or parsed.hostname != TESTNET_HOST:
            raise TestnetError("El cliente de órdenes solo acepta el host oficial de Binance Futures Testnet.", "not_testnet", 500)
        self.api_key, self.api_secret, self.base_url, self.timeout = api_key, api_secret, base_url.rstrip("/"), timeout
        self._time_offset: int | None = None
        self._exchange_info: dict[str, Any] | None = None

    def _raw(self, method: str, path: str, query: str = "", *, body: str | None = None, signed: bool = False, mutating: bool = False) -> Any:
        url = self.base_url + path + (("?" + query) if query else "")
        headers = {"User-Agent": getattr(self, "user_agent", "DesDiBot-testnet-executor/0.1"), "Accept": "application/json"}
        if signed:
            headers["X-MBX-APIKEY"] = self.api_key
        data = body.encode("utf-8") if body is not None else None
        if data is not None:
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        request = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                raw = response.read()
                return json.loads(raw.decode("utf-8")) if raw else {}
        except urllib.error.HTTPError as exc:
            raw = exc.read()
            try:
                payload = json.loads(raw.decode("utf-8"))
            except Exception:
                payload = {}
            code, text = payload.get("code"), str(payload.get("msg") or "Binance Testnet rechazó la solicitud.")
            if code == -2013:
                raise TestnetOrderNotFound()
            if code in (-2015, -2014, -2008) or exc.code in (401, 403):
                raise TestnetError("Testnet rechazó la API key o sus permisos de futuros. Verifica que sea una clave de Testnet con lectura y trading.", "testnet_permissions", 400, binance_code=code, details={"exchange_error": text[:160]})
            if code == -1022:
                raise TestnetError("Testnet rechazó la firma; revisa el API Secret de Testnet.", "invalid_signature", 400, binance_code=code)
            if code == -1021:
                raise TestnetError("El reloj está desincronizado con Testnet. Reintenta tras sincronizar la hora.", "clock_drift", 502, binance_code=code)
            if code == -1003:
                raise TestnetError("Testnet limitó temporalmente las solicitudes; reintenta más tarde.", "rate_limited", 429, binance_code=code)
            # Un 5xx sin código Binance es ambiguo para una orden: pudo haberse aceptado.
            ambiguous = mutating and (code is None or exc.code >= 500)
            raise TestnetError(f"Binance Testnet respondió error ({code if code is not None else exc.code}): {text[:220]}", "testnet_rejected", 409 if mutating else 502, binance_code=code, uncertain=ambiguous)
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise TestnetError(f"Sin respuesta de Testnet ({type(exc).__name__}).", "testnet_unreachable", 502, uncertain=mutating)
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise TestnetError("Testnet devolvió una respuesta ilegible.", "testnet_bad_response", 502)

    def _public(self, path: str, params: dict[str, Any] | None = None) -> Any:
        return self._raw("GET", path, urllib.parse.urlencode(params or {}))

    def _sync_time(self) -> None:
        server = self._public("/fapi/v1/time")
        self._time_offset = int(server["serverTime"]) - int(time.time() * 1000)

    def _signed(self, method: str, path: str, params: dict[str, Any] | None = None, *, mutating: bool = False) -> Any:
        if self._time_offset is None:
            self._sync_time()
        query = {k: v for k, v in (params or {}).items() if v is not None}
        query.update(recvWindow=5000, timestamp=int(time.time() * 1000) + self._time_offset)
        encoded = urllib.parse.urlencode(query)
        signature = hmac.new(self.api_secret.encode("utf-8"), encoded.encode("utf-8"), hashlib.sha256).hexdigest()
        if method == "POST":
            return self._raw(method, path, body=encoded + "&signature=" + signature, signed=True, mutating=mutating)
        return self._raw(method, path, encoded + "&signature=" + signature, signed=True, mutating=mutating)

    def server_time(self) -> int:
        self._sync_time()
        return int(time.time() * 1000) + int(self._time_offset or 0)

    def instrument_rules(self, symbol: str) -> InstrumentRules:
        if self._exchange_info is None:
            self._exchange_info = self._public("/fapi/v1/exchangeInfo")
        return _rules_from_exchange_info(self._exchange_info, symbol)

    def account_snapshot(self) -> dict[str, Any]:
        raw = self._signed("GET", "/fapi/v2/account")
        assets = raw.get("assets") or []
        usdt = next((a for a in assets if a.get("asset") == "USDT"), {})
        return {
            "wallet_balance": float(raw.get("totalWalletBalance") or usdt.get("walletBalance") or 0),
            "available_balance": float(raw.get("availableBalance") or usdt.get("availableBalance") or 0),
            "unrealized_pnl": float(raw.get("totalUnrealizedProfit") or 0),
            "positions": _normalize_positions(raw.get("positions") or []),
            "can_trade": _truthy(raw.get("canTrade", True)),
        }

    def position_mode(self) -> str:
        raw = self._signed("GET", "/fapi/v1/positionSide/dual")
        return "HEDGE" if _truthy(raw.get("dualSidePosition")) else "ONE_WAY"

    def open_orders(self, symbol: str | None = None) -> list[dict[str, Any]]:
        raw = self._signed("GET", "/fapi/v1/openOrders", {"symbol": symbol})
        return [_normalize_order(o) for o in raw] if isinstance(raw, list) else []

    def query_order(self, symbol: str, client_order_id: str) -> dict[str, Any]:
        raw = self._signed("GET", "/fapi/v1/order", {"symbol": symbol, "origClientOrderId": client_order_id})
        return _normalize_order(raw)

    def position(self, symbol: str) -> dict[str, Any] | None:
        raw = self._signed("GET", "/fapi/v2/positionRisk", {"symbol": symbol})
        rows = raw if isinstance(raw, list) else []
        positions = _normalize_positions([p for p in rows if p.get("symbol") == symbol and p.get("positionSide", "BOTH") == "BOTH"])
        return positions[0] if positions else None

    def set_leverage(self, symbol: str, leverage: int) -> dict[str, Any]:
        return self._signed("POST", "/fapi/v1/leverage", {"symbol": symbol, "leverage": int(leverage)})

    def ensure_cross_margin(self, symbol: str) -> None:
        try:
            self._signed("POST", "/fapi/v1/marginType", {"symbol": symbol, "marginType": "CROSSED"})
        except TestnetError as exc:
            if exc.binance_code != -4046:  # Ya está en margen cruzado.
                raise

    def place_order(self, *, symbol: str, side: int, order_type: str, quantity: Decimal | None = None, stop_price: Decimal | None = None, close_position: bool = False, reduce_only: bool = False, client_order_id: str) -> dict[str, Any]:
        params: dict[str, Any] = {"symbol": symbol, "side": "BUY" if side > 0 else "SELL", "type": order_type, "newClientOrderId": client_order_id}
        if order_type == "MARKET":
            if quantity is None or quantity <= 0:
                raise TestnetError("La orden MARKET requiere cantidad positiva.", "invalid_order", 422)
            params.update(quantity=plain(quantity), newOrderRespType="RESULT")
            if reduce_only:
                params["reduceOnly"] = "true"
        elif order_type in ("STOP_MARKET", "TAKE_PROFIT_MARKET"):
            if stop_price is None or stop_price <= 0:
                raise TestnetError("La orden protectora requiere stopPrice positivo.", "invalid_order", 422)
            params.update(stopPrice=plain(stop_price), workingType="MARK_PRICE")
            if close_position:
                params["closePosition"] = "true"
            else:
                if quantity is None or quantity <= 0:
                    raise TestnetError("La orden protectora requiere cantidad positiva.", "invalid_order", 422)
                params["quantity"] = plain(quantity)
                if reduce_only:
                    params["reduceOnly"] = "true"
        else:
            raise TestnetError(f"Tipo de orden no admitido por el adaptador: {order_type}", "unsupported_order", 422)
        raw = self._signed("POST", "/fapi/v1/order", params, mutating=True)
        return _normalize_order(raw)

    def cancel_all_orders(self, symbol: str) -> Any:
        return self._signed("DELETE", "/fapi/v1/allOpenOrders", {"symbol": symbol}, mutating=True)


def _client_id(base: str, suffix: str) -> str:
    clean = re.sub(r"[^A-Za-z0-9_-]", "-", base).strip("-")[:30]
    if not clean:
        raise TestnetError("Falta el identificador idempotente de la operación.", "invalid_client_id", 422)
    return f"{clean}-{suffix}"[:36]


class TestnetExecutionAdapter:
    """Órdenes protegidas, cierre de emergencia y reconciliación sobre Testnet."""

    __test__ = False

    def __init__(self, exchange: Any, *, query_attempts: int = 2, venue_label: str = "Testnet"):
        self.exchange = exchange
        self.query_attempts = max(1, int(query_attempts))
        self.venue_label = venue_label

    def _error(self, message: str, code: str = "testnet_error", status_code: int = 502, **details: Any) -> TestnetError:
        """Errores del motor con el nombre del entorno que realmente se está usando."""
        return TestnetError(message.replace("Testnet", self.venue_label), code, status_code, **details)

    def prepare_entry(self, *, symbol: str, side: int, entry_ref: float, stop_price: float, take_price: float, equity: float, cfg: dict[str, Any], client_base: str | None = None, meta: dict[str, Any] | None = None) -> TestOrderPlan:
        rules = self.exchange.instrument_rules(symbol)
        side = int(side)
        if side not in (-1, 1):
            raise self._error("La señal debe ser larga o corta.", "invalid_signal", 422)
        ref, stop, take, eq = dec(entry_ref), dec(stop_price), dec(take_price), dec(equity)
        leverage = int(cfg.get("apal", 0)); risk_pct = dec(cfg.get("riesgoPct", 0))
        if leverage < 1 or leverage > 50 or eq <= 0 or risk_pct <= 0:
            raise self._error("Capital, riesgo o apalancamiento inválidos para Testnet.", "invalid_risk", 422)
        # Niveles deben respetar la dirección de la operación después de redondear.
        stop = round_to_step(stop, rules.tick_size, ROUND_HALF_UP)
        take = round_to_step(take, rules.tick_size, ROUND_HALF_UP)
        if ref <= 0 or (side == 1 and not (stop < ref < take)) or (side == -1 and not (take < ref < stop)):
            raise self._error("La señal tiene niveles SL/TP incoherentes con la entrada.", "invalid_signal", 422)
        risk_unit = abs(ref - stop); reward_unit = abs(take - ref)
        if risk_unit <= 0 or reward_unit <= 0:
            raise self._error("La distancia de riesgo o beneficio es cero.", "invalid_signal", 422)
        risk_budget = eq * risk_pct / Decimal("100")
        raw_qty = min(risk_budget / risk_unit, eq * Decimal(leverage) / ref)
        if cfg.get("enteras"):
            raw_qty = raw_qty.to_integral_value(rounding=ROUND_DOWN)
        qty = round_to_step(raw_qty, rules.step_size, ROUND_DOWN)
        if qty < rules.min_qty or rules.max_qty > 0 and qty > rules.max_qty:
            raise self._error(f"La cantidad {plain(qty)} no cumple el mínimo/máximo del símbolo en Testnet.", "below_minimum", 422, details={"quantity": plain(qty), "min_qty": plain(rules.min_qty), "max_qty": plain(rules.max_qty)})
        notional = qty * ref
        if rules.min_notional > 0 and notional < rules.min_notional:
            raise self._error(f"El notional {notional:.2f} USDT no alcanza el mínimo {plain(rules.min_notional)} USDT de {symbol} en Testnet.", "below_minimum", 422, details={"notional": float(notional), "min_notional": float(rules.min_notional)})
        base = client_base or ("db" + uuid.uuid4().hex[:16])
        _client_id(base, "e")  # Valida el rango antes de continuar.
        return TestOrderPlan(symbol=symbol, side=side, quantity=qty, entry_reference=ref, stop_price=stop, take_price=take, leverage=leverage, notional=notional, risk_budget=risk_budget, expected_loss=qty * risk_unit, expected_reward=qty * reward_unit, client_base=base, meta=dict(meta or {}))

    def _assert_clean(self) -> None:
        if self.exchange.position_mode() != "ONE_WAY":
            raise self._error("La cuenta Testnet está en modo de posición cubierto (Hedge). El adaptador exige modo unilateral.", "hedge_mode", 409)
        account = self.exchange.account_snapshot()
        if account.get("positions"):
            raise self._error("Testnet ya tiene una posición abierta. DesDiBot solo permite una y no tocará posiciones ajenas.", "not_flat", 409)
        orders = self.exchange.open_orders()
        if orders:
            raise self._error("Testnet tiene órdenes abiertas. Ciérralas manualmente antes de armar el bot.", "open_orders_present", 409)

    def _order_or_none(self, symbol: str, client_id: str) -> dict[str, Any] | None:
        for attempt in range(self.query_attempts):
            try:
                return self.exchange.query_order(symbol, client_id)
            except TestnetOrderNotFound:
                if attempt + 1 >= self.query_attempts:
                    return None
            except TestnetError as exc:
                if exc.code == "order_not_found":
                    if attempt + 1 >= self.query_attempts:
                        return None
                    continue
                raise
        return None

    def _position(self, symbol: str) -> dict[str, Any] | None:
        pos = self.exchange.position(symbol)
        return pos if pos and abs(float(pos.get("amount", 0))) > 0 else None

    def _flatten(self, symbol: str, *, client_base: str, cancel_first: bool = True) -> dict[str, Any]:
        base = client_base or ("dbclose" + uuid.uuid4().hex[:14])
        result: dict[str, Any] = {"closed": False, "already_flat": False, "client_order_id": _client_id(base, "close"), "exit_price": None}
        if cancel_first:
            try:
                self.exchange.cancel_all_orders(symbol)
            except TestnetError as exc:
                raise self._error("No se pudieron cancelar las órdenes protectoras; no se envió el cierre a ciegas.", "cancel_failed", 409, uncertain=True, details={"cause": exc.code})
        pos = self._position(symbol)
        if pos is None:
            result["already_flat"] = True; result["closed"] = True
            return result
        amount = dec(pos["amount"])
        rules = self.exchange.instrument_rules(symbol)
        qty = round_to_step(abs(amount), rules.step_size, ROUND_DOWN)
        if qty <= 0:
            raise self._error("La cantidad de la posición es menor que un paso del símbolo; no se puede cerrar automáticamente.", "position_too_small", 409)
        side_to_close = -1 if amount > 0 else 1
        try:
            order = self.exchange.place_order(symbol=symbol, side=side_to_close, order_type="MARKET", quantity=qty, reduce_only=True, client_order_id=result["client_order_id"])
        except TestnetError as exc:
            if not exc.uncertain:
                raise self._error("Falló el cierre reduceOnly en Testnet; la posición sigue abierta.", "close_failed", 502, details={"cause": exc.code})
            order = self._order_or_none(symbol, result["client_order_id"])
            if order is None:
                raise self._error("No se confirmó si Testnet aceptó el cierre. No reenviar a ciegas: reconciliar posición y orden.", "close_uncertain", 503, uncertain=True)
        result["exit_price"] = float(order.get("avg_price") or pos.get("mark_price") or 0)
        still = self._position(symbol)
        result["closed"] = still is None
        if still is not None:
            raise self._error("Testnet respondió al cierre pero aún muestra posición abierta. Reconciliar antes de continuar.", "close_unconfirmed", 503, uncertain=True, details={"remaining_amount": still.get("amount")})
        return result

    def execute_entry(self, plan: TestOrderPlan) -> dict[str, Any]:
        """Abre a mercado y deja STOP_MARKET + TAKE_PROFIT_MARKET closePosition."""
        self._assert_clean()
        symbol, side, base = plan.symbol, plan.side, plan.client_base
        try:
            self.exchange.set_leverage(symbol, plan.leverage)
            self.exchange.ensure_cross_margin(symbol)
        except TestnetError as exc:
            raise self._error("No se pudo configurar apalancamiento/margen cruzado; no se abrió posición.", "preflight_failed", 409, details={"cause": exc.code})
        entry_id = _client_id(base, "e")
        try:
            entry = self.exchange.place_order(symbol=symbol, side=side, order_type="MARKET", quantity=plan.quantity, client_order_id=entry_id)
        except TestnetError as exc:
            if not exc.uncertain:
                raise
            entry = self._order_or_none(symbol, entry_id)
            if entry is None:
                raise self._error("No se sabe si Testnet aceptó la entrada. No se reenvió para evitar duplicarla; revisar posición y orden antes de reintentar.", "entry_uncertain", 503, uncertain=True, details={"client_order_id": entry_id})
        if entry.get("status") in ("REJECTED", "CANCELED", "EXPIRED") and not entry.get("executed_qty"):
            raise self._error("Testnet rechazó o expiró la entrada antes de ejecutar.", "entry_rejected", 409, details={"status": entry.get("status")})
        pos = self._position(symbol)
        if pos is None:
            raise self._error("La orden de entrada no dejó una posición visible. No se enviarán protecciones a ciegas.", "entry_not_filled", 503, uncertain=True, details={"status": entry.get("status")})
        if (float(pos["amount"]) > 0) != (side > 0):
            raise self._error("La posición observada no coincide con la dirección de la entrada. Intervención manual requerida.", "position_mismatch", 503, uncertain=True)
        fill = float(entry.get("avg_price") or pos.get("entry_price") or 0)
        actual_qty = abs(float(pos["amount"]))
        if fill <= 0 or (side == 1 and not (float(plan.stop_price) < fill < float(plan.take_price))) or (side == -1 and not (float(plan.take_price) < fill < float(plan.stop_price))):
            emergency = self._flatten(symbol, client_base=base, cancel_first=True)
            raise self._error("El precio ejecutado quedó fuera de los niveles SL/TP previstos; se cerró de emergencia.", "entry_price_outside_protection", 409, details={"flatten": emergency, "fill": fill})
        try:
            stop = self.exchange.place_order(symbol=symbol, side=-side, order_type="STOP_MARKET", stop_price=plan.stop_price, close_position=True, client_order_id=_client_id(base, "sl"))
            if stop.get("status") in ("REJECTED", "CANCELED", "EXPIRED"):
                raise self._error("Testnet no aceptó el Stop Loss.", "stop_rejected", 409)
            take = self.exchange.place_order(symbol=symbol, side=-side, order_type="TAKE_PROFIT_MARKET", stop_price=plan.take_price, close_position=True, client_order_id=_client_id(base, "tp"))
            if take.get("status") in ("REJECTED", "CANCELED", "EXPIRED"):
                raise self._error("Testnet no aceptó el Take Profit.", "take_rejected", 409)
            working = {o.get("client_order_id") or o.get("clientOrderId") for o in self.exchange.open_orders(symbol)}
            if _client_id(base, "sl") not in working or _client_id(base, "tp") not in working:
                raise self._error("Las protecciones no aparecen como órdenes abiertas en Testnet.", "protection_not_confirmed", 409)
        except TestnetError as exc:
            try:
                emergency = self._flatten(symbol, client_base=base, cancel_first=True)
            except TestnetError as flat_exc:
                raise self._error("FALLÓ LA PROTECCIÓN Y EL CIERRE DE EMERGENCIA NO SE CONFIRMÓ. Intervención manual inmediata en Testnet.", "emergency_unconfirmed", 503, uncertain=True, details={"protection_error": exc.code, "flatten_error": flat_exc.code})
            raise self._error("No se confirmaron SL/TP; la posición se cerró de emergencia.", "protection_failed", 409, details={"cause": exc.code, "flatten": emergency})
        opened_at = int(entry.get("update_time") or 0) or int(time.time() * 1000)
        return {
            "phase": "OPEN_PROTECTED", "symbol": symbol, "side": side, "side_label": "LONG" if side == 1 else "SHORT",
            "quantity": actual_qty, "entry_price": fill, "stop_price": float(plan.stop_price), "take_price": float(plan.take_price),
            "leverage": plan.leverage, "margin_mode": "cross", "notional": actual_qty * fill,
            "entry_order_id": entry.get("order_id"), "entry_client_id": entry_id,
            "stop_order_id": stop.get("order_id"), "take_order_id": take.get("order_id"),
            "stop_client_id": stop.get("client_order_id"), "take_client_id": take.get("client_order_id"),
            "opened_at": opened_at, "config_base": base, "meta": plan.meta,
        }

    def close_position(self, symbol: str, *, client_base: str | None = None) -> dict[str, Any]:
        """Cierre manual: cancela protecciones y envía reduceOnly a mercado."""
        result = self._flatten(symbol, client_base=client_base or ("dbclose" + uuid.uuid4().hex[:14]), cancel_first=True)
        return result

    def recover(self, symbol: str) -> dict[str, Any]:
        """Clasifica una posición tras reinicio sin enviar órdenes nuevas."""
        pos = self._position(symbol)
        orders = self.exchange.open_orders(symbol)
        if pos is None:
            return {"state": "FLAT", "position": None, "open_orders": orders, "warning": "Órdenes huérfanas en Testnet; se deben cancelar." if orders else None}
        side = 1 if float(pos["amount"]) > 0 else -1
        expected_exit = "SELL" if side == 1 else "BUY"
        stops = [o for o in orders if o.get("type") == "STOP_MARKET" and o.get("close_position") and o.get("side") == expected_exit]
        takes = [o for o in orders if o.get("type") == "TAKE_PROFIT_MARKET" and o.get("close_position") and o.get("side") == expected_exit]
        protected = bool(stops) and bool(takes)
        return {"state": "OPEN_PROTECTED" if protected else "OPEN_UNPROTECTED", "position": pos, "stop_orders": stops, "take_orders": takes, "open_orders": orders}
