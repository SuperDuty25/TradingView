"""Servicio de trading para Binance Futures Testnet.

Estado separado de Demo y de la credencial real de solo lectura. Las únicas
órdenes que este módulo puede enviar usan el cliente con host Testnet forzado.
"""
from __future__ import annotations

import asyncio
from contextlib import suppress
import hashlib
import json
import threading
import time
from typing import Any, Callable

from .config import ConfigError
from .market import MarketError, fetch_klines, fetch_recent
from .service import ServiceError, iso_utc
from .timeutil import caracas_day_start_ms
from .storage import Storage, now_ms
from .strategy import Bar, scan_signals
from .testnet import (
    TESTNET_BASE, BinanceTestnetClient, TestnetError, TestnetExecutionAdapter,
    TestnetOrderNotFound, plain,
)
from .vault import VaultError, protect, unprotect


def _default_history(symbol: str, interval: str, limit: int = 1500) -> list[Bar]:
    return fetch_klines(symbol, interval, limit, base_url=TESTNET_BASE)


def _default_recent(symbol: str, interval: str, limit: int = 6) -> list[dict[str, Any]]:
    return fetch_recent(symbol, interval, limit, base_url=TESTNET_BASE)


class TestnetTradingService:
    """Credenciales Testnet, datos de Testnet y bucle de ejecución protegido."""

    __test__ = False

    def __init__(self, store: Storage, *, auto_market: bool = False, client_factory: Callable[[str, str], Any] = BinanceTestnetClient, fetch_history: Callable[..., list[Bar]] | None = None, fetch_recent_fn: Callable[..., list[dict[str, Any]]] | None = None, poll_seconds: float | None = None):
        self.store = store
        self.auto_market = auto_market
        self.client_factory = client_factory
        self._fetch_history = fetch_history or _default_history
        self._fetch_recent = fetch_recent_fn or _default_recent
        self.poll_seconds = max(1.0, float(poll_seconds or 2.0))
        self._lock = threading.RLock()
        self.enabled = store.get_meta("testnet_enabled") == "1"
        self.blocked_reason = store.get_meta("testnet_block_reason") or ""
        self.position = store.load_testnet_position()
        self.history: list[Bar] = []
        self.history_symbol: str | None = None
        self.history_tf: str | None = None
        self._task: asyncio.Task[Any] | None = None
        self._closing = False
        self._last_loop_error = ""
        self._last_error_log = 0.0
        self._last_risk_log = 0.0
        self._last_signal: dict[str, Any] | None = None
        self.market: dict[str, Any] = {"connected": False, "source": "Binance Futures Testnet", "error": None, "last_update": None, "price": None}

    # --------------------------------------------------------------- ciclo de vida
    async def start_background(self) -> None:
        if self.store.testnet_credential_meta():
            await asyncio.to_thread(self._recover_startup)
        if self.auto_market:
            self._task = asyncio.create_task(self._loop(), name="desdibot-testnet")

    async def shutdown(self) -> None:
        self._closing = True
        if self._task:
            self._task.cancel()
            with suppress(asyncio.CancelledError):
                await self._task
            self._task = None

    async def _loop(self) -> None:
        while not self._closing:
            try:
                if self.store.testnet_credential_meta() and (self.enabled or self.position):
                    await asyncio.to_thread(self._step_guarded)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                msg = f"{type(exc).__name__}: {exc}"[:250]
                now = time.time()
                if msg != self._last_loop_error or now - self._last_error_log > 60:
                    self._log("warning", "testnet.loop_error", f"Revisión Testnet falló: {msg}. Se reintentará sin abrir nuevas entradas si no puede reconciliarse.")
                    self._last_loop_error, self._last_error_log = msg, now
            await asyncio.sleep(self.poll_seconds)

    def _step_guarded(self) -> None:
        with self._lock:
            if not self.store.testnet_credential_meta() or not (self.enabled or self.position):
                return
            self.step_once()

    def _recover_startup(self) -> None:
        with self._lock:
            if not self.store.testnet_credential_meta():
                return
            try:
                client = self._client()
                adapter = self._make_adapter(client)
                if self.position:
                    self._monitor_position(client, adapter, now_ms())
                    self._capture_account(client)
                    return
                account = self._capture_account(client)
                if account.get("positions") or account.get("open_orders_count"):
                    self._block("external_activity", "Testnet tiene posiciones u órdenes ajenas al registro local. No se abrirán entradas hasta reconciliar manualmente.")
                else:
                    self._log("info", "testnet.recovered", "Reinicio seguro: Testnet sin posiciones ni crédito de órdenes; estado local coherente.")
            except (TestnetError, VaultError) as exc:
                self._block("startup_reconcile_failed", f"No se pudo reconciliar Testnet al iniciar: {getattr(exc, 'code', type(exc).__name__)}.")

    # --------------------------------------------------------------- utilidades
    def _make_adapter(self, client: Any) -> TestnetExecutionAdapter:
        return TestnetExecutionAdapter(client)

    def _log(self, level: str, event: str, message: str, data: dict[str, Any] | None = None) -> None:
        self.store.add_log(level, event, message, data)

    def _keys(self) -> tuple[str, str]:
        creds = self.store.get_testnet_credentials()
        if not creds:
            raise ServiceError("Primero conecta tu cuenta Binance Futures Testnet.", 409, "testnet_not_connected")
        try:
            return unprotect(creds["api_key_enc"]), unprotect(creds["api_secret_enc"])
        except VaultError as exc:
            raise TestnetError(str(exc), "vault_error", 500)

    def _client(self) -> Any:
        key, secret = self._keys()
        return self.client_factory(key, secret)

    @staticmethod
    def _validate_key(api_key: Any, api_secret: Any) -> tuple[str, str]:
        if not isinstance(api_key, str) or not isinstance(api_secret, str):
            raise TestnetError("API Key y API Secret deben ser texto.", "invalid_credentials_input", 422)
        key, secret = api_key.strip(), api_secret.strip()
        if len(key) < 16 or len(secret) < 16 or len(key) > 256 or len(secret) > 256 or any(c.isspace() for c in key + secret):
            raise TestnetError("Revisa la API Key y el API Secret de Testnet: deben ser los valores completos, sin espacios.", "invalid_credentials_input", 422)
        return key, secret

    def _block(self, reason: str, message: str) -> None:
        self.blocked_reason = reason
        self.enabled = False
        self.store.set_meta("testnet_block_reason", reason)
        self.store.set_meta("testnet_enabled", "0")
        self._log("error", "testnet.blocked", message, {"reason": reason})

    def _capture_account(self, client: Any) -> dict[str, Any]:
        raw = client.account_snapshot()
        orders = client.open_orders()
        fetched = now_ms()
        wallet = float(raw.get("wallet_balance") or 0)
        unreal = float(raw.get("unrealized_pnl") or 0)
        account = {
            "fetched_at": fetched, "account_type": "Binance Futures Testnet · USDⓈ-M",
            "summary": {"wallet_balance": wallet, "available_balance": float(raw.get("available_balance") or 0), "unrealized_pnl": unreal, "margin_balance": wallet + unreal},
            "positions": raw.get("positions") or [], "open_orders_count": len(orders), "open_orders": orders[:10],
        }
        self.store.update_testnet_account(fetched, account)
        return account

    # --------------------------------------------------------------- credenciales
    def connect(self, api_key: Any, api_secret: Any) -> dict[str, Any]:
        with self._lock:
            if self.enabled or self.position:
                raise ServiceError("Detén Testnet y cierra su posición antes de cambiar credenciales.", 409, "testnet_in_use")
            key, secret = self._validate_key(api_key, api_secret)
            client = self.client_factory(key, secret)
            snapshot = client.account_snapshot()
            mode = client.position_mode()
            orders = client.open_orders()
            symbol = self.store.latest_config_info()["config"]["symbol"]
            client.instrument_rules(symbol)
            wallet = float(snapshot.get("wallet_balance") or 0)
            unreal = float(snapshot.get("unrealized_pnl") or 0)
            account = {
                "fetched_at": now_ms(), "account_type": "Binance Futures Testnet · USDⓈ-M",
                "summary": {"wallet_balance": wallet, "available_balance": float(snapshot.get("available_balance") or 0), "unrealized_pnl": unreal, "margin_balance": wallet + unreal},
                "positions": snapshot.get("positions") or [], "open_orders_count": len(orders), "open_orders": orders[:10],
                "position_mode": mode,
            }
            verified = now_ms(); hint = "••••" + key[-4:]
            fingerprint = hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]
            self.store.save_testnet_credentials(api_key_enc=protect(key), api_secret_enc=protect(secret), api_key_hint=hint, fingerprint=fingerprint, verified_at=verified, account=account)
            if self.store.get_meta("testnet_initial_equity") is None:
                self.store.set_meta("testnet_initial_equity", str(wallet))
            self.blocked_reason = ""
            self.store.set_meta("testnet_block_reason", "")
            self._log("info", "testnet.connected", f"Binance Futures Testnet conectado en SOLO CUENTA DE PRUEBA ({hint}). Credenciales cifradas DPAPI por separado de la cuenta real.")
            if mode != "ONE_WAY":
                self._log("warning", "testnet.hedge_mode", "La cuenta Testnet está en modo Hedge; el bot no abrirá órdenes hasta cambiarla a modo unilateral en Binance Testnet.")
            if snapshot.get("positions") or orders:
                self._log("warning", "testnet.not_clean", "La cuenta Testnet ya tiene posiciones u órdenes. No se tocarán; el bot no se armará hasta estar limpia.")
            return self.status()

    def refresh_account(self) -> dict[str, Any]:
        with self._lock:
            self._capture_account(self._client())
            self._log("info", "testnet.account_refreshed", "Saldo y posiciones de Binance Futures Testnet actualizados. No se enviaron órdenes.")
            return self.status()

    def disconnect(self) -> dict[str, Any]:
        with self._lock:
            if self.enabled or self.position:
                raise ServiceError("Detén las entradas y cierra la posición Testnet antes de desconectar.", 409, "testnet_in_use")
            removed = self.store.delete_testnet_credentials()
            self.store.set_meta("testnet_enabled", "0"); self.enabled = False
            self.blocked_reason = ""; self.store.set_meta("testnet_block_reason", "")
            self.store.set_meta("testnet_initial_equity", "")
            self.store.clear_testnet_journal()
            self.history = []; self.history_symbol = None; self.history_tf = None
            for key in list(self.store.conn.execute("SELECT key FROM meta WHERE key LIKE 'testnet_last_bar:%'").fetchall()):
                self.store.conn.execute("DELETE FROM meta WHERE key=?", (key["key"],))
            self.store.conn.commit()
            if removed:
                self._log("warning", "testnet.disconnected", "Credenciales locales de Binance Futures Testnet eliminadas del almacén cifrado. La cuenta real no fue tocada.")
            return self.status()

    def _get_limits(self) -> dict[str, float]:
        def num(key: str, default: float) -> float:
            try:
                return float(self.store.get_meta(key) or default)
            except (TypeError, ValueError):
                return default
        return {"daily_loss_limit": num("testnet_daily_loss_limit", 5.0), "max_trades_per_day": int(num("testnet_max_trades_per_day", 3))}

    def update_settings(self, *, daily_loss_limit: float, max_trades_per_day: int) -> dict[str, Any]:
        if isinstance(daily_loss_limit, bool) or not isinstance(daily_loss_limit, (int, float)) or daily_loss_limit <= 0 or daily_loss_limit > 100000:
            raise ServiceError("El límite de pérdida diaria debe ser un número positivo razonable en USDT ficticios.", 422, "invalid_testnet_limit")
        if isinstance(max_trades_per_day, bool) or not isinstance(max_trades_per_day, int) or max_trades_per_day < 1 or max_trades_per_day > 100:
            raise ServiceError("El máximo de operaciones diarias debe ser un entero entre 1 y 100.", 422, "invalid_testnet_limit")
        self.store.set_meta("testnet_daily_loss_limit", str(float(daily_loss_limit)))
        self.store.set_meta("testnet_max_trades_per_day", str(int(max_trades_per_day)))
        self._log("info", "testnet.settings", f"Límites Testnet guardados: pérdida diaria {float(daily_loss_limit):.2f} USDT ficticios, máximo {max_trades_per_day} operaciones/día.")
        return self.status()

    # --------------------------------------------------------------- riesgo
    def _risk(self) -> dict[str, Any]:
        limits = self._get_limits()
        day_start = caracas_day_start_ms(time.time() * 1000)
        today = [t for t in self.store.testnet_trades(200) if int(t["exit_ts"]) >= day_start]
        realized = sum(float(t["pnl"]) for t in today)
        return {**limits, "trades_today": len(today), "realized_pnl_today": realized, "loss_limit_reached": realized <= -float(limits["daily_loss_limit"]), "trade_limit_reached": len(today) >= int(limits["max_trades_per_day"])}

    def _risk_allows(self) -> tuple[bool, str]:
        risk = self._risk()
        if risk["loss_limit_reached"]:
            return False, f"límite de pérdida diaria alcanzado ({risk['realized_pnl_today']:+.2f} USDT estimados)"
        if risk["trade_limit_reached"]:
            return False, f"máximo de {risk['max_trades_per_day']} operaciones diarias alcanzado"
        return True, ""

    # --------------------------------------------------------------- controles
    def start_bot(self) -> dict[str, Any]:
        with self._lock:
            if self.enabled:
                return self.status()
            cfg = self.store.latest_config_info()["config"]
            if cfg.get("usarBE"):
                raise ServiceError("El break-even automático todavía no está habilitado para Testnet. Desactiva «Usar break-even» en Parámetros antes de armar el bot.", 409, "testnet_be_unsupported")
            client = self._client()
            adapter = self._make_adapter(client)
            self._assert_safe_to_arm(adapter)
            account = self._capture_account(client)
            wallet = float(account["summary"]["wallet_balance"])
            if wallet <= 0:
                raise ServiceError("La cuenta Binance Futures Testnet no tiene saldo ficticio. Obtén fondos del faucet de Testnet antes de armarla.", 409, "testnet_no_funds")
            self.enabled = True
            self.blocked_reason = ""
            self.store.set_meta("testnet_enabled", "1"); self.store.set_meta("testnet_block_reason", "")
            self._log("info", "testnet.start", "Bot TESTNET armado: evaluará velas cerradas de Testnet y podrá enviar órdenes con dinero ficticio.")
            return self.status()

    def _assert_safe_to_arm(self, adapter: TestnetExecutionAdapter) -> None:
        try:
            if self.position:
                rec = adapter.recover(self.position["symbol"])
                if rec["state"] != "OPEN_PROTECTED":
                    raise ServiceError("Hay una posición Testnet sin protección confirmada. Usa «Reconciliar» o revisa Binance Testnet antes de armar.", 409, "testnet_position_unprotected")
            else:
                adapter._assert_clean()
        except TestnetError as exc:
            raise ServiceError(f"Testnet no está lista para armar: {exc.message}", 409, exc.code)

    def stop_bot(self) -> dict[str, Any]:
        with self._lock:
            if self.enabled:
                self.enabled = False
                self.store.set_meta("testnet_enabled", "0")
                suffix = " La posición Testnet abierta sigue gestionándose con sus protecciones." if self.position else ""
                self._log("info", "testnet.stop", "Entradas TESTNET detenidas." + suffix)
            return self.status()

    def close_all(self, *, confirmed: bool = False) -> dict[str, Any]:
        if not confirmed:
            raise ServiceError("El cierre total de Testnet requiere confirmación explícita.", 409, "confirmation_required")
        with self._lock:
            if not self.position:
                return self.status()
            client = self._client()
            adapter = self._make_adapter(client)
            pos = self.position
            try:
                result = adapter.close_position(pos["symbol"], client_base=pos["base"] + "-man")
            except TestnetError as exc:
                if exc.uncertain:
                    self._block("close_uncertain", "No se confirmó el cierre manual de Testnet. Reconciliar con Binance antes de reintentar.")
                raise
            self._record_close(pos, float(result["exit_price"] or 0), "Manual")
            self._log("info", "testnet.close_all", "Cierre total TESTNET ejecutado con reduceOnly y confirmado por el exchange.")
            with suppress(Exception):
                self._capture_account(client)
            return self.status()

    def reconcile(self) -> dict[str, Any]:
        with self._lock:
            client = self._client()
            adapter = self._make_adapter(client)
            if self.position:
                self._monitor_position(client, adapter, now_ms())
            rec = adapter.recover(self.store.latest_config_info()["config"]["symbol"])
            if rec["state"] == "FLAT" and not self.position and rec.get("open_orders") == []:
                self.blocked_reason = ""; self.store.set_meta("testnet_block_reason", "")
                self._log("info", "testnet.reconciled", "Reconciliación Testnet correcta: cuenta limpia, sin posiciones ni órdenes.")
            elif self.position and rec["state"] == "OPEN_PROTECTED":
                self.blocked_reason = ""; self.store.set_meta("testnet_block_reason", "")
                self._log("info", "testnet.reconciled", "Posición Testnet confirmada con Stop Loss y Take Profit protectores.")
            else:
                raise ServiceError("Testnet todavía tiene posiciones u órdenes que requieren revisión manual. No se desbloqueó.", 409, "testnet_not_clean")
            with suppress(Exception):
                self._capture_account(client)
            return self.status()

    # --------------------------------------------------------------- ejecución
    def _ensure_history(self, client: Any, symbol: str, tf: str) -> None:
        if self.history_symbol == symbol and self.history_tf == tf and self.history:
            return
        bars = self._fetch_history(symbol, tf, 1500)
        clean: list[Bar] = []
        for b in sorted(bars, key=lambda x: x.t):
            if not clean or b.t > clean[-1].t:
                clean.append(b)
        if not clean:
            raise MarketError("Testnet devolvió historial vacío.")
        self.history = clean[-2500:]; self.history_symbol, self.history_tf = symbol, tf
        key = f"testnet_last_bar:{symbol}:{tf}"
        stored = self.store.get_meta(key)
        if stored is None:
            self.store.set_meta(key, str(self.history[-1].t))  # No operar señales históricas al estrenar feed.
        self.market.update(connected=True, error=None, price=self.history[-1].c, last_update=now_ms())

    def _risk_skip_log(self, message: str) -> None:
        now = time.time()
        if now - self._last_risk_log > 30:
            self._log("warning", "testnet.risk_block", "Señal Testnet omitida: " + message + ".")
            self._last_risk_log = now

    def _on_closed_bar(self, bar: Bar, cfg: dict[str, Any], info: dict[str, Any], client: Any, adapter: TestnetExecutionAdapter) -> None:
        key = f"testnet_last_bar:{bar.symbol if hasattr(bar, 'symbol') else cfg['symbol']}:{cfg['chartTf']}"
        self.store.set_meta(key, str(bar.t)); self.market.update(last_closed_bar=bar.t)
        if self.position or not self.enabled or self.blocked_reason:
            return
        allowed, why = self._risk_allows()
        if not allowed:
            self._risk_skip_log(why); return
        try:
            signals = scan_signals(self.history, cfg)
        except Exception as exc:
            self._log("error", "testnet.engine_error", f"Motor SMC no pudo evaluar vela Testnet: {type(exc).__name__}: {exc}")
            return
        sig = next((s for s in signals if int(s["bar_time"]) == bar.t), None)
        if sig is None:
            return
        self._last_signal = dict(sig)
        side = int(sig["side"])
        if (cfg["dirOp"] == "Solo largos" and side < 0) or (cfg["dirOp"] == "Solo cortos" and side > 0):
            self._log("info", "testnet.signal_skipped", "Señal Testnet ignorada por «Dirección permitida».")
            return
        account = self._capture_account(client)
        equity = float(account["summary"]["wallet_balance"])
        base = "tn" + hashlib.sha256(f"{cfg['symbol']}:{cfg['chartTf']}:{bar.t}:{info['version']}".encode()).hexdigest()[:16]
        try:
            plan = adapter.prepare_entry(symbol=cfg["symbol"], side=side, entry_ref=float(sig["entry_ref"]), stop_price=float(sig["sl"]), take_price=float(sig["tp"]), equity=equity, cfg=cfg, client_base=base, meta={"bar_time": bar.t, "config_version": info["version"], "config_hash": info["hash"]})
        except TestnetError as exc:
            self._log("warning", "testnet.signal_skipped", f"Señal Testnet no ejecutada: {exc.message}", {"code": exc.code})
            return
        try:
            state = adapter.execute_entry(plan)
        except TestnetError as exc:
            self._log("error", "testnet.entry_failed", f"Entrada Testnet fallida: {exc.message}", {"code": exc.code, "uncertain": exc.uncertain, "details": exc.details})
            if exc.code in ("entry_uncertain", "emergency_unconfirmed", "position_mismatch", "protection_failed", "entry_price_outside_protection", "close_uncertain", "preflight_failed", "cancel_failed"):
                # protection_failed con flatten confirmado deja cuenta plana; aun así exigimos revisión y rearme.
                self._block(exc.code, "Ejecución Testnet no confirmada como protegida; entradas desarmadas hasta reconciliar.")
            with suppress(Exception):
                self._capture_account(client)
            return
        pos = dict(state)
        pos.update({"base": plan.client_base, "config_json": json.dumps(cfg, ensure_ascii=False), "config_version": int(info["version"]), "config_hash": info["hash"], "risk_unit": abs(float(plan.entry_reference) - float(plan.stop_price)), "risk_budget": float(plan.risk_budget), "signal_time": bar.t, "be_moved": False})
        self.store.save_testnet_position(pos); self.position = pos
        self._log("success", "testnet.trade_open", f"TESTNET {'LARGO' if side == 1 else 'CORTO'} {pos['symbol']} entrada {pos['entry_price']:.2f} · cantidad {plain(plan.quantity)} · SL {pos['stop_price']:.2f} · TP {pos['take_price']:.2f}. Protecciones confirmadas en exchange.", {"side": side, "qty": pos["quantity"], "entry": pos["entry_price"], "stop": pos["stop_price"], "take": pos["take_price"], "config_version": info["version"], "entry_order_id": pos.get("entry_order_id")})
        with suppress(Exception):
            self._capture_account(client)

    def _find_exit(self, client: Any, pos: dict[str, Any]) -> tuple[str, float, str | None]:
        for key, reason in (("stop_client_id", "SL"), ("take_client_id", "TP")):
            cid = pos.get(key)
            if not cid:
                continue
            try:
                order = client.query_order(pos["symbol"], cid)
            except Exception:
                continue
            if order.get("status") == "FILLED":
                price = float(order.get("avg_price") or order.get("stop_price") or 0)
                if price <= 0 and self.history:
                    price = float(self.history[-1].c)
                return reason, price, str(order.get("order_id") or "")
        fallback = float(self.history[-1].c) if self.history else float(pos.get("entry_price") or 0)
        return "Cierre externo", fallback, None

    def _record_close(self, pos: dict[str, Any], exit_price: float, reason: str, exit_order_id: str | None = None) -> dict[str, Any]:
        if exit_price <= 0:
            exit_price = float(pos.get("entry_price") or 0)
        qty, side, entry = float(pos["quantity"]), int(pos["side"]), float(pos["entry_price"])
        try:
            cfg = json.loads(pos.get("config_json") or "{}")
        except Exception:
            cfg = {}
        comision = float(cfg.get("comision", 0.05))
        gross = (exit_price - entry) * qty * side
        fees = (entry + exit_price) * qty * comision / 100.0
        pnl = gross - fees
        risk = abs(entry - float(pos.get("stop_price") or entry)) * qty
        now = now_ms()
        trade = {"symbol": pos["symbol"], "side": side, "qty": qty, "entry_price": entry, "exit_price": exit_price, "entry_ts": int(pos["opened_at"]), "exit_ts": now, "stop_price": float(pos["stop_price"]), "take_price": float(pos["take_price"]), "gross_pnl": gross, "fees": fees, "pnl": pnl, "r_multiple": pnl / risk if risk > 0 else 0.0, "reason": reason, "entry_order_id": str(pos.get("entry_order_id") or ""), "exit_order_id": exit_order_id, "config_version": int(pos.get("config_version") or 1)}
        self.store.insert_testnet_trade(trade); self.store.delete_testnet_position(); self.position = None
        self._log("success" if pnl > 0 else "warning", "testnet.trade_close", f"TESTNET cerrado por {reason}: PnL neto estimado {pnl:+.2f} USDT · R {trade['r_multiple']:+.2f}. El saldo real de Testnet se lee del exchange.", {"trade": {k: trade[k] for k in ("symbol", "side", "qty", "entry_price", "exit_price", "pnl", "r_multiple", "reason")}})
        return trade

    def _monitor_position(self, client: Any, adapter: TestnetExecutionAdapter, now: int) -> None:
        pos = self.position
        if not pos:
            return
        symbol = pos["symbol"]
        try:
            rec = adapter.recover(symbol)
        except TestnetError as exc:
            self._block("reconcile_error", f"No se pudo reconciliar la posición Testnet: {exc.message}")
            return
        if rec["state"] == "FLAT":
            reason, price, order_id = self._find_exit(client, pos)
            self._record_close(pos, price, reason, order_id)
            if reason == "Cierre externo":
                self._block("external_close_unknown", "La posición Testnet desapareció sin orden SL/TP local identificable. Revisa el historial del exchange antes de rearmar.")
            return
        if rec["state"] == "OPEN_UNPROTECTED":
            self._log("error", "testnet.protection_lost", "Posición Testnet sin SL/TP confirmados. Se intentará cierre de emergencia reduceOnly.")
            try:
                result = adapter.close_position(symbol, client_base=pos["base"] + "-emg")
                self._record_close(pos, float(result.get("exit_price") or 0), "Protección ausente")
                self._block("protection_lost", "Posición Testnet cerrada de emergencia por protección ausente; se requiere revisión y rearme.")
            except TestnetError as exc:
                self._block(exc.code if exc.uncertain else "emergency_close_failed", f"No se confirmó el cierre de emergencia Testnet: {exc.message}")
            return
        actual = rec["position"]
        if actual is None or (float(actual["amount"]) > 0) != (int(pos["side"]) > 0) or abs(float(actual["amount"]) - float(pos["quantity"])) > max(1e-9, abs(float(pos["quantity"])) * 1e-6):
            self._block("position_mismatch", "La posición Testnet observada no coincide con la registrada. No se enviarán más órdenes hasta reconciliar.")
            return
        try:
            cfg = json.loads(pos.get("config_json") or "{}")
            max_hours = float(cfg.get("maxHoras", 48))
        except Exception:
            max_hours = 48.0
        if max_hours > 0 and now - int(pos["opened_at"]) >= max_hours * 3600 * 1000:
            try:
                result = adapter.close_position(symbol, client_base=pos["base"] + "-time")
                self._record_close(pos, float(result.get("exit_price") or 0), "Tiempo máx.")
                self._log("info", "testnet.time_exit", "Posición Testnet cerrada por tiempo máximo con reduceOnly confirmado.")
            except TestnetError as exc:
                if exc.uncertain:
                    self._block("time_close_uncertain", "No se confirmó el cierre Testnet por tiempo máximo. Reconciliar con el exchange.")
                else:
                    self._log("error", "testnet.time_exit_failed", f"No se pudo cerrar Testnet por tiempo máximo: {exc.message}")

    def step_once(self, now: int | None = None) -> None:
        """Un ciclo síncrono; el bucle de producción lo ejecuta en otro hilo."""
        with self._lock:
            if not self.store.testnet_credential_meta():
                return
            client = self._client()
            adapter = self._make_adapter(client)
            if self.position:
                self._monitor_position(client, adapter, int(now or now_ms()))
            cfg_info = self.store.latest_config_info(); cfg = cfg_info["config"]
            symbol, tf = cfg["symbol"], cfg["chartTf"]
            try:
                self._ensure_history(client, symbol, tf)
                recent = self._fetch_recent(symbol, tf, 6)
                if recent:
                    self.market.update(price=float(recent[-1]["c"]), last_update=now_ms(), connected=True, error=None)
                last = self.store.get_meta(f"testnet_last_bar:{symbol}:{tf}")
                last_t = int(last) if last is not None else 0
                for k in recent:
                    if not bool(k.get("x")):
                        continue
                    t = int(k["t"])
                    if t <= last_t:
                        continue
                    bar = Bar(t, float(k["o"]), float(k["h"]), float(k["l"]), float(k["c"]), float(k.get("v", 0)))
                    if not self.history or t > self.history[-1].t:
                        self.history.append(bar); self.history = self.history[-2500:]
                    self.store.set_meta(f"testnet_last_bar:{symbol}:{tf}", str(t))
                    self._on_closed_bar(bar, cfg, cfg_info, client, adapter)
                    last_t = t
                    if self.position or self.blocked_reason or not self.enabled:
                        # Tras abrir o bloquear no procesar más velas antiguas acumuladas en el mismo ciclo.
                        break
                if self.enabled or self.position:
                    with suppress(Exception):
                        self._capture_account(client)
            except (MarketError, TestnetError) as exc:
                self.market.update(connected=False, error=f"{type(exc).__name__}: {exc}"[:250])
                raise

    # --------------------------------------------------------------- vista pública
    def _public_position(self) -> dict[str, Any] | None:
        pos = self.position
        if not pos:
            return None
        p = {k: v for k, v in pos.items() if k not in ("config_json", "base", "stop_client_id", "take_client_id", "entry_client_id", "meta")}
        p.update({"side_label": "LARGO" if int(pos["side"]) > 0 else "CORTO", "opened_at_iso": iso_utc(pos.get("opened_at")), "stop_price": float(pos["stop_price"]), "take_price": float(pos["take_price"]), "entry_price": float(pos["entry_price"]), "quantity": float(pos["quantity"])})
        return p

    def status(self) -> dict[str, Any]:
        with self._lock:
            meta = self.store.testnet_credential_meta()
            connected = meta is not None
            risk = self._risk()
            cfg = self.store.latest_config_info()["config"]
            if not connected:
                phase, label = "not_connected", "Sin conectar"
            elif self.blocked_reason:
                phase, label = "blocked", "Binance - Testnet bloqueado · revisar"
            elif self.position and self.enabled:
                phase, label = "running_in_position", "Binance - Testnet · posición abierta"
            elif self.position:
                phase, label = "stopped_in_position", "Binance - Testnet · gestionando posición"
            elif self.enabled:
                phase, label = "armed_flat", "Binance - Testnet · armado"
            else:
                phase, label = "idle", "Binance - Testnet conectado · detenido"
            trades = []
            for row in self.store.testnet_trades(30):
                t = dict(row); t["side_label"] = "LARGO" if int(t["side"]) > 0 else "CORTO"; t["entry_time"] = iso_utc(t["entry_ts"]); t["exit_time"] = iso_utc(t["exit_ts"]); trades.append(t)
            logs = [x for x in self.store.logs(120) if str(x.get("event", "")).startswith("testnet.")][:12]
            account = meta.get("account") if meta else None
            return {
                "connected": connected, "api_key_hint": meta.get("api_key_hint") if meta else None, "fingerprint": meta.get("fingerprint") if meta else None,
                "verified_at": meta.get("verified_at") if meta else None, "updated_at": meta.get("updated_at") if meta else None,
                "enabled": self.enabled, "blocked_reason": self.blocked_reason or None, "phase": phase, "phase_label": label,
                "account": account, "position": self._public_position(), "trades": trades, "risk": risk, "logs": logs,
                "market": {"connected": self.market.get("connected"), "symbol": cfg["symbol"], "chart_tf": cfg["chartTf"], "price": self.market.get("price"), "last_update": iso_utc(self.market.get("last_update")), "error": self.market.get("error")},
                "execution": {"venue": "Binance - Testnet", "money": "ficticio", "max_positions": 1, "break_even_supported": False, "uses_testnet_market_data": True},
                "notice": "Solo Binance Futures Testnet. Las órdenes no tocan tu cuenta real. El PnL del historial local es bruto estimado con comisión configurada; el saldo y posiciones de arriba son los reales de Testnet.",
            }
