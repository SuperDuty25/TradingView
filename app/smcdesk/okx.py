"""OKX Trading (dinero ficticio). Cliente y adaptador exclusivos de OKX."""
from __future__ import annotations

import base64
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal, ROUND_DOWN, ROUND_HALF_UP
import hashlib
import hmac
import json
import os
import re
import time
from typing import Any, Callable
import urllib.error
import urllib.parse
import urllib.request
import uuid

from .testnet import TestnetError, dec, plain, round_to_step
from .strategy import Bar

OKX_BASE = "https://www.okx.com"
OKX_HOST = "www.okx.com"
OKX_DEMO_HEADER = {"x-simulated-trading": "1"}
ZERO = Decimal("0")


class OkxError(TestnetError):
    __test__ = False


class OkxOrderNotFound(OkxError):
    __test__ = False

    def __init__(self, message: str = "OKX no encontró la orden indicada."):
        super().__init__(message, "order_not_found", 404)


@dataclass(frozen=True)
class OkxInstrumentRules:
    __test__ = False
    inst_id: str
    ct_val: Decimal
    ct_mult: Decimal
    lot_sz: Decimal
    min_sz: Decimal
    max_mkt_sz: Decimal
    tick_sz: Decimal
    max_leverage: int

    @property
    def base_per_contract(self) -> Decimal:
        return self.ct_val * self.ct_mult


@dataclass(frozen=True)
class OkxOrderPlan:
    __test__ = False
    inst_id: str
    side: int
    contracts: Decimal
    base_qty: Decimal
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


def okx_inst_id(symbol: str) -> str:
    return {"BTCUSDT": "BTC-USDT-SWAP", "ETHUSDT": "ETH-USDT-SWAP"}.get(symbol, symbol)


def okx_bar(timeframe: str) -> str:
    return {"1m": "1m", "5m": "5m", "15m": "15m", "1h": "1H", "4h": "4H", "1d": "1D"}.get(timeframe, timeframe)


def _okx_rules(item: dict[str, Any]) -> OkxInstrumentRules:
    if item.get("instType") != "SWAP" or item.get("ctType") != "linear" or item.get("settleCcy") != "USDT" or item.get("state") != "live":
        raise OkxError("El instrumento no es un SWAP lineal USDT operable en OKX.", "symbol_not_tradable", 409)
    return OkxInstrumentRules(item["instId"], dec(item["ctVal"]), dec(item.get("ctMult") or "1"), dec(item["lotSz"]), dec(item["minSz"]), dec(item["maxMktSz"]), dec(item["tickSz"]), int(float(item.get("lever") or 1)))


def _num(value: Any, default: float = 0.0) -> float:
    try:
        return float(value) if value not in (None, "") else default
    except (TypeError, ValueError):
        return default


class OkxReadOnlyMarket:
    """Datos públicos de velas OKX (el entorno Demo usa la misma información pública)."""

    @staticmethod
    def _get(path: str, params: dict[str, Any], timeout: int = 20) -> Any:
        url = OKX_BASE + path + "?" + urllib.parse.urlencode(params)
        req = urllib.request.Request(url, headers={"User-Agent": "DesDiBot-okx-market/0.5", "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = json.loads(r.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
            raise OkxError(f"No se pudo consultar mercado OKX: {type(exc).__name__}.", "okx_market_unreachable", 502)
        if str(raw.get("code")) != "0":
            raise OkxError(f"OKX mercado rechazó la consulta: {raw.get('msg') or raw.get('code')}", "okx_market_error", 502)
        return raw.get("data") or []

    @classmethod
    def closed_bars(cls, inst_id: str, timeframe: str, limit: int = 1000) -> list[Bar]:
        bar = okx_bar(timeframe); rows: list[list[Any]] = []; after: str | None = None
        # history-candles entrega velas completadas, más antigua la última de cada página.
        while len(rows) < limit:
            params: dict[str, Any] = {"instId": inst_id, "bar": bar, "limit": min(100, limit - len(rows))}
            if after is not None:
                params["after"] = after
            page = cls._get("/api/v5/market/history-candles", params)
            if not page:
                break
            rows.extend(page); after = str(page[-1][0])
            if len(page) < params["limit"]:
                break
        rows = sorted(rows, key=lambda x: int(x[0]))
        out: list[Bar] = []
        for row in rows:
            try:
                t = int(row[0])
                if out and t <= out[-1].t:
                    continue
                out.append(Bar(t, float(row[1]), float(row[2]), float(row[3]), float(row[4]), float(row[5])))
            except (ValueError, TypeError, IndexError):
                continue
        if not out:
            raise OkxError("OKX no devolvió velas históricas.", "okx_empty_history", 502)
        return out[-limit:]

    @classmethod
    def recent_klines(cls, inst_id: str, timeframe: str, limit: int = 6) -> list[dict[str, Any]]:
        rows = cls._get("/api/v5/market/candles", {"instId": inst_id, "bar": okx_bar(timeframe), "limit": max(2, min(limit, 300))})
        if not rows:
            raise OkxError("OKX no devolvió velas recientes.", "okx_empty_candles", 502)
        out = []
        for row in reversed(rows):  # OKX devuelve la más reciente primero
            try:
                out.append({"s": inst_id, "i": timeframe, "t": int(row[0]), "o": row[1], "h": row[2], "l": row[3], "c": row[4], "v": row[5], "x": str(row[8]) == "1"})
            except (ValueError, TypeError, IndexError):
                continue
        return out

    @classmethod
    def review_window(cls, inst_id: str, timeframe: str, start_ms: int, end_ms: int) -> list[Bar]:
        """Velas públicas para la revisión al cierre; incluye la vela en curso que contiene el fill."""
        step = {"1m": 60_000, "5m": 300_000, "15m": 900_000, "1h": 3_600_000, "4h": 14_400_000, "1d": 86_400_000}.get(timeframe, 60_000)
        recent: dict[int, Bar] = {}
        try:
            for row in cls.recent_klines(inst_id, timeframe, 300):
                t = int(row["t"]); recent[t] = Bar(t, float(row["o"]), float(row["h"]), float(row["l"]), float(row["c"]), float(row.get("v", 0) or 0))
        except OkxError:
            if not recent: pass
        merged: dict[int, Bar] = {}
        if not recent or min(recent) > int(start_ms):
            needed = int((time.time() * 1000 - int(start_ms)) / step) + 140
            try:
                for b in cls.closed_bars(inst_id, timeframe, max(200, min(5000, needed))): merged[int(b.t)] = b
            except OkxError:
                if not recent: raise
        merged.update(recent)
        selected = [b for t, b in sorted(merged.items()) if int(start_ms) <= t <= int(end_ms)]
        if not selected: raise OkxError("OKX no devolvió velas para la ventana de la revisión.", "okx_empty_review", 502)
        return selected


class OkxDemoClient:
    """Solo OKX: header x-simulated-trading=1 y credenciales creadas en Demo Trading."""

    def __init__(self, api_key: str, api_secret: str, passphrase: str, *, timeout: int = 15, simulated: bool = True):
        self.api_key, self.api_secret, self.passphrase, self.timeout = api_key, api_secret, passphrase, timeout
        self.simulated = bool(simulated)
        self.base_url = OKX_BASE
        self._rules: dict[str, OkxInstrumentRules] = {}
        self._positions_cache: dict[str, dict[str, Any]] = {}
        self._config: dict[str, Any] | None = None

    def _request(self, method: str, path: str, params: dict[str, Any] | None = None, body: Any = None, *, signed: bool = False, mutating: bool = False) -> list[Any]:
        query = urllib.parse.urlencode({k: v for k, v in (params or {}).items() if v is not None})
        request_path = path + (("?" + query) if query else "")
        data = None if body is None else json.dumps(body, separators=(",", ":"))
        headers = {"User-Agent": "DesDiBot-okx-sim/0.5" if self.simulated else "DesDiBot-okx-live/0.9.6", "Accept": "application/json"}
        if data is not None:
            headers["Content-Type"] = "application/json"
        if signed:
            timestamp = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
            prehash = timestamp + method.upper() + request_path + (data or "")
            sign = base64.b64encode(hmac.new(self.api_secret.encode("utf-8"), prehash.encode("utf-8"), hashlib.sha256).digest()).decode("ascii")
            headers.update({"OK-ACCESS-KEY": self.api_key, "OK-ACCESS-SIGN": sign, "OK-ACCESS-TIMESTAMP": timestamp, "OK-ACCESS-PASSPHRASE": self.passphrase})
            if self.simulated:
                headers.update(OKX_DEMO_HEADER)
        req = urllib.request.Request(self.base_url + request_path, data=data.encode("utf-8") if data is not None else None, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as response:
                raw = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            try:
                raw = json.loads(exc.read().decode("utf-8"))
            except Exception:
                raw = {}
            code, msg = str(raw.get("code") or exc.code), str(raw.get("msg") or "OKX rechazó la solicitud.")
            if code in ("50101", "50102", "50103", "50104", "50105", "50106", "50107", "50108", "50109", "50110", "50111", "50112", "50113", "50114", "50115", "50116", "50117", "50118", "50119", "50120", "50121", "50122"):
                raise OkxError("OKX rechazó la clave, passphrase o permisos. Verifica que sea una API key creada en Demo Trading.", "okx_permissions", 400, details={"exchange_error": msg[:160]})
            ambiguous = mutating and (exc.code >= 500 or not code)
            raise OkxError(f"OKX respondió ({code}): {msg[:220]}", "okx_rejected", 409 if mutating else 502, uncertain=ambiguous)
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise OkxError(f"Sin respuesta de OKX ({type(exc).__name__}).", "okx_unreachable", 502, uncertain=mutating)
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise OkxError("OKX devolvió una respuesta ilegible.", "okx_bad_response", 502)
        if str(raw.get("code")) != "0":
            code, msg = str(raw.get("code")), str(raw.get("msg") or "Error de OKX")
            if code in ("50101", "50103"): raise OkxError("OKX rechazó la autenticación. Usa API key, secret y passphrase de Demo Trading.", "okx_permissions", 400, details={"exchange_error": msg[:160]})
            raise OkxError(f"OKX respondió ({code}): {msg[:220]}", "okx_rejected", 409 if mutating else 502, uncertain=mutating and False)
        return raw.get("data") or []

    def instrument_rules(self, inst_id: str) -> OkxInstrumentRules:
        if inst_id not in self._rules:
            data = self._request("GET", "/api/v5/public/instruments", {"instType": "SWAP", "instId": inst_id})
            if not data: raise OkxError(f"OKX no ofrece el instrumento {inst_id}.", "symbol_not_found", 404)
            self._rules[inst_id] = _okx_rules(data[0])
        return self._rules[inst_id]

    def _account_config(self) -> dict[str, Any]:
        if self._config is None:
            data = self._request("GET", "/api/v5/account/config", signed=True)
            if not data: raise OkxError("OKX no devolvió configuración de cuenta.", "okx_account_error", 502)
            self._config = data[0]
        return self._config

    def position_mode(self) -> str:
        return "NET" if self._account_config().get("posMode") == "net_mode" else "LONG_SHORT"

    def account_snapshot(self) -> dict[str, Any]:
        bal = self._request("GET", "/api/v5/account/balance", signed=True)
        if not bal: raise OkxError("OKX no devolvió balance.", "okx_balance_error", 502)
        details = bal[0].get("details") or []
        usdt = next((d for d in details if d.get("ccy") == "USDT"), {})
        positions = self._positions()
        return {"wallet_balance": _num(usdt.get("cashBal"), _num(usdt.get("eq"))), "available_balance": _num(usdt.get("availBal")), "unrealized_pnl": _num(usdt.get("upl")), "positions": positions}

    def _positions(self) -> list[dict[str, Any]]:
        rows = self._request("GET", "/api/v5/account/positions", {"instType": "SWAP"}, signed=True)
        out = []
        self._positions_cache = {}
        for p in rows:
            inst = p.get("instId"); contracts = _num(p.get("pos"))
            if not inst or contracts == 0: continue
            rules = self.instrument_rules(inst)
            base = contracts * float(rules.base_per_contract)
            item = {"symbol": inst, "inst_id": inst, "contracts": contracts, "amount": base, "entry_price": _num(p.get("avgPx")), "mark_price": _num(p.get("markPx")), "unrealized_pnl": _num(p.get("upl")), "liquidation_price": _num(p.get("liqPx")), "leverage": int(_num(p.get("lever"))), "margin_mode": p.get("mgnMode") or "cross", "position_side": p.get("posSide") or "net"}
            out.append(item); self._positions_cache[inst] = item
        return out

    def position(self, inst_id: str) -> dict[str, Any] | None:
        self._positions()
        return self._positions_cache.get(inst_id)

    def open_orders(self, inst_id: str | None = None) -> list[dict[str, Any]]:
        params: dict[str, Any] = {"instType": "SWAP"}
        if inst_id: params["instId"] = inst_id
        regular = self._request("GET", "/api/v5/trade/orders-pending", params, signed=True)
        algos = self._request("GET", "/api/v5/trade/orders-algo-pending", {**params, "ordType": "oco"}, signed=True)
        out = []
        for o in regular:
            out.append({"kind": "order", "inst_id": o.get("instId"), "symbol": o.get("instId"), "order_id": o.get("ordId"), "client_order_id": o.get("clOrdId"), "algo_id": None, "side": "BUY" if o.get("side") == "buy" else "SELL", "type": o.get("ordType"), "status": o.get("state"), "quantity": _num(o.get("sz")), "executed_qty": _num(o.get("accFillSz")), "avg_price": _num(o.get("avgPx")), "close_position": False, "stop_price": 0, "take_price": 0, "reduce_only": str(o.get("reduceOnly")) == "True"})
        for a in algos:
            out.append({"kind": "algo", "inst_id": a.get("instId"), "symbol": a.get("instId"), "order_id": a.get("algoId"), "client_order_id": a.get("algoClOrdId"), "algo_id": a.get("algoId"), "side": "BUY" if a.get("side") == "buy" else "SELL", "type": "OCO", "status": a.get("state") or "live", "quantity": _num(a.get("sz")), "executed_qty": 0, "avg_price": 0, "close_position": False, "stop_price": _num(a.get("slTriggerPx")), "take_price": _num(a.get("tpTriggerPx")), "reduce_only": True})
        return out

    def set_position_mode_net(self) -> dict[str, Any]:
        """Cambia SOLO la cuenta Demo a modo neto. No existe equivalente real en este módulo."""
        data = self._request("POST", "/api/v5/account/set-position-mode", body={"posMode": "net_mode"}, signed=True, mutating=True)
        self._config = None
        if self.position_mode() != "NET":
            raise OkxError("OKX no confirmó el cambio a modo neto.", "position_mode_not_changed", 409)
        return {"position_mode": "net_mode", "confirmed": True}
    def set_leverage(self, inst_id: str, leverage: int) -> dict[str, Any]:
        data = self._request("POST", "/api/v5/account/set-leverage", body={"instId": inst_id, "lever": str(int(leverage)), "mgnMode": "cross"}, signed=True, mutating=True)
        self._config = None
        return data[0] if data else {}

    def ensure_cross_margin(self, inst_id: str) -> None:
        return None

    def _order_get(self, inst_id: str, *, cl_ord_id: str | None = None, ord_id: str | None = None) -> dict[str, Any]:
        params = {"instId": inst_id}
        if cl_ord_id: params["clOrdId"] = cl_ord_id
        else: params["ordId"] = ord_id
        data = self._request("GET", "/api/v5/trade/order", params, signed=True)
        if not data: raise OkxOrderNotFound()
        return data[0]

    @staticmethod
    def _normalize_order(raw: dict[str, Any]) -> dict[str, Any]:
        return {"symbol": raw.get("instId"), "order_id": raw.get("ordId"), "client_order_id": raw.get("clOrdId"), "side": "BUY" if raw.get("side") == "buy" else "SELL", "type": (raw.get("ordType") or "").upper(), "status": raw.get("state"), "quantity": _num(raw.get("sz")), "executed_qty": _num(raw.get("accFillSz", raw.get("fillSz"))), "avg_price": _num(raw.get("avgPx", raw.get("fillPx"))), "stop_price": 0.0, "reduce_only": str(raw.get("reduceOnly")) == "True", "close_position": False, "update_time": int(raw.get("uTime") or raw.get("cTime") or 0)}

    def query_order(self, inst_id: str, client_order_id: str) -> dict[str, Any]:
        return self._normalize_order(self._order_get(inst_id, cl_ord_id=client_order_id))

    def cancel_algo(self, inst_id: str, algo_id: str) -> Any:
        return self._request("POST", "/api/v5/trade/cancel-algos", body=[{"instId": inst_id, "algoId": algo_id}], signed=True, mutating=True)

    def place_order(self, *, symbol: str, side: int, order_type: str, quantity: Decimal | None = None, stop_price: Decimal | None = None, close_position: bool = False, reduce_only: bool = False, client_order_id: str) -> dict[str, Any]:
        if order_type == "MARKET":
            if quantity is None or quantity <= 0: raise OkxError("La orden MARKET requiere contratos positivos.", "invalid_order", 422)
            body: dict[str, Any] = {"instId": symbol, "tdMode": "cross", "side": "buy" if side > 0 else "sell", "ordType": "market", "sz": plain(quantity), "clOrdId": client_order_id}
            if reduce_only: body["reduceOnly"] = True
            try:
                data = self._request("POST", "/api/v5/trade/order", body=body, signed=True, mutating=True)
                if data and str(data[0].get("sCode", "0")) != "0": raise OkxError(f"OKX rechazó orden: {data[0].get('sMsg')}", "okx_order_rejected", 409)
                result = self._order_get(symbol, cl_ord_id=client_order_id)
            except OkxError as exc:
                if exc.uncertain: raise
                raise
            return self._normalize_order(result)
        raise OkxError("OKX usa place_protection OCO para las protecciones, no órdenes STOP separadas.", "unsupported_order", 422)

    def place_protection(self, *, inst_id: str, side: int, contracts: Decimal, take_price: Decimal, stop_price: Decimal, algo_client_id: str) -> dict[str, Any]:
        body = {"instId": inst_id, "tdMode": "cross", "side": "buy" if side > 0 else "sell", "ordType": "oco", "sz": plain(contracts), "tpTriggerPx": plain(take_price), "tpOrdPx": "-1", "tpTriggerPxType": "mark", "slTriggerPx": plain(stop_price), "slOrdPx": "-1", "slTriggerPxType": "mark", "reduceOnly": True, "algoClOrdId": algo_client_id}
        data = self._request("POST", "/api/v5/trade/order-algo", body=body, signed=True, mutating=True)
        if not data or not data[0].get("algoId"): raise OkxError("OKX no confirmó algoId para el OCO.", "okx_protection_unconfirmed", 409, uncertain=True)
        row = data[0]
        return {"kind": "algo", "inst_id": inst_id, "symbol": inst_id, "order_id": row.get("algoId"), "algo_id": row.get("algoId"), "client_order_id": row.get("algoClOrdId") or algo_client_id, "side": "BUY" if side > 0 else "SELL", "type": "OCO", "status": "live", "quantity": float(contracts), "executed_qty": 0, "avg_price": 0, "close_position": False, "stop_price": float(stop_price), "take_price": float(take_price), "reduce_only": True}

    def query_algo(self, inst_id: str, algo_id: str) -> dict[str, Any] | None:
        rows = self._request("GET", "/api/v5/trade/orders-algo-history", {"instType": "SWAP", "ordType": "oco", "instId": inst_id, "algoId": algo_id}, signed=True)
        return rows[0] if rows else None

    def position_history(self, inst_id: str, opened_at: int) -> dict[str, Any] | None:
        """Resultado cerrado de OKX para la posición abierta en opened_at; consulta de solo lectura."""
        rows = self._request("GET", "/api/v5/account/positions-history", {"instType": "SWAP", "instId": inst_id, "limit": "100"}, signed=True)
        return next((row for row in rows if str(row.get("instId") or inst_id) == inst_id and str(row.get("cTime")) == str(int(opened_at))), None)


def _okx_client_id(base: str, suffix: str) -> str:
    clean = re.sub(r"[^A-Za-z0-9]", "", base)[:26]
    if not clean: raise OkxError("Falta identificador idempotente OKX.", "invalid_client_id", 422)
    return clean + suffix



class OkxLiveClient(OkxDemoClient):
    """Cliente de ÓRDENES REALES OKX. No incluye x-simulated-trading y usa credenciales reales."""
    def __init__(self, api_key: str, api_secret: str, passphrase: str, *, timeout: int = 15):
        super().__init__(api_key, api_secret, passphrase, timeout=timeout, simulated=False)
        # Algunas cuentas usan dominios regionales (eea.okx.com/us.okx.com). Se puede sobreescribir sin tocar código.
        self.base_url = os.environ.get("SMC_OKX_LIVE_REST", "https://www.okx.com").rstrip("/")

class OkxExecutionAdapter:
    __test__ = False

    def __init__(self, exchange: Any, *, query_attempts: int = 2):
        self.exchange, self.query_attempts = exchange, max(1, int(query_attempts))

    def prepare_entry(self, *, symbol: str, side: int, entry_ref: float, stop_price: float, take_price: float, equity: float, cfg: dict[str, Any], client_base: str | None = None, meta: dict[str, Any] | None = None) -> OkxOrderPlan:
        inst = okx_inst_id(symbol); rules = self.exchange.instrument_rules(inst)
        side = int(side)
        if side not in (-1, 1): raise OkxError("Señal inválida.", "invalid_signal", 422)
        ref, stop, take, eq = dec(entry_ref), dec(stop_price), dec(take_price), dec(equity)
        lev = int(cfg.get("apal", 0)); risk_pct = dec(cfg.get("riesgoPct", 0))
        if lev < 1 or lev > rules.max_leverage or eq <= 0 or risk_pct <= 0: raise OkxError("Capital, riesgo o apalancamiento inválidos para OKX.", "invalid_risk", 422)
        stop = round_to_step(stop, rules.tick_sz, ROUND_HALF_UP); take = round_to_step(take, rules.tick_sz, ROUND_HALF_UP)
        if ref <= 0 or (side == 1 and not (stop < ref < take)) or (side == -1 and not (take < ref < stop)): raise OkxError("Niveles SL/TP incoherentes con la entrada.", "invalid_signal", 422)
        risk_budget = eq * risk_pct / Decimal("100"); unit = abs(ref - stop); reward_unit = abs(take - ref)
        raw_base = min(risk_budget / unit, eq * Decimal(lev) / ref)
        raw_contracts = raw_base / rules.base_per_contract
        if cfg.get("enteras"): raw_contracts = raw_contracts.to_integral_value(rounding=ROUND_DOWN)
        contracts = round_to_step(raw_contracts, rules.lot_sz, ROUND_DOWN)
        if contracts < rules.min_sz or contracts > rules.max_mkt_sz: raise OkxError(f"Contratos {plain(contracts)} fuera de mínimo/máximo de {inst} en OKX.", "below_minimum", 422, details={"contracts": plain(contracts), "min_sz": plain(rules.min_sz), "max_mkt_sz": plain(rules.max_mkt_sz)})
        base_qty = contracts * rules.base_per_contract; notional = base_qty * ref
        base = client_base or ("db" + uuid.uuid4().hex[:16]); _okx_client_id(base, "e")
        return OkxOrderPlan(inst, side, contracts, base_qty, ref, stop, take, lev, notional, risk_budget, base_qty * unit, base_qty * reward_unit, base, dict(meta or {}))

    def _assert_clean(self):
        if self.exchange.position_mode() != "NET": raise OkxError("OKX está en modo largo/corto. Configure modo neto en OKX para usar DesDiBot.", "hedge_mode", 409)
        if self.exchange.account_snapshot().get("positions"): raise OkxError("OKX ya tiene una posición abierta. DesDiBot no tocará posiciones ajenas.", "not_flat", 409)
        if self.exchange.open_orders(): raise OkxError("OKX tiene órdenes abiertas. Cancélalas manualmente antes de armar.", "open_orders_present", 409)

    def _position(self, inst):
        return self.exchange.position(inst)

    def _query_or_none(self, inst, cid):
        for _ in range(self.query_attempts):
            try: return self.exchange.query_order(inst, cid)
            except OkxError as exc:
                if exc.code != "order_not_found": raise
        return None

    def _flatten(self, inst: str, *, base: str) -> dict[str, Any]:
        closed_id = _okx_client_id(base, "X")
        try:
            for order in self.exchange.open_orders(inst):
                if order.get("algo_id"): self.exchange.cancel_algo(inst, order["algo_id"])
        except OkxError as exc:
            raise OkxError("No se pudieron cancelar las protecciones OKX; no se envió cierre a ciegas.", "cancel_failed", 409, uncertain=True, details={"cause": exc.code})
        pos = self._position(inst)
        if pos is None: return {"closed": True, "already_flat": True, "client_order_id": closed_id, "exit_price": None}
        try:
            order = self.exchange.place_order(symbol=inst, side=-1 if pos["contracts"] > 0 else 1, order_type="MARKET", quantity=dec(abs(pos["contracts"])), reduce_only=True, client_order_id=closed_id)
        except OkxError as exc:
            if not exc.uncertain: raise OkxError("Falló el cierre reduceOnly en OKX; la posición sigue abierta.", "close_failed", 502, details={"cause": exc.code})
            order = self._query_or_none(inst, closed_id)
            if order is None: raise OkxError("No se confirmó si OKX aceptó el cierre. Reconciliar antes de reintentar.", "close_uncertain", 503, uncertain=True)
        if self._position(inst) is not None: raise OkxError("OKX aún muestra posición abierta tras el cierre. Reconciliar.", "close_unconfirmed", 503, uncertain=True)
        return {"closed": True, "already_flat": False, "client_order_id": closed_id, "exit_price": float(order.get("avg_price") or pos.get("mark_price") or 0)}

    def execute_entry(self, plan: OkxOrderPlan) -> dict[str, Any]:
        self._assert_clean(); inst, side, base = plan.inst_id, plan.side, plan.client_base
        try: self.exchange.set_leverage(inst, plan.leverage)
        except OkxError as exc: raise OkxError("No se pudo fijar apalancamiento cruzado en OKX; no se abrió posición.", "preflight_failed", 409, details={"cause": exc.code})
        entry_id = _okx_client_id(base, "e")
        try: entry = self.exchange.place_order(symbol=inst, side=side, order_type="MARKET", quantity=plan.contracts, client_order_id=entry_id)
        except OkxError as exc:
            if not exc.uncertain: raise
            entry = self._query_or_none(inst, entry_id)
            if entry is None: raise OkxError("No se sabe si OKX aceptó la entrada. No se reenvió; revisar posición antes de reintentar.", "entry_uncertain", 503, uncertain=True)
        pos = self._position(inst)
        if pos is None: raise OkxError("La entrada no dejó posición visible en OKX.", "entry_not_filled", 503, uncertain=True)
        if (float(pos["contracts"]) > 0) != (side > 0): raise OkxError("La posición OKX no coincide con la dirección de la entrada.", "position_mismatch", 503, uncertain=True)
        fill = float(entry.get("avg_price") or pos.get("entry_price") or 0)
        if fill <= 0 or (side == 1 and not (float(plan.stop_price) < fill < float(plan.take_price))) or (side == -1 and not (float(plan.take_price) < fill < float(plan.stop_price))):
            emergency = self._flatten(inst, base=base)
            raise OkxError("El fill quedó fuera de los niveles SL/TP; cierre de emergencia ejecutado.", "entry_price_outside_protection", 409, details={"flatten": emergency, "fill": fill})
        algo_cid = _okx_client_id(base, "p")
        try:
            protection = self.exchange.place_protection(inst_id=inst, side=-side, contracts=dec(abs(pos["contracts"])), take_price=plan.take_price, stop_price=plan.stop_price, algo_client_id=algo_cid)
            working = self.exchange.open_orders(inst)
            if not any(o.get("algo_id") == protection.get("algo_id") for o in working):
                raise OkxError("El OCO no aparece como algo pendiente en OKX.", "protection_not_confirmed", 409)
        except OkxError as exc:
            try: emergency = self._flatten(inst, base=base)
            except OkxError as flat_exc: raise OkxError("FALLÓ LA PROTECCIÓN Y EL CIERRE DE EMERGENCIA NO SE CONFIRMÓ. Intervención manual inmediata en OKX.", "emergency_unconfirmed", 503, uncertain=True, details={"protection_error": exc.code, "flatten_error": flat_exc.code})
            raise OkxError("No se confirmó el OCO TP/SL; la posición se cerró de emergencia.", "protection_failed", 409, details={"cause": exc.code, "flatten": emergency})
        actual_contracts = abs(float(pos["contracts"])); actual_base = dec(actual_contracts) * self.exchange.instrument_rules(inst).base_per_contract
        opened_at = int(entry.get("update_time") or 0) or int(time.time() * 1000)
        return {"phase": "OPEN_PROTECTED", "provider": "okx", "symbol": inst, "inst_id": inst, "side": side, "side_label": "LONG" if side == 1 else "SHORT", "contracts": actual_contracts, "quantity": float(actual_base), "entry_price": fill, "stop_price": float(plan.stop_price), "take_price": float(plan.take_price), "leverage": plan.leverage, "margin_mode": "cross", "notional": float(actual_base) * fill, "entry_order_id": entry.get("order_id"), "entry_client_id": entry_id, "algo_id": protection.get("algo_id"), "algo_client_id": protection.get("client_order_id"), "opened_at": opened_at, "config_base": base, "meta": plan.meta}

    def close_position(self, inst_id: str, *, client_base: str | None = None) -> dict[str, Any]:
        return self._flatten(inst_id, base=client_base or ("okclose" + uuid.uuid4().hex[:14]))

    def recover(self, inst_id: str) -> dict[str, Any]:
        pos = self._position(inst_id); orders = self.exchange.open_orders(inst_id)
        if pos is None: return {"state": "FLAT", "position": None, "open_orders": orders, "warning": "Órdenes huérfanas en OKX." if orders else None}
        expected = "BUY" if pos["contracts"] < 0 else "SELL"
        algos = [o for o in orders if o.get("kind") == "algo" and o.get("type") == "OCO" and o.get("side") == expected and o.get("stop_price") and o.get("take_price")]
        return {"state": "OPEN_PROTECTED" if algos else "OPEN_UNPROTECTED", "position": pos, "protection_orders": algos, "open_orders": orders}
