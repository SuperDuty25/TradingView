"""Cuenta REAL de OKX en SOLO LECTURA. No contiene ningún método de órdenes."""
from __future__ import annotations

import base64
from datetime import datetime, timezone
import hashlib
import hmac
import json
import time
from typing import Any
import urllib.error
import urllib.parse
import urllib.request

from .okx import OkxInstrumentRules, _num
from .real_account import ExchangeError
from .storage import Storage, now_ms
from .vault import unprotect, protect

OKX_LIVE_BASE = "https://www.okx.com"


class OkxReadOnlyClient:
    """Solo GET privados de saldo/posiciones/órdenes. NO existe ruta para crear órdenes."""

    def __init__(self, api_key: str, api_secret: str, passphrase: str, timeout: int = 15):
        self.api_key, self.api_secret, self.passphrase, self.timeout = api_key, api_secret, passphrase, timeout

    def _get(self, path: str, params: dict[str, Any] | None = None) -> list[Any]:
        query = urllib.parse.urlencode(params or {})
        request_path = path + (("?" + query) if query else "")
        ts = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        sign = base64.b64encode(hmac.new(self.api_secret.encode(), (ts + "GET" + request_path).encode(), hashlib.sha256).digest()).decode()
        headers = {"OK-ACCESS-KEY": self.api_key, "OK-ACCESS-SIGN": sign, "OK-ACCESS-TIMESTAMP": ts, "OK-ACCESS-PASSPHRASE": self.passphrase, "x-simulated-trading": "0", "User-Agent": "DesDiBot/read-only-account"}
        try:
            with urllib.request.urlopen(urllib.request.Request(OKX_LIVE_BASE + request_path, headers=headers), timeout=self.timeout) as r:
                raw = json.loads(r.read().decode())
        except urllib.error.HTTPError as exc:
            try: raw = json.loads(exc.read().decode())
            except Exception: raw = {}
            code, msg = str(raw.get("code") or exc.code), str(raw.get("msg") or "OKX rechazó la consulta.")
            if str(raw.get("code")) in ("50101", "50103", "50104", "50105", "50111", "50112", "50113") or exc.code in (401, 403):
                raise ExchangeError("OKX rechazó la autenticación o permisos de lectura. Verifica API Key, Secret y Passphrase de tu cuenta real; no se guardó nada.", "okx_real_permissions", 400)
            raise ExchangeError(f"OKX respondió con error ({code}): {msg[:200]}", "okx_real_error", 502)
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
            raise ExchangeError(f"No se pudo conectar con OKX para leer la cuenta: {type(exc).__name__}. No se guardó nada.", "okx_real_unreachable", 502)
        if str(raw.get("code")) != "0":
            code, msg = str(raw.get("code")), str(raw.get("msg") or "Error OKX")
            if code in ("50101", "50103", "50104", "50105"): raise ExchangeError("OKX rechazó la autenticación de tu cuenta real. Revisa API Key, Secret y Passphrase; no se guardó nada.", "okx_real_permissions", 400)
            raise ExchangeError(f"OKX respondió con error ({code}): {msg[:200]}", "okx_real_error", 502)
        return raw.get("data") or []

    def fetch_readonly_account(self) -> dict[str, Any]:
        balances = self._get("/api/v5/account/balance")
        if not balances: raise ExchangeError("OKX devolvió una cuenta inesperada. No se guardó nada.", "unexpected_account")
        bal = balances[0]; details = bal.get("details") or []; usdt = next((d for d in details if d.get("ccy") == "USDT"), {})
        positions_raw = self._get("/api/v5/account/positions", {"instType": "SWAP"}); positions = []
        for p in positions_raw:
            contracts = _num(p.get("pos"))
            if not contracts: continue
            inst = p.get("instId"); base_amount = _num(p.get("notionalUsd")) and None
            # La cantidad en moneda base requiere ctVal; si falla, se muestra el dato de contratos sin inventar conversión.
            amount = abs(contracts); ccy = str(inst or "").split("-")[0] if inst else ""
            positions.append({"symbol": inst, "side": "LONG" if contracts > 0 else "SHORT", "amount": amount, "amount_unit": "contratos", "base_currency": ccy, "entry_price": _num(p.get("avgPx")), "mark_price": _num(p.get("markPx")), "unrealized_pnl": _num(p.get("upl")), "liquidation_price": _num(p.get("liqPx")), "leverage": int(_num(p.get("lever"))), "notional": _num(p.get("notionalUsd")), "margin_mode": p.get("mgnMode") or "", "position_side": p.get("posSide") or "net", "raw_contracts": contracts})
        orders: list[dict[str, Any]] = []; orders_error = None
        try:
            for o in self._get("/api/v5/trade/orders-pending", {"instType": "SWAP"}): orders.append({"symbol": o.get("instId"), "side": o.get("side"), "type": o.get("ordType"), "status": o.get("state"), "orig_qty": _num(o.get("sz")), "price": _num(o.get("px")), "stop_price": _num(o.get("slTriggerPx")), "reduce_only": str(o.get("reduceOnly")) == "True", "time": int(o.get("cTime") or 0), "kind": "order"})
            for a in self._get("/api/v5/trade/orders-algo-pending", {"instType": "SWAP", "ordType": "conditional,oco"}): orders.append({"symbol": a.get("instId"), "side": a.get("side"), "type": a.get("ordType"), "status": a.get("state"), "orig_qty": _num(a.get("sz")), "price": 0.0, "stop_price": _num(a.get("slTriggerPx")), "take_price": _num(a.get("tpTriggerPx")), "reduce_only": True, "time": int(a.get("cTime") or 0), "kind": "algo"})
        except ExchangeError as exc: orders_error = exc.message
        equity = _num(usdt.get("eq"), _num(bal.get("totalEq"))); avail = _num(usdt.get("availBal")); cash = _num(usdt.get("cashBal"), equity); upl = _num(usdt.get("upl"))
        return {"fetched_at": now_ms(), "account_type": "OKX · Cuenta real (solo lectura)", "read_only": True, "position_mode": self._mode(), "summary": {"wallet_balance": cash, "unrealized_pnl": upl, "margin_balance": equity, "available_balance": avail, "maintenance_margin": _num(usdt.get("imr"), 0.0), "usdt_wallet": cash, "usdt_available": avail, "usdt_margin_balance": equity, "usdt_unrealized": upl}, "positions": positions, "open_orders_count": len(orders), "open_orders": orders[:10], "orders_error": orders_error, "total_equity_usd": _num(bal.get("totalEq"))}

    def _mode(self) -> str:
        try:
            rows = self._get("/api/v5/account/config")
            return str(rows[0].get("posMode") or "") if rows else ""
        except ExchangeError: return ""


class OkxRealAccountService:
    """Solo lectura. Guarda credenciales reales OKX separadas de OKX Demo y Binance."""
    def __init__(self, store: Storage, client_factory=OkxReadOnlyClient): self.store, self.client_factory = store, client_factory

    def status(self) -> dict[str, Any]:
        meta = self.store.okx_real_credential_meta(); base = {"connected": bool(meta), "read_only": True, "execution_enabled": False, "provider": "OKX · Cuenta real", "notice": "Solo lectura: DesDiBot no puede colocar órdenes ni retirar fondos con esta conexión."}
        if not meta: base.update({"account": None, "api_key_hint": None, "fingerprint": None, "verified_at": None}); return base
        base.update({"api_key_hint": meta["api_key_hint"], "fingerprint": meta["fingerprint"], "verified_at": meta["verified_at"], "connected_at": meta["created_at"], "updated_at": meta["updated_at"], "account": meta["account"]}); return base

    def _keys(self):
        creds = self.store.get_okx_real_credentials()
        if not creds: raise ExchangeError("No hay una cuenta real OKX conectada.", "not_connected", 409)
        return unprotect(creds["api_key_enc"]), unprotect(creds["api_secret_enc"]), unprotect(creds["passphrase_enc"])

    def connect(self, api_key: str, api_secret: str, passphrase: str) -> dict[str, Any]:
        key, secret, phrase = (api_key.strip() if isinstance(api_key, str) else ""), (api_secret.strip() if isinstance(api_secret, str) else ""), (passphrase.strip() if isinstance(passphrase, str) else "")
        if len(key) < 8 or len(secret) < 8 or len(phrase) < 4 or any(c.isspace() for c in key+secret+phrase): raise ExchangeError("Revisa API Key, Secret y Passphrase de OKX: deben estar completos y sin espacios.", "invalid_credentials_input", 422)
        account = self.client_factory(key, secret, phrase).fetch_readonly_account(); now = now_ms()
        self.store.save_okx_real_credentials(api_key_enc=protect(key), api_secret_enc=protect(secret), passphrase_enc=protect(phrase), api_key_hint="••••" + key[-4:], fingerprint=hashlib.sha256(key.encode()).hexdigest()[:16], verified_at=now, account=account)
        self.store.add_log("info", "okx_real.connected", "Cuenta real OKX conectada en modo SOLO LECTURA. Credenciales cifradas DPAPI; ejecución de órdenes bloqueada.")
        return self.status()

    def refresh(self) -> dict[str, Any]:
        key, secret, phrase = self._keys(); account = self.client_factory(key, secret, phrase).fetch_readonly_account(); self.store.update_okx_real_account(now_ms(), account); self.store.add_log("info", "okx_real.refreshed", "Lectura de cuenta real OKX actualizada. Sin órdenes enviadas."); return self.status()

    def disconnect(self) -> dict[str, Any]:
        if self.store.delete_okx_real_credentials(): self.store.add_log("warning", "okx_real.disconnected", "Credenciales locales de cuenta real OKX eliminadas.")
        return self.status()
