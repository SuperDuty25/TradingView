"""Ejecución OKX con DINERO REAL, aislada por completo de OKX Demo/BT.

Tablas propias okx_live_*, credenciales propias y cliente sin x-simulated-trading.
Reutiliza la máquina de estados de entrada+OCO ya probada, añadiendo confirmación
explícita y desarme de nuevas entradas al reiniciar el proceso.
"""
from __future__ import annotations

import asyncio
from contextlib import suppress
import hashlib
import json
import sqlite3
import time
from typing import Any, Callable
from urllib.parse import quote

from .okx import OkxError, OkxLiveClient
from .okx_service import OkxTradingService
from .service import ServiceError
from .storage import Storage, now_ms
from .vault import protect

_LIVE_TABLES = """
CREATE TABLE IF NOT EXISTS okx_live_credentials (
    id INTEGER PRIMARY KEY CHECK (id = 1), api_key_enc BLOB NOT NULL, api_secret_enc BLOB NOT NULL, passphrase_enc BLOB NOT NULL,
    api_key_hint TEXT NOT NULL, fingerprint TEXT NOT NULL, created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL,
    verified_at INTEGER, account_json TEXT
);
CREATE TABLE IF NOT EXISTS okx_live_position (id INTEGER PRIMARY KEY CHECK (id = 1), data_json TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS okx_live_trades (
    id INTEGER PRIMARY KEY AUTOINCREMENT, symbol TEXT NOT NULL, side INTEGER NOT NULL, qty REAL NOT NULL,
    entry_price REAL NOT NULL, exit_price REAL NOT NULL, entry_ts INTEGER NOT NULL, exit_ts INTEGER NOT NULL,
    stop_price REAL NOT NULL, take_price REAL NOT NULL, gross_pnl REAL NOT NULL, fees REAL NOT NULL, pnl REAL NOT NULL,
    r_multiple REAL NOT NULL, reason TEXT NOT NULL, entry_order_id TEXT, exit_order_id TEXT, config_version INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_okx_live_trades_exit ON okx_live_trades(exit_ts DESC);
CREATE TABLE IF NOT EXISTS okx_live_entry_snapshots (
    snapshot_id TEXT PRIMARY KEY, entry_order_id TEXT, symbol TEXT NOT NULL, side INTEGER NOT NULL,
    signal_ts INTEGER NOT NULL, opened_at INTEGER NOT NULL, timeframe TEXT NOT NULL, created_at INTEGER NOT NULL, image_svg BLOB NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_okx_live_snapshots_order ON okx_live_entry_snapshots(entry_order_id);
CREATE TABLE IF NOT EXISTS okx_live_trade_reviews (
    review_id TEXT PRIMARY KEY,
    entry_order_id TEXT,
    symbol TEXT NOT NULL,
    timeframe TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    image_svg BLOB NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_okx_live_reviews_order ON okx_live_trade_reviews(entry_order_id);
"""


class OkxLiveStoreView:
    """Adaptador de almacenamiento que redirige todas las operaciones live a tablas propias."""
    prefix = "okx_live_"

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
        ev = "okx_live." + event[4:] if event.startswith("okx.") else event
        self.base.add_log(level, ev, message, data)

    def logs(self, limit: int = 50) -> list[dict[str, Any]]:
        raw = [dict(r) for r in self.base.logs(min(1000, max(1, int(limit)) * 4))]
        out = []
        for r in raw:
            ev = str(r.get("event", ""))
            if ev.startswith("okx_live."):
                r["event"] = "okx." + ev[len("okx_live."):]
                out.append(r)
            if len(out) >= int(limit): break
        return out

    def save_okx_credentials(self, *, api_key_enc: bytes, api_secret_enc: bytes, passphrase_enc: bytes, api_key_hint: str, fingerprint: str, verified_at: int, account: dict[str, Any]) -> None:
        now = now_ms()
        with self.base.lock, self.base.conn:
            self.base.conn.execute("""INSERT INTO okx_live_credentials(id,api_key_enc,api_secret_enc,passphrase_enc,api_key_hint,fingerprint,created_at,updated_at,verified_at,account_json)
                VALUES(1,?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET api_key_enc=excluded.api_key_enc,api_secret_enc=excluded.api_secret_enc,passphrase_enc=excluded.passphrase_enc,
                api_key_hint=excluded.api_key_hint,fingerprint=excluded.fingerprint,updated_at=excluded.updated_at,verified_at=excluded.verified_at,account_json=excluded.account_json""",
                (sqlite3.Binary(api_key_enc), sqlite3.Binary(api_secret_enc), sqlite3.Binary(passphrase_enc), api_key_hint, fingerprint, now, now, int(verified_at), json.dumps(account, ensure_ascii=False)))

    def okx_credential_meta(self) -> dict[str, Any] | None:
        with self.base.lock:
            row = self.base.conn.execute("SELECT api_key_hint,fingerprint,created_at,updated_at,verified_at,account_json FROM okx_live_credentials WHERE id=1").fetchone()
            if not row: return None
            item = dict(row); item["account"] = json.loads(item.pop("account_json")) if item.get("account_json") else None; return item

    def get_okx_credentials(self) -> dict[str, Any] | None:
        with self.base.lock:
            row = self.base.conn.execute("SELECT api_key_enc,api_secret_enc,passphrase_enc,api_key_hint,fingerprint,verified_at,account_json FROM okx_live_credentials WHERE id=1").fetchone()
            if not row: return None
            item = {k: bytes(row[k]) if k.endswith("_enc") else row[k] for k in row.keys()}
            item["account"] = json.loads(item.pop("account_json")) if item.get("account_json") else None; return item

    def update_okx_account(self, verified_at: int, account: dict[str, Any]) -> None:
        with self.base.lock, self.base.conn:
            self.base.conn.execute("UPDATE okx_live_credentials SET verified_at=?,updated_at=?,account_json=? WHERE id=1", (int(verified_at), now_ms(), json.dumps(account, ensure_ascii=False)))

    def delete_okx_credentials(self) -> bool:
        with self.base.lock, self.base.conn:
            return self.base.conn.execute("DELETE FROM okx_live_credentials WHERE id=1").rowcount > 0

    def load_okx_position(self) -> dict[str, Any] | None:
        with self.base.lock:
            row = self.base.conn.execute("SELECT data_json FROM okx_live_position WHERE id=1").fetchone(); return json.loads(row["data_json"]) if row else None

    def save_okx_position(self, pos: dict[str, Any]) -> None:
        with self.base.lock, self.base.conn:
            self.base.conn.execute("INSERT INTO okx_live_position(id,data_json) VALUES(1,?) ON CONFLICT(id) DO UPDATE SET data_json=excluded.data_json", (json.dumps(pos, ensure_ascii=False),))

    def delete_okx_position(self) -> None:
        with self.base.lock, self.base.conn:
            self.base.conn.execute("DELETE FROM okx_live_position WHERE id=1")

    def insert_okx_trade(self, trade: dict[str, Any]) -> int:
        fields = ["symbol", "side", "qty", "entry_price", "exit_price", "entry_ts", "exit_ts", "stop_price", "take_price", "gross_pnl", "fees", "pnl", "r_multiple", "reason", "entry_order_id", "exit_order_id", "config_version"]
        with self.base.lock, self.base.conn:
            cur = self.base.conn.execute(f"INSERT INTO okx_live_trades({','.join(fields)}) VALUES ({','.join('?' for _ in fields)})", tuple(trade.get(k) for k in fields)); return int(cur.lastrowid)

    def okx_trades(self, limit: int = 30) -> list[dict[str, Any]]:
        with self.base.lock:
            return [dict(r) for r in self.base.conn.execute("SELECT * FROM okx_live_trades ORDER BY exit_ts DESC,id DESC LIMIT ?", (int(limit),)).fetchall()]

    def save_okx_entry_snapshot(self, *, snapshot_id: str, entry_order_id: str | None, symbol: str, side: int, signal_ts: int, opened_at: int, timeframe: str, image_svg: bytes) -> None:
        with self.base.lock, self.base.conn:
            self.base.conn.execute("""INSERT INTO okx_live_entry_snapshots(snapshot_id,entry_order_id,symbol,side,signal_ts,opened_at,timeframe,created_at,image_svg)
                VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(snapshot_id) DO NOTHING""", (str(snapshot_id), entry_order_id, symbol, int(side), int(signal_ts), int(opened_at), timeframe, now_ms(), sqlite3.Binary(image_svg)))

    def okx_entry_snapshot(self, snapshot_id: str) -> dict[str, Any] | None:
        with self.base.lock:
            row = self.base.conn.execute("SELECT snapshot_id,entry_order_id,symbol,side,signal_ts,opened_at,timeframe,created_at,image_svg FROM okx_live_entry_snapshots WHERE snapshot_id=?", (str(snapshot_id),)).fetchone()
            return dict(row) if row else None

    def okx_snapshot_id_for_order(self, entry_order_id: str | None) -> str | None:
        if not entry_order_id: return None
        with self.base.lock:
            row = self.base.conn.execute("SELECT snapshot_id FROM okx_live_entry_snapshots WHERE entry_order_id=? ORDER BY created_at DESC LIMIT 1", (str(entry_order_id),)).fetchone()
            return str(row["snapshot_id"]) if row else None

    def save_okx_trade_review(self, *, review_id: str, entry_order_id: str | None, symbol: str, timeframe: str, image_svg: bytes) -> None:
        with self.base.lock, self.base.conn:
            self.base.conn.execute("""INSERT INTO okx_live_trade_reviews(review_id,entry_order_id,symbol,timeframe,created_at,image_svg)
                VALUES(?,?,?,?,?,?) ON CONFLICT(review_id) DO NOTHING""", (str(review_id), entry_order_id, symbol, timeframe, now_ms(), sqlite3.Binary(image_svg)))

    def okx_trade_review(self, review_id: str) -> dict[str, Any] | None:
        with self.base.lock:
            row = self.base.conn.execute("SELECT review_id,entry_order_id,symbol,timeframe,created_at,image_svg FROM okx_live_trade_reviews WHERE review_id=?", (str(review_id),)).fetchone()
            return dict(row) if row else None

    def okx_review_id_for_order(self, entry_order_id: str | None) -> str | None:
        if not entry_order_id: return None
        with self.base.lock:
            row = self.base.conn.execute("SELECT review_id FROM okx_live_trade_reviews WHERE entry_order_id=? ORDER BY created_at DESC LIMIT 1", (str(entry_order_id),)).fetchone()
            return str(row["review_id"]) if row else None

    def clear_okx_journal(self) -> None:
        with self.base.lock, self.base.conn:
            self.base.conn.execute("DELETE FROM okx_live_trades"); self.base.conn.execute("DELETE FROM okx_live_entry_snapshots"); self.base.conn.execute("DELETE FROM okx_live_trade_reviews")


class OkxLiveTradingService(OkxTradingService):
    """Bot de ejecución REAL. No debe compartirse con OkxTradingService(Demo)."""
    __test__ = False

    def __init__(self, store: Storage, *, auto_market: bool = False, client_factory: Callable[..., Any] | None = None, poll_seconds: float | None = None):
        self.base_store = store
        view = OkxLiveStoreView(store)
        super().__init__(view, auto_market=auto_market, client_factory=client_factory or OkxLiveClient, poll_seconds=poll_seconds)
        # Las entradas reales nunca quedan armadas automáticamente tras un reinicio.
        # Si había una posición real abierta, el bucle la seguirá gestionando con su OCO.
        if self.enabled:
            self.enabled = False; self.store.set_meta("okx_enabled", "0")
            self._log("warning", "okx.restart_disarmed", "Reinicio del proceso: nuevas entradas de DINERO REAL desarmadas. La posición existente, si la hay, continúa gestionándose; pulsa Armar Real para reanudar entradas nuevas.")

    @staticmethod
    def _human(message: str) -> str:
        for a, b in (("OKX Demo Trading", "OKX - Cuenta Real"), ("OKX DEMO", "OKX - CUENTA REAL"), ("OKX Demo", "OKX - Cuenta Real"), ("OKX BT", "OKX - Cuenta Real"),
                     ("dinero ficticio", "dinero real"), ("USDT ficticios", "USDT reales"), ("saldo ficticio", "saldo real"),
                     ("Obtén fondos Demo", "Fondea tu cuenta real"), ("DPAPI", "almacén seguro local")):
            message = message.replace(a, b)
        return message

    def _log(self, level: str, event: str, message: str, data: dict[str, Any] | None = None) -> None:
        self.store.add_log(level, event, self._human(message), data)

    def _capture_account(self, client: Any) -> dict[str, Any]:
        account = super()._capture_account(client)
        account["account_type"] = "OKX Cuenta Real · SWAP USDT lineal"
        self.store.update_okx_account(int(account["fetched_at"]), account)
        return account

    def connect(self, api_key: Any, api_secret: Any, passphrase: Any) -> dict[str, Any]:
        key, secret, phrase = self._validate(api_key, api_secret, passphrase)
        probe = self.client_factory(key, secret, phrase)
        cfg = probe._account_config()
        perms = str(cfg.get("perm") or "")
        if "trade" not in [x.strip() for x in perms.split(",")]:
            raise OkxError("La API Key real no tiene permiso «Hacer trading». En OKX edítala o crea otra con lectura + trading (sin retiros). No se guardó nada.", "okx_live_trade_permission_missing", 409)
        result = super().connect(key, secret, phrase)
        meta = self.store.okx_credential_meta()
        if meta and meta.get("account"):
            account = dict(meta["account"]); account["account_type"] = "OKX Cuenta Real · SWAP USDT lineal"
            self.store.update_okx_account(now_ms(), account)
        self._log("warning", "okx.live_connected", "CUENTA REAL OKX conectada para ejecución. Credenciales cifradas en almacén seguro. Cada entrada arriesga dinero real.")
        return self.status()

    def start_bot(self, *, confirm_real: bool = False) -> dict[str, Any]:
        if confirm_real is not True:
            raise ServiceError("Para armar el bot real debes confirmar explícitamente que operarás con DINERO REAL. No se activó.", 409, "real_confirmation_required")
        try:
            result = super().start_bot()
        except ServiceError as exc:
            raise ServiceError(self._human(exc.message), exc.status_code, exc.code) from exc
        except OkxError as exc:
            raise OkxError(self._human(exc.message), exc.code, exc.status_code, details=exc.details, uncertain=exc.uncertain) from exc
        if result.get("enabled"):
            self._log("warning", "okx.real_armed", "BOT REAL ARMADO con confirmación explícita: evaluará velas cerradas y podrá enviar órdenes con DINERO REAL en OKX.")
        return result

    def disconnect(self) -> dict[str, Any]:
        with self._lock:
            if self.enabled or self.position: raise ServiceError("Detén las entradas reales y cierra la posición antes de desconectar las credenciales.", 409, "okx_live_in_use")
            removed = self.store.delete_okx_credentials(); self.enabled = False; self.blocked_reason = ""
            self.store.set_meta("okx_enabled", "0"); self.store.set_meta("okx_block_reason", "")
            self.store.set_meta("okx_risk_anchor_day", ""); self.store.set_meta("okx_risk_anchor_capital", "0")
            self.history = []; self.history_inst = None; self.history_tf = None
            for row in self.base_store.conn.execute("SELECT key FROM meta WHERE key LIKE 'okx_live_okx_last_bar:%'").fetchall():
                self.base_store.conn.execute("DELETE FROM meta WHERE key=?", (row[0],))
            self.base_store.conn.commit()
            if removed: self._log("warning", "okx.live_disconnected", "Credenciales de cuenta real OKX eliminadas. No se modificó ninguna posición real.")
            return self.status()

    def status(self) -> dict[str, Any]:
        data = super().status(); data["provider"] = "okx_live"; data["provider_label"] = "OKX - Cuenta Real · DINERO REAL"
        data["phase_label"] = str(data.get("phase_label") or "").replace("OKX - Demo", "OKX - Cuenta Real")
        data["execution"] = {"venue": "OKX - Cuenta Real · DINERO REAL", "money": "real", "max_positions": 1, "break_even_supported": False, "uses_okx_swaps": True}
        data["notice"] = "CUENTA REAL OKX: las entradas y salidas usan DINERO REAL. El bot solo entra en modo neto, sin posiciones/órdenes ajenas, con OCO de protección confirmado. Puedes pérdidas y comisiones reales. No incluye retiros."
        data["requires_manual_start"] = True
        return data

    def snapshot(self, snapshot_id: str) -> dict[str, Any] | None: return self.store.okx_entry_snapshot(snapshot_id)

    @staticmethod
    def _snapshot_url(snapshot_id: str) -> str:
        return "/api/okx-live/snapshots/" + quote(str(snapshot_id), safe="")

    @staticmethod
    def _review_url(review_id: str) -> str:
        return "/api/okx-live/reviews/" + quote(str(review_id), safe="")
