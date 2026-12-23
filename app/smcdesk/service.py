"""Servicio de trading paper: estado, controles, replay y persistencia."""
from __future__ import annotations

import asyncio
from contextlib import suppress
import copy
from datetime import datetime, timezone
import json
import math
import os
import time
from typing import Any, Callable

from . import APP_NAME, __version__
from .config import ConfigError, config_hash, merge_config, validate_config
from .market import MarketError, fetch_klines, fetch_recent, paper_feed_label
from .storage import Storage, now_ms
from .strategy import Bar, scan_signals


def iso_utc(ms: int | float | None) -> str | None:
    if ms is None:
        return None
    return datetime.fromtimestamp(float(ms) / 1000, timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


class ServiceError(RuntimeError):
    """Error de dominio con código HTTP sugerido."""

    def __init__(self, message: str, status_code: int = 409, code: str = "conflict"):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code


class EventHub:
    def __init__(self) -> None:
        self.queues: set[asyncio.Queue[dict[str, Any]]] = set()

    def subscribe(self) -> asyncio.Queue[dict[str, Any]]:
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=2)
        self.queues.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue[dict[str, Any]]) -> None:
        self.queues.discard(q)

    def publish(self, snapshot: dict[str, Any]) -> None:
        for q in list(self.queues):
            if q.full():
                with suppress(asyncio.QueueEmpty):
                    q.get_nowait()
            with suppress(asyncio.QueueFull):
                q.put_nowait(snapshot)


class TradingService:
    REAL_BLOCKERS = [
        {"key": "adapter", "label": "Adaptador de órdenes para Binance USDⓈ-M", "ready": False, "detail": "Todavía no existe un ejecutor live ni conciliación de órdenes/posiciones."},
        {"key": "credentials", "label": "Credenciales de trading verificadas", "ready": False, "detail": "No hay claves API configuradas ni almacén seguro de credenciales."},
        {"key": "risk_model", "label": "Modelo de futuros y margen cruzado", "ready": False, "detail": "Faltan funding, margen de mantenimiento, liquidación real y protección de órdenes en exchange."},
        {"key": "validation", "label": "Validación y autorización explícitas", "ready": False, "detail": "Antes de usar dinero real debe validarse el motor y autorizarse expresamente el modo live."},
    ]

    def __init__(
        self,
        store: Storage,
        *,
        auto_market: bool = False,
        fetch: Callable[..., list[Bar]] = fetch_klines,
        fetch_recent: Callable[..., list[dict[str, Any]]] = fetch_recent,
        ws_connect: Callable[..., Any] | None = None,
    ) -> None:
        self.store = store
        self.auto_market = auto_market
        self._fetch = fetch
        self._fetch_recent = fetch_recent
        self._ws_connect = ws_connect
        self.hub = EventHub()
        self.config_info = store.latest_config_info()
        self.enabled = store.get_meta("bot_enabled") == "1"
        self.position = store.load_position()
        self.history: list[Bar] = []
        self.history_symbol: str | None = None
        self.history_tf: str | None = None
        self.last_closed_ts = 0
        self.last_signal: dict[str, Any] | None = None
        self._feed_task: asyncio.Task[Any] | None = None
        self._closing = False
        self._last_market_error = ""
        self._last_market_error_log = 0.0
        cfg = self.config_info["config"]
        self.market: dict[str, Any] = {
            "symbol": cfg["symbol"],
            "chart_tf": cfg["chartTf"],
            "htf_tf": cfg["htfTf"],
            "price": None,
            "last_update": None,
            "connected": False,
            "connecting": False,
            "error": None,
            "last_closed_bar": None,
            "history_bars": 0,
            "source": "Binance USDⓈ-M · futuros perpetuos",
            "feed": "Sin conexión",
        }

    # --------------------------------------------------------------- lifecycle
    async def start(self) -> None:
        self.store.add_log("info", "app.started", "Backend local iniciado en modo PAPER.")
        if self.auto_market:
            self._start_feed_task()
            await asyncio.sleep(0)
        self.publish()

    def _start_feed_task(self) -> None:
        self._feed_task = asyncio.create_task(self._market_loop(), name="smc-market-feed")

    async def _cancel_feed_task(self) -> None:
        if self._feed_task is not None:
            self._feed_task.cancel()
            with suppress(asyncio.CancelledError):
                await self._feed_task
            self._feed_task = None

    async def shutdown(self) -> None:
        self._closing = True
        await self._cancel_feed_task()

    async def restart_feed(self) -> None:
        if not self.auto_market:
            return
        await self._cancel_feed_task()
        self.market.update(connected=False, connecting=True, error=None, feed="Reconectando…")
        self._start_feed_task()
        await asyncio.sleep(0)
        self.publish()

    # ------------------------------------------------------------------ logging
    def _log(self, level: str, event: str, message: str, data: dict[str, Any] | None = None) -> None:
        self.store.add_log(level, event, message, data)

    # ---------------------------------------------------------------- market I/O
    async def _market_loop(self) -> None:
        backoff = 1.0
        poll_seconds = max(1.0, float(os.environ.get("SMC_POLL_SECONDS", "2")))
        while not self._closing:
            cfg = self.config_info["config"]
            symbol, tf = cfg["symbol"], cfg["chartTf"]
            self.market.update(symbol=symbol, chart_tf=tf, htf_tf=cfg["htfTf"], connecting=True, error=None, feed="Conectando…")
            self.publish()
            try:
                bars = await asyncio.to_thread(self._fetch, symbol, tf, 1500)
                if not bars:
                    raise MarketError("El historial inicial llegó vacío.")
                self._install_history(symbol, tf, bars)
                source = paper_feed_label()
                self.market.update(connected=True, connecting=False, error=None, feed="Datos públicos en vivo · REST cada 2 s", source=source)
                backoff = 1.0
                self._last_market_error = ""
                self._log("info", "market.connected", f"Datos públicos de {source} conectados · {symbol} · {tf}.")
                self.publish()
                while not self._closing:
                    await asyncio.sleep(poll_seconds)
                    recent = await asyncio.to_thread(self._fetch_recent, symbol, tf, 6)
                    now = now_ms()
                    for k in recent:
                        self.ingest_kline(k, now)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                msg = f"{type(exc).__name__}: {exc}"[:350]
                self.market.update(connected=False, connecting=False, error=msg, feed="Sin conexión · reintentando")
                self._note_market_error(msg)
                self.publish()
            if not self._closing:
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, 15.0)

    def _note_market_error(self, message: str) -> None:
        """Un incidente se registra una vez; los reintentos silenciosos no llenan Actividad."""
        if message == self._last_market_error:
            return
        self._last_market_error = message
        self._log("warning", "market.error", f"Sin datos en vivo: {message}. Se reintentará automáticamente y se avisará una sola vez por incidente.")

    def _install_history(self, symbol: str, tf: str, bars: list[Bar]) -> None:
        clean: list[Bar] = []
        for b in sorted(bars, key=lambda x: x.t):
            if not clean or b.t > clean[-1].t:
                clean.append(b)
        self.history = clean[-2500:]
        self.history_symbol, self.history_tf = symbol, tf
        self.last_closed_ts = self.history[-1].t
        self.store.set_meta("last_processed_bar", str(self.last_closed_ts))
        self.market.update(
            last_closed_bar=self.last_closed_ts,
            history_bars=len(self.history),
            price=self.market.get("price") or self.history[-1].c,
            last_update=now_ms(),
        )

    def ingest_kline(self, k: dict[str, Any], event_time_ms: int | None = None) -> None:
        """Procesa una actualización kline de Binance; también se usa en pruebas."""
        cfg = self.config_info["config"]
        if k.get("s") and k.get("s") != self.history_symbol:
            return
        if k.get("i") and k.get("i") != self.history_tf:
            return
        try:
            t = int(k["t"])
            o, h, l, c = float(k["o"]), float(k["h"]), float(k["l"]), float(k["c"])
            v = float(k.get("v", 0.0))
            event_time_ms = int(event_time_ms or now_ms())
        except (KeyError, ValueError, TypeError):
            return
        if t < self.last_closed_ts:
            return
        self.market.update(price=c, last_update=event_time_ms)
        self._process_tick(c, event_time_ms)
        if bool(k.get("x")) and t > self.last_closed_ts:
            bar = Bar(t, o, h, l, c, v)
            self.history.append(bar)
            self.history = self.history[-2500:]
            self.last_closed_ts = t
            self.store.set_meta("last_processed_bar", str(t))
            self.market.update(last_closed_bar=t, history_bars=len(self.history))
            self._handle_closed_bar(bar)
        self.publish()

    # ------------------------------------------------------------------ broker
    def _config_payload(self) -> dict[str, Any]:
        info = self.store.latest_config_info()
        self.config_info = info
        return info["config"]

    def _process_tick(self, price: float, ts_ms: int) -> None:
        pos = self.position
        if pos is None:
            return
        cfg = json.loads(pos["config_json"])
        side = int(pos["side"])
        stop = float(pos["stop_price"])
        take = float(pos["take_price"])
        max_hours = int(cfg["maxHoras"])
        if max_hours > 0 and ts_ms - int(pos["opened_at"]) >= max_hours * 3600000:
            self._close_position(price, "Tiempo máx.", ts_ms)
            return
        if side == 1:
            if price <= stop:
                self._close_position(price, "BE" if pos.get("be_moved") else "SL", ts_ms)
            elif price >= take:
                self._close_position(take, "TP", ts_ms)
        else:
            if price >= stop:
                self._close_position(price, "BE" if pos.get("be_moved") else "SL", ts_ms)
            elif price <= take:
                self._close_position(take, "TP", ts_ms)

    def _close_position(self, price: float, reason: str, ts_ms: int) -> None:
        pos = self.position
        if pos is None:
            return
        cfg = json.loads(pos["config_json"])
        side = int(pos["side"])
        qty = float(pos["qty"])
        entry = float(pos["entry_price"])
        slip = cfg["slipTicks"] * cfg["tick"]
        if reason in ("SL", "BE", "Tiempo máx.", "Manual", "Liquidación paper"):
            exit_price = price - slip if side == 1 else price + slip
        else:
            exit_price = price
        exit_price = max(0.00000001, float(exit_price))
        gross = (exit_price - entry) * qty * side
        exit_fee = exit_price * qty * cfg["comision"] / 100.0
        entry_fee = float(pos["entry_fee"])
        fees = entry_fee + exit_fee
        pnl = gross - fees
        account = self.store.account()
        balance = account["balance"] + gross - exit_fee
        self.store.update_account(balance=balance, fees_paid=account["fees_paid"] + exit_fee)
        trade = {
            "symbol": pos["symbol"], "side": side, "qty": qty, "entry_price": entry, "exit_price": exit_price,
            "entry_ts": int(pos["opened_at"]), "exit_ts": int(ts_ms),
            "stop_price": float(pos.get("stop_initial", pos["stop_price"])),
            "take_price": float(pos["take_price"]),
            "gross_pnl": gross, "fees": fees, "pnl": pnl,
            "r_multiple": pnl / float(pos["risk_usd"]) if float(pos["risk_usd"]) > 0 else 0.0,
            "reason": reason, "config_version": int(pos["config_version"]), "config_hash": pos["config_hash"],
            "config_json": pos["config_json"],
        }
        self.store.insert_trade(trade)
        self.store.delete_position()
        self.position = None
        self._log(
            "success" if pnl > 0 else "warning",
            "trade.close",
            f"{'Largo' if side == 1 else 'Corto'} cerrado por {reason} · PnL {pnl:+.2f} USDT ({trade['r_multiple']:+.2f}R).",
            {"trade": {k: trade[k] for k in ("symbol", "side", "qty", "entry_price", "exit_price", "pnl", "r_multiple", "reason", "config_version")}},
        )

    def _open_position(self, sig: dict[str, Any], cfg: dict[str, Any], info: dict[str, Any]) -> None:
        account = self.store.account()
        equity = account["balance"]
        side = int(sig["side"])
        ref = float(sig["entry_ref"])
        risk_unit = float(sig["risk_unit"])
        if risk_unit <= 0 or ref <= 0:
            return
        qty = min(equity * cfg["riesgoPct"] / 100.0 / risk_unit, equity * cfg["apal"] / ref)
        if cfg["enteras"]:
            qty = float(math.floor(qty))
        if qty <= 0:
            self._log("warning", "signal.skipped", "La señal se descartó porque la cantidad calculada es cero (unidades enteras o capital insuficiente).")
            return
        slip = cfg["slipTicks"] * cfg["tick"]
        fill = ref + slip * side
        entry_fee = fill * qty * cfg["comision"] / 100.0
        balance = account["balance"] - entry_fee
        self.store.update_account(balance=balance, fees_paid=account["fees_paid"] + entry_fee)
        ts = int(time.time() * 1000)
        pos = {
            "symbol": cfg["symbol"], "side": side, "qty": qty, "entry_price": fill,
            "entry_ref": ref, "stop_price": float(sig["sl"]), "stop_initial": float(sig["sl"]),
            "take_price": float(sig["tp"]), "risk_unit": risk_unit, "risk_usd": qty * risk_unit,
            "entry_fee": entry_fee, "opened_at": ts, "signal_time": int(sig["bar_time"]), "be_moved": False,
            "config_version": int(info["version"]), "config_hash": info["hash"], "config_json": json.dumps(cfg, ensure_ascii=False),
            "leverage_cap": int(cfg["apal"]), "ob_time": int(sig.get("ob_time", 0)),
        }
        self.store.save_position(pos)
        self.position = pos
        self._log(
            "success", "trade.open",
            f"{'Largo' if side == 1 else 'Corto'} paper abierto a {fill:.2f} · riesgo planificado {pos['risk_usd']:.2f} USDT · config v{info['version']}.",
            {"side": side, "entry": fill, "stop": pos["stop_price"], "take": pos["take_price"], "qty": qty, "risk_usd": pos["risk_usd"], "config_version": info["version"]},
        )

    def _handle_closed_bar(self, bar: Bar) -> None:
        pos = self.position
        if pos is not None:
            pcfg = json.loads(pos["config_json"])
            if pcfg["usarBE"] and not pos.get("be_moved"):
                side = int(pos["side"])
                entry = float(pos["entry_price"])
                threshold = entry + side * pcfg["beR"] * float(pos["risk_unit"])
                reached = bar.h >= threshold if side == 1 else bar.l <= threshold
                if reached:
                    pos["stop_price"] = entry + side * pcfg["beOff"] * float(pos["risk_unit"])
                    pos["be_moved"] = True
                    self.store.save_position(pos)
                    self._log("info", "position.breakeven", f"Stop movido a break-even en {pos['stop_price']:.2f}.")
            return
        if not self.enabled:
            return
        cfg = self._config_payload()
        try:
            signals = scan_signals(self.history, cfg)
        except Exception as exc:
            self._log("error", "engine.error", f"El motor no pudo evaluar la vela: {type(exc).__name__}: {exc}")
            return
        sig = next((s for s in signals if int(s["bar_time"]) == bar.t), None)
        if sig is None:
            return
        self.last_signal = dict(sig)
        self.last_signal.update({"time": iso_utc(sig["bar_time"]), "symbol": cfg["symbol"], "chart_tf": cfg["chartTf"]})
        direction = cfg["dirOp"]
        if direction == "Solo largos" and sig["side"] < 0 or direction == "Solo cortos" and sig["side"] > 0:
            self._log("info", "signal.skipped", "Señal detectada en dirección deshabilitada por «Dirección permitida».")
            return
        self._open_position(sig, cfg, self.config_info)

    # ------------------------------------------------------------------ controls
    def start_bot(self) -> dict[str, Any]:
        if not self.enabled:
            self.enabled = True
            self.store.set_meta("bot_enabled", "1")
            self._log("info", "control.start", "Bot habilitado: buscará entradas en las próximas velas cerradas.")
        self.publish()
        return self.snapshot()

    def stop_bot(self) -> dict[str, Any]:
        if self.enabled:
            self.enabled = False
            self.store.set_meta("bot_enabled", "0")
            suffix = " La posición abierta sigue gestionándose con su SL/TP." if self.position else ""
            self._log("info", "control.stop", "Entradas detenidas." + suffix)
        self.publish()
        return self.snapshot()

    def close_all(self, reason: str = "Manual") -> dict[str, Any]:
        if self.position is None:
            return self.snapshot()
        price = self.market.get("price")
        if price is None:
            raise ServiceError("Todavía no hay un precio de mercado para cerrar la posición paper.", 409, "no_price")
        self._close_position(float(price), reason, now_ms())
        self._log("info", "control.close_all", "Cierre total paper solicitado y ejecutado.")
        self.publish()
        return self.snapshot()

    def reset_account(self, initial_capital: float | None = None) -> dict[str, Any]:
        if self.enabled or self.position is not None:
            raise ServiceError("Detén las entradas y cierra la posición antes de reiniciar la cuenta paper.", 409, "account_in_use")
        latest = self.store.latest_config_info()
        cfg = copy.deepcopy(latest["config"])
        if initial_capital is not None:
            if type(initial_capital) is bool or not isinstance(initial_capital, (int, float)):
                raise ConfigError("El capital inicial debe ser un número.", "capital")
            cfg["capital"] = float(initial_capital)
        clean = validate_config(cfg)
        self.config_info = self.store.save_config(clean, "Reinicio de cuenta paper")
        self.store.reset_paper(float(clean["capital"]))
        self.enabled = False
        self.position = None
        self.last_signal = None
        if self.last_closed_ts:
            self.store.set_meta("last_processed_bar", str(self.last_closed_ts))
        self._log("warning", "account.reset", f"Cuenta paper reiniciada con {clean['capital']:.2f} USDT. El historial de operaciones se vació.")
        self.publish()
        return self.snapshot()

    async def update_config(self, changes: dict[str, Any], *, source: str = "panel") -> dict[str, Any]:
        if not isinstance(changes, dict):
            raise ConfigError("Los cambios deben ser un objeto de parámetros.")
        latest = self.store.latest_config_info()
        base = latest["config"]
        candidate_changes = dict(changes)
        if "capital" in candidate_changes:
            # Validar tipo aun cuando sea igual; cambiarlo exige reset.
            temp_cfg = {**base, **candidate_changes}
            validated_capital = validate_config(temp_cfg)["capital"]
            if validated_capital != float(base["capital"]):
                raise ServiceError("Para cambiar el capital inicial usa «Reiniciar cuenta paper».", 409, "reset_required")
            candidate_changes.pop("capital")
        merged = merge_config(base, candidate_changes)
        market_keys = ("symbol", "chartTf")
        market_change = any(merged[k] != base[k] for k in market_keys)
        if market_change and (self.enabled or self.position is not None):
            raise ConfigError("Para cambiar el par o la temporalidad de señal, detén el bot y cierra la posición.", "symbol", "market_locked")
        changed_keys = sorted(k for k in merged if merged[k] != base[k])
        if not changed_keys:
            return self.config_public()
        from_backtest = source == "backtest"
        info = self.store.save_config(merged, "Migración desde backtest" if from_backtest else "Cambios desde panel")
        self.config_info = info
        log_data = {"keys": changed_keys, "version": info["version"]}
        if from_backtest:
            log_data["source"] = "backtest"
            message = "Parámetros del backtest aplicados (v%d): %s." % (info["version"], ", ".join(changed_keys))
        else:
            message = "Configuración guardada (v%d): %s." % (info["version"], ", ".join(changed_keys))
        self._log("info", "config.updated", message, log_data)
        self.publish()
        if market_change and self.auto_market:
            await self.restart_feed()
        return self.config_public()

    # ------------------------------------------------------------------ views
    def mode_public(self) -> dict[str, Any]:
        current = self.store.get_meta("trading_mode") or "demo"
        blockers = copy.deepcopy(self.REAL_BLOCKERS)
        credential_meta = self.store.credential_meta()
        if credential_meta:
            for item in blockers:
                if item["key"] == "credentials":
                    item["detail"] = f"Cuenta de solo lectura conectada ({credential_meta['api_key_hint']}); no autoriza órdenes. Falta un adaptador de trading real validado."
        return {
            "current": current,
            "modes": [
                {"id": "demo", "name": "Demo · paper", "available": True, "description": "Simulación con precios públicos reales. Sin claves ni órdenes reales."},
                {"id": "real", "name": "Cuenta real", "available": False, "description": "Ejecución con dinero real en Binance USDⓈ-M. Bloqueada mientras falten los requisitos."},
            ],
            "real_blockers": blockers,
            "notice": "DesDiBot todavía no puede operar una cuenta real. El selector mantiene visible el requisito y nunca finge una conexión.",
        }

    def set_account_mode(self, mode: str) -> dict[str, Any]:
        if mode == "real":
            missing = [item["label"] for item in self.REAL_BLOCKERS if not item["ready"]]
            raise ServiceError("Modo cuenta real bloqueado. Faltan: " + "; ".join(missing) + ".", 409, "real_not_ready")
        if mode != "demo":
            raise ServiceError("Modo de cuenta desconocido.", 422, "invalid_mode")
        current = self.store.get_meta("trading_mode") or "demo"
        if current != "demo":
            raise ServiceError("No se puede volver a demo automáticamente con una posición real abierta.", 409, "mode_switch_blocked")
        self.store.set_meta("trading_mode", "demo")
        return self.snapshot()

    def config_public(self) -> dict[str, Any]:
        latest = self.store.latest_config_info()
        self.config_info = latest
        pending = False
        changed: list[str] = []
        if self.position is not None:
            pcfg = json.loads(self.position["config_json"])
            changed = sorted(k for k in latest["config"] if latest["config"][k] != pcfg[k])
            pending = bool(changed)
        return {
            "version": latest["version"], "hash": latest["hash"], "config": latest["config"],
            "updated_at": iso_utc(latest["created_at"]), "pending_for_next_trade": pending,
            "pending_changed_keys": changed, "position_config_version": int(self.position["config_version"]) if self.position else None,
            "locked_fields": (["symbol", "chartTf"] if (self.enabled or self.position is not None) else []),
        }

    def _public_position(self, account: dict[str, float], price: float | None) -> dict[str, Any] | None:
        pos = self.position
        if pos is None:
            return None
        p = {k: v for k, v in pos.items() if k not in ("config_json",)}
        p["config"] = json.loads(pos["config_json"])
        side, qty, entry = int(pos["side"]), float(pos["qty"]), float(pos["entry_price"])
        pnl = (float(price) - entry) * qty * side if price is not None else 0.0
        notional = entry * qty
        equity = float(account["balance"]) + pnl
        p.update({
            "side_label": "LARGO" if side == 1 else "CORTO",
            "unrealized_pnl": pnl,
            "unrealized_pct": ((float(price) - entry) / entry * 100.0 * side) if price is not None else 0.0,
            "notional": notional,
            "effective_leverage": (notional / equity) if equity > 0 else 0.0,
            "margin_estimate": notional / int(pos["leverage_cap"]) if int(pos["leverage_cap"]) > 0 else 0.0,
            "opened_at_iso": iso_utc(pos["opened_at"]),
        })
        return p

    def _public_trade(self, row: dict[str, Any]) -> dict[str, Any]:
        t = {k: v for k, v in row.items() if k not in ("config_json",)}
        t["side_label"] = "LARGO" if int(row["side"]) == 1 else "CORTO"
        t["entry_time"] = iso_utc(row["entry_ts"])
        t["exit_time"] = iso_utc(row["exit_ts"])
        return t

    def snapshot(self) -> dict[str, Any]:
        acct = self.store.account()
        price = self.market.get("price")
        pos = self._public_position(acct, price)
        unreal = float(pos["unrealized_pnl"]) if pos else 0.0
        equity = acct["balance"] + unreal
        initial = acct["initial_capital"]
        # Mientras hay una posición abierta, su comisión de entrada ya salió del
        # saldo pero todavía no es un resultado de una operación cerrada.
        realized = acct["balance"] - initial + (float(pos["entry_fee"]) if pos else 0.0)
        cfgpub = self.config_public()
        cfg = cfgpub["config"]
        if pos is not None:
            status, status_label = ("running_in_position", "Operando · posición abierta") if self.enabled else ("stopped_in_position", "Detenido · gestionando posición")
        else:
            status, status_label = ("running_flat", "Activo · buscando oportunidad") if self.enabled else ("stopped_flat", "Listo · bot detenido")
        trades = [self._public_trade(t) for t in self.store.trades(limit=8)]
        logs = self.store.logs(limit=10)
        spark = [b.c for b in self.history[-79:]]
        if price is not None:
            spark.append(float(price))
        market = dict(self.market)
        market.update({
            "symbol": cfg["symbol"], "chart_tf": cfg["chartTf"], "htf_tf": cfg["htfTf"],
            "last_update_iso": iso_utc(market.get("last_update")), "last_closed_bar_iso": iso_utc(market.get("last_closed_bar")),
            "sparkline": spark[-80:],
        })
        return {
            "app": {"name": f"{APP_NAME}", "version": __version__, "mode": "PAPER", "account_mode": self.store.get_meta("trading_mode") or "demo", "server_time": now_ms(), "server_time_iso": iso_utc(now_ms())},
            "bot": {"enabled": self.enabled, "status": status, "status_label": status_label},
            "market": market,
            "account": {
                "initial_capital": initial, "balance": acct["balance"], "equity": equity, "unrealized_pnl": unreal,
                "realized_pnl": realized, "return_pct": ((equity - initial) / initial * 100.0) if initial else 0.0,
                "fees_paid": acct["fees_paid"], "planned_risk_usdt": equity * cfg["riesgoPct"] / 100.0,
            },
            "position": pos,
            "config": cfgpub,
            "stats": self.store.all_trade_stats(),
            "recent_trades": trades,
            "logs": logs,
            "last_signal": self.last_signal,
        }

    def publish(self) -> None:
        self.hub.publish(self.snapshot())
