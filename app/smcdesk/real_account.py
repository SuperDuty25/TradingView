"""Conexión de SOLO LECTURA a Binance USDⓈ-M. No implementa órdenes."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import time
from typing import Any, Callable
import urllib.error
import urllib.parse
import urllib.request

from .storage import Storage, now_ms
from .vault import VaultError, protect, unprotect

FAPI_BASE = os.environ.get("SMC_BINANCE_FAPI_BASE", "https://fapi.binance.com").rstrip("/")


class ExchangeError(RuntimeError):
    def __init__(self, message: str, code: str = "binance_error", status_code: int = 502, binance_code: int | None = None):
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code
        self.binance_code = binance_code


def _f(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


class BinanceReadOnlyClient:
    """Cliente HMAC para endpoints de consulta. No contiene ningún método de órdenes."""

    def __init__(self, api_key: str, api_secret: str, base_url: str = FAPI_BASE, timeout: int = 15):
        self.api_key, self.api_secret, self.base_url, self.timeout = api_key, api_secret, base_url.rstrip("/"), timeout
        self.time_offset = 0

    def _raw_get(self, path: str, query: str = "") -> Any:
        url = self.base_url + path + (("?" + query) if query else "")
        request = urllib.request.Request(url, headers={"X-MBX-APIKEY": self.api_key, "User-Agent": "DesDiBot/0.2 (read-only-account)"})
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raw = exc.read()
            try:
                payload = json.loads(raw.decode("utf-8"))
            except Exception:
                payload = {}
            binance_code = payload.get("code")
            message = str(payload.get("msg") or "Binance rechazó la consulta.")
            if binance_code in (-2015, -2014) or exc.code in (401, 403):
                raise ExchangeError(
                    "Binance rechazó la API key o sus permisos. Verifica que la clave sea correcta, que puedas consultar tu cuenta USDⓈ-M y que tu IP esté permitida. No se guardó nada.", "binance_permissions", 400, binance_code
                )
            if binance_code == -1022:
                raise ExchangeError("Binance rechazó la firma. Revisa que hayas pegado el API Secret completo y correcto; no se guardó nada.", "invalid_signature", 400, binance_code)
            if binance_code == -1021:
                raise ExchangeError("El reloj no está sincronizado con Binance. Comprueba la hora de Windows y vuelve a intentarlo.", "clock_drift", 502, binance_code)
            if binance_code == -1003:
                raise ExchangeError("Binance limitó temporalmente las consultas. Espera un momento y vuelve a intentarlo.", "rate_limited", 429, binance_code)
            raise ExchangeError(f"Binance respondió con error ({binance_code if binance_code is not None else exc.code}): {message}", "binance_error", 502, binance_code)
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise ExchangeError(f"No se pudo conectar con Binance para verificar la clave: {type(exc).__name__}. No se guardó nada.", "binance_unreachable", 502)

    def _public_get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        return self._raw_get(path, urllib.parse.urlencode(params or {}))

    def _signed_get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        query = dict(params or {})
        query["recvWindow"] = 5000
        query["timestamp"] = int(time.time() * 1000) + self.time_offset
        encoded = urllib.parse.urlencode(query)
        signature = hmac.new(self.api_secret.encode("utf-8"), encoded.encode("utf-8"), hashlib.sha256).hexdigest()
        return self._raw_get(path, encoded + "&signature=" + signature)

    def fetch_readonly_account(self) -> dict[str, Any]:
        server = self._public_get("/fapi/v1/time")
        self.time_offset = int(server["serverTime"]) - int(time.time() * 1000)
        account = self._signed_get("/fapi/v2/account")
        if not isinstance(account, dict) or "assets" not in account:
            raise ExchangeError("Binance devolvió una cuenta inesperada. No se guardó nada.", "unexpected_account")
        assets = account.get("assets") or []
        usdt = next((a for a in assets if a.get("asset") == "USDT"), {})
        positions: list[dict[str, Any]] = []
        for raw in account.get("positions") or []:
            amount = _f(raw.get("positionAmt"))
            if amount == 0:
                continue
            entry, mark = _f(raw.get("entryPrice")), _f(raw.get("markPrice"))
            positions.append({
                "symbol": raw.get("symbol"), "side": "LONG" if amount > 0 else "SHORT", "amount": abs(amount),
                "entry_price": entry, "mark_price": mark,
                "unrealized_pnl": _f(raw.get("unRealizedProfit", raw.get("unrealizedProfit"))),
                "liquidation_price": _f(raw.get("liquidationPrice")), "leverage": int(_f(raw.get("leverage"))),
                "notional": abs(_f(raw.get("notional", amount * mark))),
                "margin_mode": raw.get("marginType") or ("isolated" if raw.get("isolated") else "cross"),
                "position_side": raw.get("positionSide", "BOTH"),
            })
        orders: list[dict[str, Any]] = []
        orders_error = None
        try:
            raw_orders = self._signed_get("/fapi/v1/openOrders")
            for order in raw_orders if isinstance(raw_orders, list) else []:
                orders.append({
                    "symbol": order.get("symbol"), "side": order.get("side"), "type": order.get("type"),
                    "status": order.get("status"), "orig_qty": _f(order.get("origQty")), "price": _f(order.get("price")),
                    "stop_price": _f(order.get("stopPrice")), "reduce_only": bool(order.get("reduceOnly")),
                    "time": int(order.get("time") or 0),
                })
        except ExchangeError as exc:
            orders_error = exc.message
        total_wallet = _f(account.get("totalWalletBalance"))
        total_unrealized = _f(account.get("totalUnrealizedProfit"))
        account_data = {
            "fetched_at": now_ms(),
            "account_type": "Binance USDⓈ-M · Futuros",
            "summary": {
                "wallet_balance": total_wallet or _f(usdt.get("walletBalance")),
                "unrealized_pnl": total_unrealized or _f(usdt.get("unrealizedProfit")),
                "margin_balance": _f(account.get("totalMarginBalance")) or (total_wallet + total_unrealized),
                "available_balance": _f(account.get("availableBalance")) or _f(usdt.get("availableBalance")),
                "maintenance_margin": _f(account.get("totalMaintenanceMargin")) or _f(usdt.get("maintenanceMargin")),
                "usdt_wallet": _f(usdt.get("walletBalance")), "usdt_available": _f(usdt.get("availableBalance")),
                "usdt_margin_balance": _f(usdt.get("marginBalance")), "usdt_unrealized": _f(usdt.get("unrealizedProfit")),
            },
            "positions": positions,
            "open_orders_count": len(orders), "open_orders": orders[:10],
            "orders_error": orders_error,
        }
        return account_data


class RealAccountService:
    """Guarda y consulta la cuenta real en modo lectura. No existe ruta de órdenes."""

    def __init__(self, store: Storage, client_factory: Callable[[str, str], BinanceReadOnlyClient] = BinanceReadOnlyClient):
        self.store = store
        self.client_factory = client_factory

    def status(self) -> dict[str, Any]:
        meta = self.store.credential_meta()
        base = {
            "connected": bool(meta), "read_only": True, "execution_enabled": False,
            "provider": "Binance USDⓈ-M", "notice": "Solo lectura: DesDiBot no puede colocar órdenes ni retirar fondos con esta conexión.",
        }
        if not meta:
            base.update({"account": None, "api_key_hint": None, "fingerprint": None, "verified_at": None})
            return base
        base.update({
            "api_key_hint": meta["api_key_hint"], "fingerprint": meta["fingerprint"],
            "verified_at": meta["verified_at"], "connected_at": meta["created_at"], "updated_at": meta["updated_at"],
            "account": meta["account"],
        })
        return base

    @staticmethod
    def _validate(api_key: Any, api_secret: Any) -> tuple[str, str]:
        if not isinstance(api_key, str) or not isinstance(api_secret, str):
            raise ExchangeError("API Key y API Secret deben ser texto.", "invalid_credentials_input", 422)
        key, secret = api_key.strip(), api_secret.strip()
        if len(key) < 16 or len(secret) < 16 or len(key) > 256 or len(secret) > 256 or any(c.isspace() for c in key + secret):
            raise ExchangeError("Revisa la API Key y el API Secret: deben ser los valores completos, sin espacios.", "invalid_credentials_input", 422)
        return key, secret

    def connect(self, api_key: str, api_secret: str) -> dict[str, Any]:
        key, secret = self._validate(api_key, api_secret)
        account = self.client_factory(key, secret).fetch_readonly_account()
        verified_at = now_ms()
        hint = "••••" + key[-4:]
        fingerprint = hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]
        try:
            key_enc, secret_enc = protect(key), protect(secret)
        except VaultError:
            raise
        self.store.save_exchange_credentials(api_key_enc=key_enc, api_secret_enc=secret_enc, api_key_hint=hint, fingerprint=fingerprint, verified_at=verified_at, account=account)
        self.store.add_log("info", "real_account.connected", f"Cuenta real conectada en modo SOLO LECTURA ({hint}). Credenciales cifradas con Windows DPAPI; ejecución de órdenes bloqueada.")
        return self.status()

    def refresh(self) -> dict[str, Any]:
        creds = self.store.get_exchange_credentials()
        if not creds:
            raise ExchangeError("No hay una cuenta real conectada.", "not_connected", 409)
        try:
            key, secret = unprotect(creds["api_key_enc"]), unprotect(creds["api_secret_enc"])
        except VaultError as exc:
            raise ExchangeError(str(exc), "vault_unavailable", 409)
        account = self.client_factory(key, secret).fetch_readonly_account()
        verified_at = now_ms()
        self.store.update_exchange_account(verified_at, account)
        self.store.add_log("info", "real_account.refreshed", "Lectura de cuenta real actualizada. Sin órdenes enviadas.")
        return self.status()

    def disconnect(self) -> dict[str, Any]:
        removed = self.store.delete_exchange_credentials()
        if removed:
            self.store.add_log("warning", "real_account.disconnected", "Credenciales locales de la cuenta real eliminadas del almacén cifrado.")
        return self.status()
