"""Servicio OKX Demo Trading aislado de Demo, de Binance y de la cuenta real."""
from __future__ import annotations

import asyncio
from contextlib import suppress
import hashlib
import json
import threading
import time
from typing import Any, Callable
from urllib.parse import quote

from .market import MarketError
from .okx import OkxDemoClient, OkxError, OkxExecutionAdapter, OkxReadOnlyMarket, okx_inst_id
from .service import ServiceError, iso_utc
from .storage import Storage, now_ms
from .strategy import Bar, scan_signals
from .timeutil import APP_TIMEZONE, APP_UTC_OFFSET, caracas_day_start_ms
from .vault import VaultError, protect, unprotect


class OkxTradingService:
    __test__ = False

    def __init__(self, store: Storage, *, auto_market: bool = False, client_factory: Callable[..., Any] = OkxDemoClient, poll_seconds: float | None = None):
        self.store, self.auto_market, self.client_factory = store, auto_market, client_factory
        self.poll_seconds = max(1.0, float(poll_seconds or 2.0))
        self._lock = threading.RLock(); self._task: asyncio.Task[Any] | None = None; self._closing = False
        self.enabled = store.get_meta("okx_enabled") == "1"; self.blocked_reason = store.get_meta("okx_block_reason") or ""
        self.position = store.load_okx_position(); self.history: list[Bar] = []; self.history_inst: str | None = None; self.history_tf: str | None = None
        self._last_error = ""; self._last_error_log = 0.0; self._last_risk_log = 0.0
        self.market: dict[str, Any] = {"connected": False, "source": "OKX Demo Trading", "error": None, "last_update": None, "price": None}

    async def start_background(self) -> None:
        if self.store.okx_credential_meta(): await asyncio.to_thread(self._recover_startup)
        if self.auto_market: self._task = asyncio.create_task(self._loop(), name="desdibot-okx")

    async def shutdown(self) -> None:
        self._closing = True
        if self._task:
            self._task.cancel()
            with suppress(asyncio.CancelledError): await self._task
            self._task = None

    async def _loop(self) -> None:
        while not self._closing:
            try:
                if self.store.okx_credential_meta() and (self.enabled or self.position): await asyncio.to_thread(self._step_guarded)
            except asyncio.CancelledError: raise
            except Exception as exc:
                msg = f"{type(exc).__name__}: {exc}"[:220]; now = time.time()
                if msg != self._last_error or now - self._last_error_log > 60:
                    self._log("warning", "okx.loop_error", f"Revisión OKX falló: {msg}. Se reintentará."); self._last_error, self._last_error_log = msg, now
            await asyncio.sleep(self.poll_seconds)

    def _step_guarded(self) -> None:
        with self._lock:
            if self.store.okx_credential_meta() and (self.enabled or self.position): self.step_once()

    def _recover_startup(self) -> None:
        with self._lock:
            if not self.store.okx_credential_meta(): return
            try:
                client = self._client(); adapter = OkxExecutionAdapter(client)
                if self.position:
                    self._monitor_position(client, adapter, now_ms()); self._capture_account(client); return
                acct = self._capture_account(client)
                if acct.get("positions") or acct.get("open_orders_count"):
                    self._block("external_activity", "OKX Demo tiene posiciones u órdenes ajenas al registro local. No se abrirán entradas hasta reconciliar.")
                else: self._log("info", "okx.recovered", "Reinicio seguro: OKX Demo sin posiciones ni órdenes; estado local coherente.")
            except (OkxError, VaultError) as exc: self._block("startup_reconcile_failed", f"No se pudo reconciliar OKX Demo al iniciar: {getattr(exc, 'code', type(exc).__name__)}.")

    def _log(self, level: str, event: str, message: str, data: dict[str, Any] | None = None) -> None: self.store.add_log(level, event, message, data)

    def _keys(self) -> tuple[str, str, str]:
        creds = self.store.get_okx_credentials()
        if not creds: raise ServiceError("Primero conecta tu cuenta OKX Demo Trading.", 409, "okx_not_connected")
        try: return unprotect(creds["api_key_enc"]), unprotect(creds["api_secret_enc"]), unprotect(creds["passphrase_enc"])
        except VaultError as exc: raise OkxError(str(exc), "vault_error", 500)

    def _client(self) -> Any:
        key, secret, phrase = self._keys(); return self.client_factory(key, secret, phrase)

    @staticmethod
    def _validate(api_key: Any, api_secret: Any, passphrase: Any) -> tuple[str, str, str]:
        vals = []
        for name, value in (("API Key", api_key), ("API Secret", api_secret), ("Passphrase", passphrase)):
            if not isinstance(value, str) or not value.strip() or any(c.isspace() for c in value.strip()):
                raise OkxError(f"Revisa {name} de OKX Demo: debe estar completo y sin espacios.", "invalid_credentials_input", 422)
            vals.append(value.strip())
        if len(vals[0]) < 8 or len(vals[1]) < 8 or len(vals[2]) < 4: raise OkxError("Revisa las credenciales de OKX Demo: parecen incompletas.", "invalid_credentials_input", 422)
        return vals[0], vals[1], vals[2]

    def _block(self, reason: str, message: str, data: dict[str, Any] | None = None) -> None:
        already_blocked = self.blocked_reason == reason
        self.blocked_reason = reason; self.enabled = False; self.store.set_meta("okx_block_reason", reason); self.store.set_meta("okx_enabled", "0")
        # El monitor sigue consultando una posición bloqueada para detectar su cierre.
        # Un estado persistente se registra una sola vez; reconciliar limpia la marca y permite auditar un nuevo incidente.
        if not already_blocked: self._log("error", "okx.blocked", message, {"reason": reason, **(data or {})})

    def _capture_account(self, client: Any) -> dict[str, Any]:
        raw = client.account_snapshot(); orders = client.open_orders(); fetched = now_ms(); wallet = float(raw.get("wallet_balance") or 0); unreal = float(raw.get("unrealized_pnl") or 0)
        account = {"fetched_at": fetched, "account_type": "OKX Demo Trading · SWAP USDT lineal", "summary": {"wallet_balance": wallet, "available_balance": float(raw.get("available_balance") or 0), "unrealized_pnl": unreal, "margin_balance": wallet + unreal}, "positions": raw.get("positions") or [], "open_orders_count": len(orders), "open_orders": orders[:10]}
        account["position_mode"] = client.position_mode(); self.store.update_okx_account(fetched, account); self._remember_daily_capital(wallet, fetched); return account

    def connect(self, api_key: Any, api_secret: Any, passphrase: Any) -> dict[str, Any]:
        with self._lock:
            if self.enabled or self.position: raise ServiceError("Detén OKX Demo y cierra su posición antes de cambiar credenciales.", 409, "okx_in_use")
            key, secret, phrase = self._validate(api_key, api_secret, passphrase); client = self.client_factory(key, secret, phrase)
            snapshot = client.account_snapshot(); mode = client.position_mode(); orders = client.open_orders(); cfg = self.store.latest_config_info()["config"]
            client.instrument_rules(okx_inst_id(cfg["symbol"])); wallet = float(snapshot.get("wallet_balance") or 0); unreal = float(snapshot.get("unrealized_pnl") or 0)
            account = {"fetched_at": now_ms(), "account_type": "OKX Demo Trading · SWAP USDT lineal", "summary": {"wallet_balance": wallet, "available_balance": float(snapshot.get("available_balance") or 0), "unrealized_pnl": unreal, "margin_balance": wallet + unreal}, "positions": snapshot.get("positions") or [], "open_orders_count": len(orders), "open_orders": orders[:10], "position_mode": mode}
            hint = "••••" + key[-4:]; fp = hashlib.sha256(key.encode()).hexdigest()[:16]
            self.store.save_okx_credentials(api_key_enc=protect(key), api_secret_enc=protect(secret), passphrase_enc=protect(phrase), api_key_hint=hint, fingerprint=fp, verified_at=now_ms(), account=account)
            self._remember_daily_capital(wallet, now_ms(), reset=True)
            self.blocked_reason = ""; self.store.set_meta("okx_block_reason", "")
            self._log("info", "okx.connected", f"OKX Demo Trading conectado ({hint}). API Key, Secret y Passphrase cifradas DPAPI.")
            if mode != "NET": self._log("warning", "okx.position_mode", "OKX Demo está en modo largo/corto. El bot no abrirá órdenes hasta configurarlo en modo neto.")
            if snapshot.get("positions") or orders: self._log("warning", "okx.not_clean", "OKX Demo ya tiene posiciones u órdenes. No se tocarán; no se armará hasta estar limpia.")
            return self.status()

    def refresh_account(self) -> dict[str, Any]:
        with self._lock:
            self._capture_account(self._client()); self._log("info", "okx.account_refreshed", "Saldo y posiciones de OKX Demo actualizados. No se enviaron órdenes."); return self.status()

    def disconnect(self) -> dict[str, Any]:
        with self._lock:
            if self.enabled or self.position: raise ServiceError("Detén las entradas y cierra la posición OKX Demo antes de desconectar.", 409, "okx_in_use")
            removed = self.store.delete_okx_credentials(); self.enabled = False; self.blocked_reason = ""; self.store.set_meta("okx_enabled", "0"); self.store.set_meta("okx_block_reason", ""); self.store.set_meta("okx_risk_anchor_day", ""); self.store.set_meta("okx_risk_anchor_capital", "0"); self.store.clear_okx_journal()
            self.history = []; self.history_inst = None; self.history_tf = None
            for row in self.store.conn.execute("SELECT key FROM meta WHERE key LIKE 'okx_last_bar:%'").fetchall(): self.store.conn.execute("DELETE FROM meta WHERE key=?", (row["key"],))
            self.store.conn.commit()
            if removed: self._log("warning", "okx.disconnected", "Credenciales OKX Demo e historial local eliminados. La cuenta real y Binance no fueron tocadas.")
            return self.status()

    def _limits(self) -> dict[str, Any]:
        def f(k, d): return float(self.store.get_meta(k) or d)
        return {"daily_loss_limit_pct": f("okx_daily_loss_limit_pct", 5.0), "max_losing_trades_per_day": int(f("okx_max_losing_trades_per_day", 5))}

    def update_settings(self, *, daily_loss_limit_pct: float, max_losing_trades_per_day: int) -> dict[str, Any]:
        if isinstance(daily_loss_limit_pct, bool) or not isinstance(daily_loss_limit_pct, (int, float)) or not (0 < daily_loss_limit_pct <= 5): raise ServiceError("El límite de pérdida diaria debe ser mayor que 0 % y no superar el 5 % del capital de referencia.", 422, "invalid_okx_limit")
        if isinstance(max_losing_trades_per_day, bool) or not isinstance(max_losing_trades_per_day, int) or not (1 <= max_losing_trades_per_day <= 5): raise ServiceError("El máximo de operaciones perdedoras diarias debe ser un entero entre 1 y 5.", 422, "invalid_okx_limit")
        self.store.set_meta("okx_daily_loss_limit_pct", str(float(daily_loss_limit_pct))); self.store.set_meta("okx_max_losing_trades_per_day", str(int(max_losing_trades_per_day))); self._log("info", "okx.settings", f"Riesgo diario OKX guardado: pérdida máxima {float(daily_loss_limit_pct):.2f} % del capital de referencia y hasta {max_losing_trades_per_day} operaciones perdedoras/día Caracas (GMT-4)."); return self.status()

    def _remember_daily_capital(self, wallet: float, when_ms: int | None = None, *, reset: bool = False) -> None:
        """Ancla el capital de referencia al inicio del día de Caracas (04:00 UTC); nunca se mueve con cada pérdida."""
        wallet = float(wallet or 0)
        if wallet <= 0: return
        day = caracas_day_start_ms(int(when_ms or now_ms()))
        if not reset and self.store.get_meta("okx_risk_anchor_day") == str(day):
            try:
                if float(self.store.get_meta("okx_risk_anchor_capital") or 0) > 0: return
            except (TypeError, ValueError): pass
        today = [t for t in self.store.okx_trades(200) if int(t["exit_ts"]) >= day]
        local = sum(float(t["pnl"]) for t in today)
        baseline = wallet - local
        if baseline <= 0: baseline = wallet
        self.store.set_meta("okx_risk_anchor_day", str(day)); self.store.set_meta("okx_risk_anchor_capital", f"{baseline:.8f}")

    def _risk(self) -> dict[str, Any]:
        lim = self._limits(); now = now_ms(); day = caracas_day_start_ms(now); today = [t for t in self.store.okx_trades(200) if int(t["exit_ts"]) >= day]
        local_realized = sum(float(t["pnl"]) for t in today); losing_today = sum(1 for t in today if float(t["pnl"]) < 0)
        meta = self.store.okx_credential_meta(); account = (meta or {}).get("account") or {}; wallet = float((account.get("summary") or {}).get("wallet_balance") or 0)
        anchor_day = str(self.store.get_meta("okx_risk_anchor_day") or ""); anchor = float(self.store.get_meta("okx_risk_anchor_capital") or 0)
        if anchor_day != str(day) or anchor <= 0:
            # Lectura sin red tras cambiar el día de Caracas: el último saldo conocido es la referencia hasta el próximo sondeo.
            anchor = max(0.0, wallet - local_realized) if wallet > 0 else 0.0
        account_delta = wallet - anchor if wallet > 0 and anchor > 0 else local_realized
        # Para pérdidas se toma el peor entre el registro local y la caída real del saldo de la cuenta.
        daily_pnl = min(local_realized, account_delta)
        loss_used = max(0.0, -daily_pnl); cap = anchor * lim["daily_loss_limit_pct"] / 100.0 if anchor > 0 else 0.0
        remaining = max(0.0, cap - loss_used); loss_reached = cap > 0 and loss_used >= cap - 1e-9
        losing_count_reached = losing_today >= lim["max_losing_trades_per_day"]
        return {**lim, "capital_reference": anchor, "capital_reference_day": anchor_day if anchor_day == str(day) else str(day), "risk_timezone": APP_TIMEZONE, "risk_utc_offset": APP_UTC_OFFSET, "wallet_balance": wallet,
                "daily_loss_limit_usdt": cap, "loss_used": loss_used, "remaining_loss_budget": remaining, "loss_pct_used": loss_used / anchor * 100.0 if anchor > 0 else 0.0,
                "realized_pnl_today": daily_pnl, "local_realized_pnl_today": local_realized, "trades_today": len(today), "losing_trades_today": losing_today,
                "remaining_losing_trades": max(0, lim["max_losing_trades_per_day"] - losing_today), "loss_limit_reached": loss_reached, "losing_trades_limit_reached": losing_count_reached}

    def _risk_allows(self) -> tuple[bool, str]:
        r = self._risk()
        if r["loss_limit_reached"]: return False, f"límite de pérdida diaria alcanzado ({r['loss_pct_used']:.2f} % del capital; {r['loss_used']:.2f} USDT estimados)"
        if r["losing_trades_limit_reached"]: return False, f"máximo de {r['max_losing_trades_per_day']} operaciones perdedoras diarias alcanzado"
        return True, ""

    @staticmethod
    def _entry_loss_reserve(plan: Any, cfg: dict[str, Any]) -> float:
        """Peor pérdida prevista al stop, incluidas comisiones de ida y vuelta y redondeo de contratos."""
        qty = abs(float(plan.base_qty)); ref = float(plan.entry_reference); stop = float(plan.stop_price); commission = float(cfg.get("comision", 0.05)) / 100.0
        return max(float(plan.risk_budget), float(plan.expected_loss)) + (ref + stop) * qty * commission

    def _entry_risk_allows(self, plan: Any, cfg: dict[str, Any]) -> tuple[bool, str]:
        ok, why = self._risk_allows()
        if not ok: return False, why
        risk = self._risk(); reserve = self._entry_loss_reserve(plan, cfg)
        if reserve > float(risk["remaining_loss_budget"]) + 1e-9:
            return False, f"presupuesto diario insuficiente: la pérdida máxima prevista con comisiones ({reserve:.2f} USDT) supera el margen restante ({risk['remaining_loss_budget']:.2f} USDT)"
        return True, ""

    def _assert_safe(self, adapter: OkxExecutionAdapter) -> None:
        try:
            if self.position:
                rec = adapter.recover(self.position["inst_id"])
                if rec["state"] != "OPEN_PROTECTED": raise ServiceError("La posición OKX Demo no tiene OCO confirmado. Reconciliar antes de armar.", 409, "okx_position_unprotected")
            else: adapter._assert_clean()
        except OkxError as exc: raise ServiceError(f"OKX Demo no está lista para armar: {exc.message}", 409, exc.code)

    def start_bot(self) -> dict[str, Any]:
        with self._lock:
            if self.enabled: return self.status()
            if self.store.get_meta("execution_provider") not in (None, "", "okx"): raise ServiceError("OKX Demo está pausado porque Binance es el proveedor activo. Cambia el proveedor antes de armar.", 409, "provider_paused")
            cfg = self.store.latest_config_info()["config"]
            if cfg.get("usarBE"): raise ServiceError("El break-even automático todavía no está habilitado para OKX Demo. Desactiva «Usar break-even» en Parámetros.", 409, "okx_be_unsupported")
            client = self._client(); adapter = OkxExecutionAdapter(client); self._assert_safe(adapter); acct = self._capture_account(client)
            if float(acct["summary"]["wallet_balance"]) <= 0: raise ServiceError("La cuenta OKX Demo no tiene saldo ficticio. Obtén fondos Demo antes de armarla.", 409, "okx_no_funds")
            self.enabled = True; self.blocked_reason = ""; self.store.set_meta("okx_enabled", "1"); self.store.set_meta("okx_block_reason", ""); self._log("info", "okx.start", "Bot OKX DEMO armado: evaluará velas cerradas y podrá enviar órdenes con dinero ficticio."); return self.status()

    def stop_bot(self) -> dict[str, Any]:
        with self._lock:
            if self.enabled:
                self.enabled = False; self.store.set_meta("okx_enabled", "0"); self._log("info", "okx.stop", "Entradas OKX DEMO detenidas." + (" La posición abierta sigue gestionándose con su OCO." if self.position else ""))
            return self.status()

    def close_all(self, *, confirmed: bool = False) -> dict[str, Any]:
        if not confirmed: raise ServiceError("El cierre total OKX Demo requiere confirmación explícita.", 409, "confirmation_required")
        with self._lock:
            if not self.position: return self.status()
            client = self._client(); adapter = OkxExecutionAdapter(client); pos = self.position
            try: result = adapter.close_position(pos["inst_id"], client_base=pos["base"] + "man")
            except OkxError as exc:
                if exc.uncertain: self._block("close_uncertain", "No se confirmó el cierre manual OKX Demo. Reconciliar antes de reintentar.")
                raise
            self._record_close(pos, float(result["exit_price"] or 0), "Manual"); self._log("info", "okx.close_all", "Cierre total OKX Demo ejecutado con reduceOnly y confirmado por el exchange.")
            with suppress(Exception): self._capture_account(client)
            return self.status()

    def reconcile(self) -> dict[str, Any]:
        with self._lock:
            client = self._client(); adapter = OkxExecutionAdapter(client)
            if self.position: self._monitor_position(client, adapter, now_ms())
            inst = okx_inst_id(self.store.latest_config_info()["config"]["symbol"]); rec = adapter.recover(inst)
            if rec["state"] == "FLAT" and not self.position and not rec.get("open_orders"):
                self.blocked_reason = ""; self.store.set_meta("okx_block_reason", "")
                self._log("info", "okx.reconciled", "Reconciliación OKX Demo correcta: sin posiciones ni órdenes.")
            elif self.position and rec["state"] == "OPEN_PROTECTED":
                self.blocked_reason = ""; self.store.set_meta("okx_block_reason", "")
                self._log("info", "okx.reconciled", "Posición OKX Demo confirmada con OCO de TP/SL protector.")
            else: raise ServiceError("OKX Demo todavía tiene posiciones u órdenes que requieren revisión manual. No se desbloqueó.", 409, "okx_not_clean")
            with suppress(Exception): self._capture_account(client)
            return self.status()

    def _ensure_history(self, inst: str, tf: str) -> None:
        if self.history_inst == inst and self.history_tf == tf and self.history: return
        history_limit = 5000 if tf == "1m" else 1000; bars = OkxReadOnlyMarket.closed_bars(inst, tf, history_limit); clean: list[Bar] = []
        for b in sorted(bars, key=lambda x: x.t):
            if not clean or b.t > clean[-1].t: clean.append(b)
        self.history = clean[-6000:]; self.history_inst, self.history_tf = inst, tf
        key = f"okx_last_bar:{inst}:{tf}"
        if self.store.get_meta(key) is None: self.store.set_meta(key, str(self.history[-1].t))
        self.market.update(connected=True, error=None, price=self.history[-1].c, last_update=now_ms())

    def _on_closed_bar(self, bar: Bar, cfg: dict[str, Any], info: dict[str, Any], client: Any, adapter: OkxExecutionAdapter) -> None:
        inst = okx_inst_id(cfg["symbol"]); self.store.set_meta(f"okx_last_bar:{inst}:{cfg['chartTf']}", str(bar.t)); self.market.update(last_closed_bar=bar.t)
        if self.position or not self.enabled or self.blocked_reason: return
        ok, why = self._risk_allows()
        if not ok:
            now = time.time()
            if now - self._last_risk_log > 30: self._log("warning", "okx.risk_block", "Señal OKX omitida: " + why + "."); self._last_risk_log = now
            return
        signals = scan_signals(self.history, cfg); sig = next((s for s in signals if int(s["bar_time"]) == bar.t), None)
        if sig is None: return
        side = int(sig["side"])
        if (cfg["dirOp"] == "Solo largos" and side < 0) or (cfg["dirOp"] == "Solo cortos" and side > 0): return
        acct = self._capture_account(client); equity = float(acct["summary"]["wallet_balance"]); base = "ok" + hashlib.sha256(f"{inst}:{cfg['chartTf']}:{bar.t}:{info['version']}".encode()).hexdigest()[:16]
        try: plan = adapter.prepare_entry(symbol=cfg["symbol"], side=side, entry_ref=float(sig["entry_ref"]), stop_price=float(sig["sl"]), take_price=float(sig["tp"]), equity=equity, cfg=cfg, client_base=base, meta={"bar_time": bar.t, "config_version": info["version"], "config_hash": info["hash"]})
        except OkxError as exc: self._log("warning", "okx.signal_skipped", f"Señal OKX no ejecutada: {exc.message}", {"code": exc.code}); return
        allowed, why = self._entry_risk_allows(plan, cfg)
        if not allowed: self._log("warning", "okx.risk_block", "Señal OKX omitida: " + why + "."); return
        try: state = adapter.execute_entry(plan)
        except OkxError as exc:
            self._log("error", "okx.entry_failed", f"Entrada OKX Demo fallida: {exc.message}", {"code": exc.code, "uncertain": exc.uncertain, "details": exc.details})
            if exc.code in ("entry_uncertain", "emergency_unconfirmed", "position_mismatch", "protection_failed", "entry_price_outside_protection", "close_uncertain", "preflight_failed", "cancel_failed"): self._block(exc.code, "Ejecución OKX Demo no confirmada como protegida; entradas desarmadas hasta reconciliar.")
            with suppress(Exception): self._capture_account(client)
            return
        pos = dict(state); pos.update({"base": plan.client_base, "config_json": json.dumps(cfg, ensure_ascii=False), "config_version": int(info["version"]), "config_hash": info["hash"], "risk_budget": float(plan.risk_budget), "signal_time": bar.t})
        # Captura inmutable de la estructura justo al confirmar fill + OCO. Nunca bloquea la operación.
        try:
            from .snapshots import render_entry_snapshot
            svg = render_entry_snapshot(self.history, inst_id=inst, timeframe=str(cfg["chartTf"]), side=side, entry=float(pos["entry_price"]), stop=float(pos["stop_price"]), take=float(pos["take_price"]), signal_time=int(bar.t), opened_at=int(pos.get("opened_at") or 0), config_version=int(info["version"]))
            snapshot_id = str(pos.get("base") or pos.get("entry_order_id") or bar.t)
            self.store.save_okx_entry_snapshot(snapshot_id=snapshot_id, entry_order_id=str(pos.get("entry_order_id") or ""), symbol=inst, side=side, signal_ts=int(bar.t), opened_at=int(pos.get("opened_at") or 0), timeframe=str(cfg["chartTf"]), image_svg=svg)
            pos["snapshot_id"] = snapshot_id
        except Exception as exc:
            self._log("warning", "okx.snapshot_failed", f"Entrada OKX ejecutada, pero no se pudo generar la captura: {type(exc).__name__}: {exc}"[:300])
        self.store.save_okx_position(pos); self.position = pos
        self._log("success", "okx.trade_open", f"OKX DEMO {'LARGO' if side == 1 else 'CORTO'} {pos['inst_id']} entrada {pos['entry_price']:.2f} · contratos {pos['contracts']} · cantidad equivalente {pos['quantity']} · SL {pos['stop_price']:.2f} · TP {pos['take_price']:.2f}. OCO confirmado en exchange.", {"side": side, "contracts": pos["contracts"], "qty": pos["quantity"], "entry": pos["entry_price"], "stop": pos["stop_price"], "take": pos["take_price"], "config_version": info["version"], "entry_order_id": pos.get("entry_order_id")})
        with suppress(Exception): self._capture_account(client)

    def _record_close(self, pos: dict[str, Any], exit_price: float, reason: str, exit_order_id: str | None = None, exit_ts: int | None = None, *, trigger_kind: str | None = None, exit_verified: bool = True) -> dict[str, Any]:
        if exit_price <= 0: exit_price = float(pos.get("entry_price") or 0)
        qty, side, entry = float(pos["quantity"]), int(pos["side"]), float(pos["entry_price"])
        try: cfg = json.loads(pos.get("config_json") or "{}")
        except Exception: cfg = {}
        comision = float(cfg.get("comision", 0.05)); gross = (exit_price - entry) * qty * side; fees = (entry + exit_price) * qty * comision / 100.0; pnl = gross - fees; risk = abs(entry - float(pos.get("stop_price") or entry)) * qty; now = now_ms()
        trade = {"symbol": pos["inst_id"], "side": side, "qty": qty, "entry_price": entry, "exit_price": exit_price, "entry_ts": int(pos["opened_at"]), "exit_ts": int(exit_ts or 0) or now, "stop_price": float(pos["stop_price"]), "take_price": float(pos["take_price"]), "gross_pnl": gross, "fees": fees, "pnl": pnl, "r_multiple": pnl / risk if risk > 0 else 0.0, "reason": reason, "entry_order_id": str(pos.get("entry_order_id") or ""), "exit_order_id": exit_order_id, "config_version": int(pos.get("config_version") or 1)}
        trade["id"] = self.store.insert_okx_trade(trade); self.store.delete_okx_position(); self.position = None
        self._log("success" if pnl > 0 else "warning", "okx.trade_close", f"OKX DEMO cerrado por {reason}: PnL neto estimado {pnl:+.2f} USDT · R {trade['r_multiple']:+.2f}. El saldo real de OKX Demo se lee del exchange.", {"trade": {k: trade[k] for k in ("symbol", "side", "qty", "entry_price", "exit_price", "pnl", "r_multiple", "reason")}})
        # La captura de entrada es inmutable y no puede mostrar el futuro. Al registrar el
        # cierre se genera aparte una revisión con el desarrollo completo y los fills reales;
        # un fallo de datos públicos nunca revierte el cierre ya confirmado.
        try: self._save_trade_review(trade, trigger_kind=trigger_kind, exit_verified=exit_verified)
        except Exception as exc: self._log("warning", "okx.review_failed", f"Cierre registrado, pero no se pudo generar la revisión gráfica: {type(exc).__name__}: {exc}"[:300])
        return trade

    def _save_trade_review(self, trade: dict[str, Any], *, trigger_kind: str | None = None, exit_verified: bool = True) -> str:
        from .snapshots import render_trade_review, review_plan
        timeframe, start_ms, end_ms = review_plan(int(trade["entry_ts"]), int(trade["exit_ts"]))
        bars = OkxReadOnlyMarket.review_window(str(trade["symbol"]), timeframe, start_ms, end_ms)
        svg = render_trade_review(bars, inst_id=str(trade["symbol"]), timeframe=timeframe, side=int(trade["side"]), entry=float(trade["entry_price"]), stop=float(trade["stop_price"]), take=float(trade["take_price"]), exit_price=float(trade["exit_price"]), entry_ts=int(trade["entry_ts"]), exit_ts=int(trade["exit_ts"]), reason=str(trade.get("reason") or ""), trigger_kind=trigger_kind, pnl=float(trade.get("pnl")) if trade.get("pnl") is not None else None, r_multiple=float(trade.get("r_multiple")) if trade.get("r_multiple") is not None else None, config_version=int(trade.get("config_version") or 0) or None, exit_verified=exit_verified)
        # La versión lingüística/horaria forma parte de la identidad: una revisión anterior
        # (por ejemplo, rotulada UTC) se conserva inmutable y la nueva se publica con otra URL.
        identity = f"{trade.get('entry_order_id') or trade['entry_ts']}:{trade['exit_ts']}:caracas-gmt4-v1"
        review_id = "rv" + hashlib.sha256(identity.encode()).hexdigest()[:24]
        self.store.save_okx_trade_review(review_id=review_id, entry_order_id=str(trade.get("entry_order_id") or ""), symbol=str(trade["symbol"]), timeframe=timeframe, image_svg=svg)
        return review_id

    def _monitor_position(self, client: Any, adapter: OkxExecutionAdapter, now: int) -> None:
        pos = self.position
        if not pos: return
        inst = pos["inst_id"]
        try: rec = adapter.recover(inst)
        except OkxError as exc: self._block("reconcile_error", f"No se pudo reconciliar la posición OKX Demo: {exc.message}"); return
        if rec["state"] == "FLAT":
            algo = None
            try: algo = client.query_algo(inst, pos["algo_id"])
            except Exception: pass
            fallback = float(self.history[-1].c) if self.history else float(pos.get("entry_price") or 0)
            # El historial del algo no trae el precio de ejecución. La posición cerrada de OKX sí lo trae;
            # usar la última vela cerrada como salida fue la causa del PnL local erróneo del incidente 2026-12-22.
            closed = None
            try: closed = client.position_history(inst, int(pos["opened_at"]))
            except Exception: pass
            actual_exit, closed_at = False, None
            if isinstance(closed, dict):
                try:
                    observed_exit = float(closed.get("closeAvgPx") or 0)
                    if observed_exit > 0:
                        fallback = observed_exit; actual_exit = True
                        closed_at = int(closed.get("uTime") or 0) or None
                except (TypeError, ValueError): pass
            reason = "SL/TP OKX" if algo and str(algo.get("state", "")).lower() in ("effective", "filled", "partially_effective") else "Cierre externo"
            closing_order_id = str((algo or {}).get("ordId") or pos.get("algo_id") or "")
            self._record_close(pos, fallback, reason, closing_order_id, exit_ts=closed_at, trigger_kind=str((algo or {}).get("actualSide") or "").lower() or None, exit_verified=actual_exit)
            with suppress(Exception): self._capture_account(client)
            if not actual_exit:
                self._log("warning", "okx.close_price_estimated", "No se pudo leer el precio de cierre real de la posición OKX; se usó la última vela cerrada como estimación.")
            if reason == "Cierre externo": self._block("external_close_unknown", "La posición OKX Demo desapareció sin OCO efectivo identificable. Revisa el historial del exchange antes de rearmar.")
            return
        if rec["state"] == "OPEN_UNPROTECTED":
            self._log("error", "okx.protection_lost", "Posición OKX Demo sin OCO confirmado. Se intentará cierre de emergencia reduceOnly.")
            try:
                result = adapter.close_position(inst, client_base=pos["base"] + "emg"); self._record_close(pos, float(result.get("exit_price") or 0), "Protección ausente"); self._block("protection_lost", "Posición OKX Demo cerrada de emergencia por protección ausente; se requiere revisión y rearme.")
            except OkxError as exc: self._block(exc.code if exc.uncertain else "emergency_close_failed", f"No se confirmó el cierre de emergencia OKX Demo: {exc.message}")
            return
        actual = rec["position"]
        observed_contracts = float(actual["contracts"]) if actual is not None else 0.0
        registered_contracts = abs(float(pos["contracts"]))
        # En net-mode OKX firma los contratos: negativos para corto, positivos para largo.
        # El registro local guarda la magnitud y la dirección por separado en side/contracts.
        wrong_direction = actual is not None and (observed_contracts > 0) != (int(pos["side"]) > 0)
        wrong_size = actual is not None and abs(abs(observed_contracts) - registered_contracts) > 1e-9
        if actual is None or wrong_direction or wrong_size:
            self._block("position_mismatch", "La posición OKX Demo observada no coincide con la registrada. No se enviarán más órdenes hasta reconciliar.", {"observed_contracts": observed_contracts, "registered_contracts": registered_contracts, "registered_side": int(pos["side"])}); return
        try: cfg = json.loads(pos.get("config_json") or "{}"); max_hours = float(cfg.get("maxHoras", 48))
        except Exception: max_hours = 48.0
        if max_hours > 0 and now - int(pos["opened_at"]) >= max_hours * 3600 * 1000:
            try:
                result = adapter.close_position(inst, client_base=pos["base"] + "time"); self._record_close(pos, float(result.get("exit_price") or 0), "Tiempo máx."); self._log("info", "okx.time_exit", "Posición OKX Demo cerrada por tiempo máximo con reduceOnly confirmado.")
            except OkxError as exc:
                if exc.uncertain: self._block("time_close_uncertain", "No se confirmó el cierre OKX Demo por tiempo máximo. Reconciliar con el exchange.")
                else: self._log("error", "okx.time_exit_failed", f"No se pudo cerrar OKX Demo por tiempo máximo: {exc.message}")

    def step_once(self, now: int | None = None) -> None:
        with self._lock:
            if not self.store.okx_credential_meta(): return
            client = self._client(); adapter = OkxExecutionAdapter(client)
            if self.position: self._monitor_position(client, adapter, int(now or now_ms()))
            info = self.store.latest_config_info(); cfg = info["config"]; symbol = cfg["symbol"]; tf = cfg["chartTf"]; inst = okx_inst_id(symbol)
            try:
                self._ensure_history(inst, tf); recent = OkxReadOnlyMarket.recent_klines(inst, tf, 6)
                if recent: self.market.update(price=float(recent[-1]["c"]), last_update=now_ms(), connected=True, error=None)
                last = self.store.get_meta(f"okx_last_bar:{inst}:{tf}"); last_t = int(last) if last is not None else 0
                for k in recent:
                    t = int(k["t"])
                    if str(k.get("x")) not in ("True", "true", "1") or t <= last_t: continue
                    bar = Bar(t, float(k["o"]), float(k["h"]), float(k["l"]), float(k["c"]), float(k.get("v", 0)))
                    if not self.history or t > self.history[-1].t: self.history.append(bar); self.history = self.history[-6000:]
                    self.store.set_meta(f"okx_last_bar:{inst}:{tf}", str(t)); self._on_closed_bar(bar, cfg, info, client, adapter); last_t = t
                    if self.position or self.blocked_reason or not self.enabled: break
                if self.enabled or self.position:
                    with suppress(Exception): self._capture_account(client)
            except (MarketError, OkxError) as exc:
                self.market.update(connected=False, error=f"{type(exc).__name__}: {exc}"[:250]); raise

    def _public_position(self) -> dict[str, Any] | None:
        pos = self.position
        if not pos: return None
        p = {k: v for k, v in pos.items() if k not in ("config_json", "base", "entry_client_id", "algo_client_id", "meta")}
        p.update({"side_label": "LARGO" if int(pos["side"]) > 0 else "CORTO", "opened_at_iso": iso_utc(pos.get("opened_at")), "stop_price": float(pos["stop_price"]), "take_price": float(pos["take_price"]), "entry_price": float(pos["entry_price"]), "quantity": float(pos["quantity"]), "contracts": float(pos["contracts"])})
        if p.get("snapshot_id"): p["snapshot_url"] = self._snapshot_url(str(p["snapshot_id"]))
        return p

    @staticmethod
    def _snapshot_url(snapshot_id: str) -> str:
        return "/api/okx/snapshots/" + quote(str(snapshot_id), safe="")

    @staticmethod
    def _review_url(review_id: str) -> str:
        return "/api/okx/reviews/" + quote(str(review_id), safe="")

    def review(self, review_id: str) -> dict[str, Any] | None:
        return self.store.okx_trade_review(review_id)

    def status(self) -> dict[str, Any]:
        with self._lock:
            meta = self.store.okx_credential_meta(); connected = meta is not None; risk = self._risk(); cfg = self.store.latest_config_info()["config"]
            if not connected: phase, label = "not_connected", "Sin conectar"
            elif self.blocked_reason: phase, label = "blocked", "OKX - Demo bloqueado · revisar"
            elif self.position and self.enabled: phase, label = "running_in_position", "OKX - Demo · posición abierta"
            elif self.position: phase, label = "stopped_in_position", "OKX - Demo · gestionando posición"
            elif self.enabled: phase, label = "armed_flat", "OKX - Demo · armado"
            else: phase, label = "idle", "OKX - Demo conectado · detenido"
            trades = []
            for row in self.store.okx_trades(30):
                t = dict(row); t["side_label"] = "LARGO" if int(t["side"]) > 0 else "CORTO"; t["entry_time"] = iso_utc(t["entry_ts"]); t["exit_time"] = iso_utc(t["exit_ts"]); sid = self.store.okx_snapshot_id_for_order(t.get("entry_order_id")); t["snapshot_url"] = self._snapshot_url(sid) if sid else None; rid = self.store.okx_review_id_for_order(t.get("entry_order_id")); t["review_url"] = self._review_url(rid) if rid else None; trades.append(t)
            logs = [x for x in self.store.logs(120) if str(x.get("event", "")).startswith("okx.")][:12]
            inst = okx_inst_id(cfg["symbol"])
            return {"provider": "okx", "provider_label": "OKX - Demo", "connected": connected, "api_key_hint": meta.get("api_key_hint") if meta else None, "fingerprint": meta.get("fingerprint") if meta else None, "verified_at": meta.get("verified_at") if meta else None, "updated_at": meta.get("updated_at") if meta else None, "enabled": self.enabled, "blocked_reason": self.blocked_reason or None, "phase": phase, "phase_label": label, "account": meta.get("account") if meta else None, "position": self._public_position(), "trades": trades, "risk": risk, "logs": logs, "market": {"connected": self.market.get("connected"), "symbol": inst, "chart_tf": cfg["chartTf"], "price": self.market.get("price"), "last_update": iso_utc(self.market.get("last_update")), "error": self.market.get("error")}, "execution": {"venue": "OKX Demo Trading", "money": "ficticio", "max_positions": 1, "break_even_supported": False, "uses_okx_swaps": True}, "notice": "Solo OKX Demo Trading con dinero ficticio. El símbolo de exchange es BTC-USDT-SWAP/ETH-USDT-SWAP; una orden se expresa en contratos. PnL local estimado sin funding; saldo/posiciones de OKX son autoritativos."}
