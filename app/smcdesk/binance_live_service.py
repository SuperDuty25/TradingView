"""Ejecución Binance USDⓈ-M con DINERO REAL, aislada de Testnet y de OKX.

Usa el mismo motor de ejecución protegida de Binance (entrada MARKET y dos
órdenes closePosition STOP_MARKET/TAKE_PROFIT_MARKET) con host real, tablas
propias ``binance_live_*`` y confirmación explícita. Las entradas nuevas se
desarman siempre al reiniciar el proceso.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import sqlite3
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable

from .market import fetch_klines, fetch_recent
from .service import ServiceError, iso_utc
from .storage import Storage, now_ms
from .strategy import Bar
from .testnet import (
    BinanceTestnetClient, TestnetError, TestnetExecutionAdapter,
)
from .testnet_service import TestnetTradingService
from .vault import protect

BINANCE_LIVE_BASE = "https://fapi.binance.com"
BINANCE_LIVE_HOST = "fapi.binance.com"
BINANCE_SAPI_BASE = "https://api.binance.com"

_LIVE_TABLES = """
CREATE TABLE IF NOT EXISTS binance_live_credentials (
    id INTEGER PRIMARY KEY CHECK (id = 1), api_key_enc BLOB NOT NULL, api_secret_enc BLOB NOT NULL,
    api_key_hint TEXT NOT NULL, fingerprint TEXT NOT NULL, created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL, verified_at INTEGER, account_json TEXT
);
CREATE TABLE IF NOT EXISTS binance_live_position (id INTEGER PRIMARY KEY CHECK (id = 1), data_json TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS binance_live_trades (
    id INTEGER PRIMARY KEY AUTOINCREMENT, symbol TEXT NOT NULL, side INTEGER NOT NULL, qty REAL NOT NULL,
    entry_price REAL NOT NULL, exit_price REAL NOT NULL, entry_ts INTEGER NOT NULL, exit_ts INTEGER NOT NULL,
    stop_price REAL NOT NULL, take_price REAL NOT NULL, gross_pnl REAL NOT NULL, fees REAL NOT NULL, pnl REAL NOT NULL,
    r_multiple REAL NOT NULL, reason TEXT NOT NULL, entry_order_id TEXT, exit_order_id TEXT, config_version INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_binance_live_trades_exit ON binance_live_trades(exit_ts DESC);
"""


def _live_message(message: str) -> str:
    for source, target in (
        ("Binance Futures Testnet", "Binance - Cuenta Real"),
        ("Binance Testnet", "Binance - Cuenta Real"),
        ("Testnet", "Binance - Cuenta Real"),
        ("TESTNET", "BINANCE - CUENTA REAL"),
        ("testnet", "binance real"),
    ):
        message = message.replace(source, target)
    return message


class BinanceLiveClient(BinanceTestnetClient):
    """Cliente HMAC de Binance USDⓈ-M real; nunca apunta al host Testnet."""

    __test__ = False

    def __init__(self, api_key: str, api_secret: str, *, timeout: int = 15, base_url: str | None = None):
        base = (base_url or os.environ.get("SMC_BINANCE_LIVE_REST", BINANCE_LIVE_BASE)).rstrip("/")
        parsed = urllib.parse.urlparse(base)
        if parsed.scheme != "https" or parsed.hostname != BINANCE_LIVE_HOST:
            raise TestnetError("El cliente real solo acepta el host oficial fapi.binance.com.", "invalid_live_host", 500)
        self.api_key, self.api_secret, self.base_url, self.timeout = api_key, api_secret, base, timeout
        self.user_agent = "DesDiBot-binance-live/1.0"
        self._time_offset: int | None = None
        self._exchange_info: dict[str, Any] | None = None
        self.venue_label = "Binance - Cuenta Real"

    def _raw(self, method: str, path: str, query: str = "", *, body: str | None = None, signed: bool = False, mutating: bool = False) -> Any:
        try:
            return super()._raw(method, path, query, body=body, signed=signed, mutating=mutating)
        except TestnetError as exc:
            code = str(exc.code)
            if code.startswith("testnet_"):
                code = "binance_live_" + code[len("testnet_"):]
            raise TestnetError(_live_message(exc.message), code, exc.status_code, binance_code=exc.binance_code, uncertain=exc.uncertain, details=exc.details) from None

    def api_key_permissions(self) -> dict[str, Any]:
        """GET /sapi/v1/account/apiRestrictions: consulta permisos sin crear órdenes."""
        if self._time_offset is None:
            self._sync_time()
        query = urllib.parse.urlencode({"recvWindow": 5000, "timestamp": int(time.time() * 1000) + self._time_offset})
        signature = hmac.new(self.api_secret.encode("utf-8"), query.encode("utf-8"), hashlib.sha256).hexdigest()
        base = os.environ.get("SMC_BINANCE_SAPI_REST", BINANCE_SAPI_BASE).rstrip("/")
        request = urllib.request.Request(
            base + "/sapi/v1/account/apiRestrictions?" + query + "&signature=" + signature,
            headers={"X-MBX-APIKEY": self.api_key, "User-Agent": "DesDiBot-binance-live/1.0", "Accept": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                raw = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            try:
                payload = json.loads(exc.read().decode("utf-8"))
            except Exception:
                payload = {}
            code, text = payload.get("code"), str(payload.get("msg") or "no se pudieron consultar los permisos")
            raise TestnetError(f"Binance Real rechazó la consulta de permisos ({code if code is not None else exc.code}): {text[:180]}", "binance_live_permissions_query_failed", 400, binance_code=code)
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise TestnetError(f"No se pudieron verificar permisos con Binance ({type(exc).__name__}).", "binance_live_permissions_unreachable", 502)
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise TestnetError("Binance devolvió una respuesta ilegible al consultar permisos.", "binance_live_permissions_bad_response", 502)
        return raw if isinstance(raw, dict) else {}


class BinanceLiveStoreView:
    """Redirige todo el almacenamiento del motor Testnet a tablas propias live."""

    prefix = "binance_live_"

    def __init__(self, base: Storage):
        self.base = base
        with base.lock, base.conn:
            base.conn.executescript(_LIVE_TABLES)

    @property
    def conn(self): return self.base.conn
    @property
    def lock(self): return self.base.lock
    def get_meta(self, key: str): return self.base.get_meta(self.prefix + key)
    def set_meta(self, key: str, value: str): return self.base.set_meta(self.prefix + key, value)
    def latest_config_info(self): return self.base.latest_config_info()

    def add_log(self, level: str, event: str, message: str, data: dict[str, Any] | None = None) -> None:
        ev = "binance_live." + event[len("testnet."):] if event.startswith("testnet.") else event
        self.base.add_log(level, ev, message, data)

    def logs(self, limit: int = 50) -> list[dict[str, Any]]:
        raw = [dict(r) for r in self.base.logs(min(1000, max(1, int(limit)) * 4))]
        out = []
        for row in raw:
            ev = str(row.get("event", ""))
            if ev.startswith("binance_live."):
                row["event"] = "testnet." + ev[len("binance_live."):]
                out.append(row)
            if len(out) >= int(limit):
                break
        return out

    def save_testnet_credentials(self, *, api_key_enc: bytes, api_secret_enc: bytes, api_key_hint: str, fingerprint: str, verified_at: int, account: dict[str, Any]) -> None:
        now = now_ms()
        with self.base.lock, self.base.conn:
            self.base.conn.execute("""INSERT INTO binance_live_credentials(id,api_key_enc,api_secret_enc,api_key_hint,fingerprint,created_at,updated_at,verified_at,account_json)
                VALUES(1,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET api_key_enc=excluded.api_key_enc, api_secret_enc=excluded.api_secret_enc,
                api_key_hint=excluded.api_key_hint, fingerprint=excluded.fingerprint, updated_at=excluded.updated_at, verified_at=excluded.verified_at, account_json=excluded.account_json""",
                (sqlite3.Binary(api_key_enc), sqlite3.Binary(api_secret_enc), api_key_hint, fingerprint, now, now, int(verified_at), json.dumps(account, ensure_ascii=False)))

    def testnet_credential_meta(self) -> dict[str, Any] | None:
        with self.base.lock:
            row = self.base.conn.execute("SELECT api_key_hint,fingerprint,created_at,updated_at,verified_at,account_json FROM binance_live_credentials WHERE id=1").fetchone()
            if not row:
                return None
            item = dict(row)
            item["account"] = json.loads(item.pop("account_json")) if item.get("account_json") else None
            return item

    def get_testnet_credentials(self) -> dict[str, Any] | None:
        with self.base.lock:
            row = self.base.conn.execute("SELECT api_key_enc,api_secret_enc,api_key_hint,fingerprint,verified_at,account_json FROM binance_live_credentials WHERE id=1").fetchone()
            if not row:
                return None
            item = dict(row)
            item["api_key_enc"] = bytes(item["api_key_enc"])
            item["api_secret_enc"] = bytes(item["api_secret_enc"])
            item["account"] = json.loads(item.pop("account_json")) if item.get("account_json") else None
            return item

    def update_testnet_account(self, verified_at: int, account: dict[str, Any]) -> None:
        with self.base.lock, self.base.conn:
            self.base.conn.execute("UPDATE binance_live_credentials SET verified_at=?, updated_at=?, account_json=? WHERE id=1", (int(verified_at), now_ms(), json.dumps(account, ensure_ascii=False)))

    def delete_testnet_credentials(self) -> bool:
        with self.base.lock:
            return self.base.conn.execute("DELETE FROM binance_live_credentials WHERE id=1").rowcount > 0

    def load_testnet_position(self) -> dict[str, Any] | None:
        with self.base.lock:
            row = self.base.conn.execute("SELECT data_json FROM binance_live_position WHERE id=1").fetchone()
            return json.loads(row["data_json"]) if row else None

    def save_testnet_position(self, pos: dict[str, Any]) -> None:
        with self.base.lock, self.base.conn:
            self.base.conn.execute("INSERT INTO binance_live_position(id,data_json) VALUES(1,?) ON CONFLICT(id) DO UPDATE SET data_json=excluded.data_json", (json.dumps(pos, ensure_ascii=False),))

    def delete_testnet_position(self) -> None:
        with self.base.lock, self.base.conn:
            self.base.conn.execute("DELETE FROM binance_live_position WHERE id=1")

    def insert_testnet_trade(self, trade: dict[str, Any]) -> int:
        fields = ["symbol", "side", "qty", "entry_price", "exit_price", "entry_ts", "exit_ts", "stop_price", "take_price", "gross_pnl", "fees", "pnl", "r_multiple", "reason", "entry_order_id", "exit_order_id", "config_version"]
        with self.base.lock, self.base.conn:
            cur = self.base.conn.execute(f"INSERT INTO binance_live_trades({','.join(fields)}) VALUES ({','.join('?' for _ in fields)})", tuple(trade.get(k) for k in fields))
            return int(cur.lastrowid)

    def testnet_trades(self, limit: int = 30) -> list[dict[str, Any]]:
        with self.base.lock:
            return [dict(r) for r in self.base.conn.execute("SELECT * FROM binance_live_trades ORDER BY exit_ts DESC, id DESC LIMIT ?", (int(limit),)).fetchall()]

    def clear_testnet_journal(self) -> None:
        with self.base.lock, self.base.conn:
            self.base.conn.execute("DELETE FROM binance_live_trades")


def _default_live_history(symbol: str, interval: str, limit: int = 1500) -> list[Bar]:
    return fetch_klines(symbol, interval, limit, base_url=BINANCE_LIVE_BASE)


def _default_live_recent(symbol: str, interval: str, limit: int = 6) -> list[dict[str, Any]]:
    return fetch_recent(symbol, interval, limit, base_url=BINANCE_LIVE_BASE)


class BinanceLiveTradingService(TestnetTradingService):
    """Bot Binance USDⓈ-M real. Nunca comparte estado con Testnet ni con OKX."""

    __test__ = False

    def __init__(self, store: Storage, *, auto_market: bool = False, client_factory: Callable[[str, str], Any] | None = None, fetch_history: Callable[..., list[Bar]] | None = None, fetch_recent_fn: Callable[..., list[dict[str, Any]]] | None = None, poll_seconds: float | None = None):
        self.base_store = store
        self.live_store = BinanceLiveStoreView(store)
        super().__init__(self.live_store, auto_market=auto_market, client_factory=client_factory or BinanceLiveClient, fetch_history=fetch_history or _default_live_history, fetch_recent_fn=fetch_recent_fn or _default_live_recent, poll_seconds=poll_seconds)
        # El dinero real nunca queda armado automáticamente tras un reinicio.
        if self.enabled:
            self.enabled = False
            self.store.set_meta("testnet_enabled", "0")
            self._log("warning", "testnet.live_restart_disarmed", "Reinicio del proceso: nuevas entradas con DINERO REAL desarmadas. La posición existente, si la hay, continúa gestionándose; pulsa Armar real para reanudar.")

    @staticmethod
    def _human(message: str) -> str:
        for source, target in (
            ("Binance Futures Testnet", "Binance - Cuenta Real"),
            ("Binance Testnet", "Binance - Cuenta Real"),
            ("Obtén fondos del faucet de Testnet", "Fondea tu cuenta real de Binance"),
            ("TESTNET", "BINANCE - CUENTA REAL"),
            ("Testnet", "Binance - Cuenta Real"),
            ("testnet", "binance real"),
            ("SOLO CUENTA DE PRUEBA", "CUENTA REAL"),
            ("dinero ficticio", "dinero real"),
            ("USDT ficticios", "USDT reales"),
            ("saldo ficticio", "saldo real"),
            ("DPAPI", "almacén seguro local"),
        ):
            message = message.replace(source, target)
        return message

    @staticmethod
    def _mapped_code(code: Any) -> str:
        text = str(code or "")
        if text.startswith("testnet_"):
            return "binance_live_" + text[len("testnet_"):]
        return text

    def _mapped_error(self, exc: Exception) -> Exception:
        if isinstance(exc, ServiceError):
            return ServiceError(self._human(exc.message), exc.status_code, self._mapped_code(exc.code))
        if isinstance(exc, TestnetError):
            return TestnetError(self._human(exc.message), self._mapped_code(exc.code), exc.status_code, binance_code=exc.binance_code, uncertain=exc.uncertain, details=exc.details)
        return exc

    def _call(self, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
        try:
            return fn(*args, **kwargs)
        except (ServiceError, TestnetError) as exc:
            raise self._mapped_error(exc) from exc

    def _make_adapter(self, client: Any) -> TestnetExecutionAdapter:
        return TestnetExecutionAdapter(client, venue_label="Binance Real")

    def _log(self, level: str, event: str, message: str, data: dict[str, Any] | None = None) -> None:
        self.store.add_log(level, event, self._human(message), data)

    def _capture_account(self, client: Any) -> dict[str, Any]:
        account = super()._capture_account(client)
        account["account_type"] = "Binance USDⓈ-M · Cuenta Real"
        self.store.update_testnet_account(int(account["fetched_at"]), account)
        return account

    def connect(self, api_key: Any, api_secret: Any) -> dict[str, Any]:
        try:
            key, secret = self._validate_key(api_key, api_secret)
            probe = self.client_factory(key, secret)
            permissions_fn = getattr(probe, "api_key_permissions", None)
            if callable(permissions_fn):
                permissions = permissions_fn()
                if not bool(permissions.get("enableFutures")):
                    raise TestnetError("La API real no tiene permiso de Futuros USDⓈ-M. Crea una API para esa cuenta con lectura y trading; no se guardó.", "binance_live_futures_permission_missing", 409)
                if bool(permissions.get("enableWithdrawals")):
                    raise TestnetError("La API real tiene RETIROS habilitados. Desactiva retiros, crea/edita una API dedicada sin retiros y vuelve a intentar; no se guardó.", "binance_live_withdrawals_enabled", 409)
            snapshot = probe.account_snapshot()
            if snapshot.get("can_trade") is False:
                raise TestnetError("La cuenta/API real no puede operar Futuros ahora mismo. Revisa permisos y restricciones de la cuenta; no se guardó.", "binance_live_trade_not_allowed", 409)
            super().connect(key, secret)
            meta = self.store.testnet_credential_meta()
            if meta and meta.get("account"):
                account = dict(meta["account"]); account["account_type"] = "Binance USDⓈ-M · Cuenta Real"
                self.store.update_testnet_account(now_ms(), account)
            self._log("warning", "testnet.live_connected", "CUENTA REAL BINANCE conectada para ejecución. Credenciales cifradas en almacén seguro. Cada entrada arriesga dinero real.")
            return self.status()
        except (ServiceError, TestnetError) as exc:
            raise self._mapped_error(exc) from exc

    def refresh_account(self) -> dict[str, Any]:
        return self._call(super().refresh_account)

    def update_settings(self, *, daily_loss_limit: float, max_trades_per_day: int) -> dict[str, Any]:
        return self._call(super().update_settings, daily_loss_limit=daily_loss_limit, max_trades_per_day=max_trades_per_day)

    def start_bot(self, *, confirm_real: bool = False) -> dict[str, Any]:
        if confirm_real is not True:
            raise ServiceError("Para armar el bot real debes confirmar explícitamente que operarás con DINERO REAL. No se activó.", 409, "binance_live_confirmation_required")
        result = self._call(super().start_bot)
        if result.get("enabled"):
            self._log("warning", "testnet.live_real_armed", "BOT REAL BINANCE ARMADO con confirmación explícita: evaluará velas cerradas y podrá enviar órdenes con DINERO REAL en Binance USDⓈ-M.")
        return result

    def stop_bot(self) -> dict[str, Any]:
        return self._call(super().stop_bot)

    def close_all(self, *, confirmed: bool = False) -> dict[str, Any]:
        return self._call(super().close_all, confirmed=confirmed)

    def reconcile(self) -> dict[str, Any]:
        return self._call(super().reconcile)

    def disconnect(self) -> dict[str, Any]:
        with self._lock:
            if self.enabled or self.position:
                raise ServiceError("Detén las entradas reales y cierra la posición antes de desconectar las credenciales.", 409, "binance_live_in_use")
            removed = self.store.delete_testnet_credentials()
            self.store.set_meta("testnet_enabled", "0"); self.enabled = False
            self.blocked_reason = ""; self.store.set_meta("testnet_block_reason", "")
            self.store.set_meta("testnet_initial_equity", "")
            self.store.clear_testnet_journal()
            self.history = []; self.history_symbol = None; self.history_tf = None
            for row in self.base_store.conn.execute("SELECT key FROM meta WHERE key LIKE 'binance_live_testnet_last_bar:%'").fetchall():
                self.base_store.conn.execute("DELETE FROM meta WHERE key=?", (row[0],))
            self.base_store.conn.commit()
            if removed:
                self._log("warning", "testnet.live_disconnected", "Credenciales locales de Binance Real eliminadas del almacén cifrado. No se modificó ninguna posición real ni la cuenta Testnet.")
            return self.status()

    def status(self) -> dict[str, Any]:
        data = super().status()
        data["provider"] = "binance_live"
        data["provider_label"] = "Binance - Cuenta Real · DINERO REAL"
        data["phase_label"] = str(data.get("phase_label") or "").replace("Binance - Testnet", "Binance - Cuenta Real")
        data["execution"] = {"venue": "Binance - Cuenta Real · USDⓈ-M", "money": "real", "max_positions": 1, "break_even_supported": False, "uses_testnet_market_data": False}
        data["notice"] = "CUENTA REAL BINANCE: las entradas y salidas usan DINERO REAL. Solo opera en modo de posición unilateral, margen cruzado y con SL/TP closePosition confirmados. Puedes tener pérdidas y comisiones reales. No incluye retiros."
        data["requires_manual_start"] = True
        return data
