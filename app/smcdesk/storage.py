"""Persistencia SQLite: configuración versionada, cuenta paper, usuarios y logs."""
from __future__ import annotations

import json
import hashlib
import math
from pathlib import Path
import sqlite3
import threading
import time
from typing import Any, Callable

from .config import DEFAULTS, config_hash, validate_config


def now_ms() -> int:
    return int(time.time() * 1000)


class Storage:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self._log_hooks: list[Callable[[dict[str, Any]], None]] = []
        self.conn = sqlite3.connect(str(self.path), check_same_thread=False, timeout=15)
        self.conn.row_factory = sqlite3.Row
        with self.lock:
            self.conn.execute("PRAGMA journal_mode=WAL")
            self.conn.execute("PRAGMA foreign_keys=ON")
            self.conn.execute("PRAGMA busy_timeout=15000")
        self._migrate()

    def close(self) -> None:
        with self.lock:
            self.conn.close()

    def _migrate(self) -> None:
        with self.lock, self.conn:
            self.conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS meta (
                    key TEXT PRIMARY KEY, value TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS config_versions (
                    version INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at INTEGER NOT NULL,
                    config_json TEXT NOT NULL,
                    config_hash TEXT NOT NULL,
                    note TEXT NOT NULL DEFAULT ''
                );
                CREATE TABLE IF NOT EXISTS paper_account (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    initial_capital REAL NOT NULL,
                    balance REAL NOT NULL,
                    fees_paid REAL NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS position (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    data_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS trades (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    symbol TEXT NOT NULL,
                    side INTEGER NOT NULL,
                    qty REAL NOT NULL,
                    entry_price REAL NOT NULL,
                    exit_price REAL NOT NULL,
                    entry_ts INTEGER NOT NULL,
                    exit_ts INTEGER NOT NULL,
                    stop_price REAL NOT NULL,
                    take_price REAL NOT NULL,
                    gross_pnl REAL NOT NULL,
                    fees REAL NOT NULL,
                    pnl REAL NOT NULL,
                    r_multiple REAL NOT NULL,
                    reason TEXT NOT NULL,
                    config_version INTEGER NOT NULL,
                    config_hash TEXT NOT NULL,
                    config_json TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_trades_exit ON trades(exit_ts DESC);
                CREATE TABLE IF NOT EXISTS logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts INTEGER NOT NULL,
                    level TEXT NOT NULL,
                    event TEXT NOT NULL,
                    message TEXT NOT NULL,
                    data_json TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_logs_ts ON logs(ts DESC);
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT NOT NULL UNIQUE,
                    password_hash TEXT NOT NULL,
                    created_at INTEGER NOT NULL,
                    role TEXT NOT NULL DEFAULT 'user',
                    is_active INTEGER NOT NULL DEFAULT 1,
                    must_change_password INTEGER NOT NULL DEFAULT 0,
                    last_login_at INTEGER
                );
                CREATE TABLE IF NOT EXISTS sessions (
                    token_hash TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    csrf_token TEXT NOT NULL,
                    created_at INTEGER NOT NULL,
                    expires_at INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS exchange_credentials (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    api_key_enc BLOB NOT NULL,
                    api_secret_enc BLOB NOT NULL,
                    api_key_hint TEXT NOT NULL,
                    fingerprint TEXT NOT NULL,
                    created_at INTEGER NOT NULL,
                    updated_at INTEGER NOT NULL,
                    verified_at INTEGER,
                    account_json TEXT
                );
                CREATE TABLE IF NOT EXISTS testnet_credentials (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    api_key_enc BLOB NOT NULL,
                    api_secret_enc BLOB NOT NULL,
                    api_key_hint TEXT NOT NULL,
                    fingerprint TEXT NOT NULL,
                    created_at INTEGER NOT NULL,
                    updated_at INTEGER NOT NULL,
                    verified_at INTEGER,
                    account_json TEXT
                );
                CREATE TABLE IF NOT EXISTS testnet_position (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    data_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS testnet_trades (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    symbol TEXT NOT NULL,
                    side INTEGER NOT NULL,
                    qty REAL NOT NULL,
                    entry_price REAL NOT NULL,
                    exit_price REAL NOT NULL,
                    entry_ts INTEGER NOT NULL,
                    exit_ts INTEGER NOT NULL,
                    stop_price REAL NOT NULL,
                    take_price REAL NOT NULL,
                    gross_pnl REAL NOT NULL,
                    fees REAL NOT NULL,
                    pnl REAL NOT NULL,
                    r_multiple REAL NOT NULL,
                    reason TEXT NOT NULL,
                    entry_order_id TEXT,
                    exit_order_id TEXT,
                    config_version INTEGER NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_testnet_trades_exit ON testnet_trades(exit_ts DESC);
                CREATE TABLE IF NOT EXISTS okx_credentials (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    api_key_enc BLOB NOT NULL,
                    api_secret_enc BLOB NOT NULL,
                    passphrase_enc BLOB NOT NULL,
                    api_key_hint TEXT NOT NULL,
                    fingerprint TEXT NOT NULL,
                    created_at INTEGER NOT NULL,
                    updated_at INTEGER NOT NULL,
                    verified_at INTEGER,
                    account_json TEXT
                );
                CREATE TABLE IF NOT EXISTS okx_position (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    data_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS okx_trades (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    symbol TEXT NOT NULL,
                    side INTEGER NOT NULL,
                    qty REAL NOT NULL,
                    entry_price REAL NOT NULL,
                    exit_price REAL NOT NULL,
                    entry_ts INTEGER NOT NULL,
                    exit_ts INTEGER NOT NULL,
                    stop_price REAL NOT NULL,
                    take_price REAL NOT NULL,
                    gross_pnl REAL NOT NULL,
                    fees REAL NOT NULL,
                    pnl REAL NOT NULL,
                    r_multiple REAL NOT NULL,
                    reason TEXT NOT NULL,
                    entry_order_id TEXT,
                    exit_order_id TEXT,
                    config_version INTEGER NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_okx_trades_exit ON okx_trades(exit_ts DESC);
                CREATE TABLE IF NOT EXISTS okx_trade_corrections (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    trade_id INTEGER NOT NULL,
                    corrected_at INTEGER NOT NULL,
                    source TEXT NOT NULL,
                    note TEXT NOT NULL,
                    before_json TEXT NOT NULL,
                    after_json TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_okx_corrections_trade ON okx_trade_corrections(trade_id);
                CREATE TABLE IF NOT EXISTS okx_entry_snapshots (
                    snapshot_id TEXT PRIMARY KEY,
                    entry_order_id TEXT,
                    symbol TEXT NOT NULL,
                    side INTEGER NOT NULL,
                    signal_ts INTEGER NOT NULL,
                    opened_at INTEGER NOT NULL,
                    timeframe TEXT NOT NULL,
                    created_at INTEGER NOT NULL,
                    image_svg BLOB NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_okx_snapshots_order ON okx_entry_snapshots(entry_order_id);
                CREATE TABLE IF NOT EXISTS okx_trade_reviews (
                    review_id TEXT PRIMARY KEY,
                    entry_order_id TEXT,
                    symbol TEXT NOT NULL,
                    timeframe TEXT NOT NULL,
                    created_at INTEGER NOT NULL,
                    image_svg BLOB NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_okx_reviews_order ON okx_trade_reviews(entry_order_id);
                CREATE TABLE IF NOT EXISTS okx_real_credentials (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    api_key_enc BLOB NOT NULL, api_secret_enc BLOB NOT NULL, passphrase_enc BLOB NOT NULL,
                    api_key_hint TEXT NOT NULL, fingerprint TEXT NOT NULL, created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL,
                    verified_at INTEGER, account_json TEXT
                );
                CREATE TABLE IF NOT EXISTS push_subscriptions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    endpoint TEXT NOT NULL UNIQUE,
                    endpoint_hash TEXT NOT NULL UNIQUE,
                    p256dh TEXT NOT NULL,
                    auth TEXT NOT NULL,
                    lang TEXT NOT NULL DEFAULT 'es',
                    user_agent TEXT NOT NULL DEFAULT '',
                    created_at INTEGER NOT NULL,
                    updated_at INTEGER NOT NULL,
                    last_success_at INTEGER,
                    last_failure_at INTEGER,
                    last_error TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_push_subscriptions_updated ON push_subscriptions(updated_at);
                """
            )
            # Migración aditiva desde el acceso de un solo usuario (v0.13.x).
            user_columns = {row["name"] for row in self.conn.execute("PRAGMA table_info(users)")}
            if "role" not in user_columns:
                self.conn.execute("ALTER TABLE users ADD COLUMN role TEXT NOT NULL DEFAULT 'user'")
            if "is_active" not in user_columns:
                self.conn.execute("ALTER TABLE users ADD COLUMN is_active INTEGER NOT NULL DEFAULT 1")
            if "must_change_password" not in user_columns:
                self.conn.execute("ALTER TABLE users ADD COLUMN must_change_password INTEGER NOT NULL DEFAULT 0")
            if "last_login_at" not in user_columns:
                self.conn.execute("ALTER TABLE users ADD COLUMN last_login_at INTEGER")
            # La base anterior solo tenía un acceso, siempre llamado admin. Se
            # conserva como administrador; no se reescribe su contraseña ni sus datos.
            if (
                self.conn.execute("SELECT COUNT(*) AS n FROM users").fetchone()["n"] > 0
                and self.conn.execute("SELECT COUNT(*) AS n FROM users WHERE role='admin'").fetchone()["n"] == 0
            ):
                self.conn.execute("UPDATE users SET role='admin' WHERE id=(SELECT MIN(id) FROM users)")
            if self.get_meta("saved_config_version") is None:
                self.conn.execute(
                    "INSERT INTO config_versions(created_at, config_json, config_hash, note) VALUES (?,?,?,?)",
                    (now_ms(), json.dumps(DEFAULTS, ensure_ascii=False), config_hash(DEFAULTS), "Baseline inicial"),
                )
                version = self.conn.execute("SELECT last_insert_rowid() AS id").fetchone()["id"]
                self.conn.execute("INSERT INTO meta(key,value) VALUES('saved_config_version',?)", (str(version),))
            if self.conn.execute("SELECT COUNT(*) AS n FROM paper_account").fetchone()["n"] == 0:
                initial = float(DEFAULTS["capital"])
                self.conn.execute(
                    "INSERT INTO paper_account(id, initial_capital, balance, fees_paid) VALUES (1,?,?,0)",
                    (initial, initial),
                )
            if self.get_meta("bot_enabled") is None:
                self._set_meta("bot_enabled", "0")

    # ------------------------------------------------------------------ meta
    def get_meta(self, key: str) -> str | None:
        with self.lock:
            row = self.conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
            return row["value"] if row else None

    def _set_meta(self, key: str, value: str) -> None:
        self.conn.execute(
            "INSERT INTO meta(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value),
        )

    def set_meta(self, key: str, value: str) -> None:
        with self.lock, self.conn:
            self._set_meta(key, value)

    # --------------------------------------------------------------- config
    def _config_row(self, row: sqlite3.Row | None) -> dict[str, Any] | None:
        if row is None:
            return None
        return {
            "version": int(row["version"]),
            "created_at": int(row["created_at"]),
            "config": json.loads(row["config_json"]),
            "hash": row["config_hash"],
            "note": row["note"],
        }

    def latest_config_info(self) -> dict[str, Any]:
        with self.lock:
            version = int(self.get_meta("saved_config_version") or "1")
            row = self.conn.execute("SELECT * FROM config_versions WHERE version=?", (version,)).fetchone()
            info = self._config_row(row)
            if info is None:
                raise RuntimeError("Configuración guardada ausente")
            return info

    def config_info(self, version: int) -> dict[str, Any] | None:
        with self.lock:
            row = self.conn.execute("SELECT * FROM config_versions WHERE version=?", (version,)).fetchone()
            return self._config_row(row)

    def save_config(self, cfg: dict[str, Any], note: str = "") -> dict[str, Any]:
        clean = validate_config(cfg)
        digest = config_hash(clean)
        with self.lock, self.conn:
            latest = self.latest_config_info()
            if latest["hash"] == digest:
                return latest
            self.conn.execute(
                "INSERT INTO config_versions(created_at, config_json, config_hash, note) VALUES (?,?,?,?)",
                (now_ms(), json.dumps(clean, ensure_ascii=False), digest, note[:300]),
            )
            version = self.conn.execute("SELECT last_insert_rowid() AS id").fetchone()["id"]
            self._set_meta("saved_config_version", str(version))
            return self.latest_config_info()

    # -------------------------------------------------------------- account
    def account(self) -> dict[str, float]:
        with self.lock:
            row = self.conn.execute("SELECT * FROM paper_account WHERE id=1").fetchone()
            return {
                "initial_capital": float(row["initial_capital"]),
                "balance": float(row["balance"]),
                "fees_paid": float(row["fees_paid"]),
            }

    def update_account(self, *, balance: float, fees_paid: float) -> None:
        with self.lock, self.conn:
            self.conn.execute("UPDATE paper_account SET balance=?, fees_paid=? WHERE id=1", (float(balance), float(fees_paid)))

    # -------------------------------------------------------------- position
    def load_position(self) -> dict[str, Any] | None:
        with self.lock:
            row = self.conn.execute("SELECT data_json FROM position WHERE id=1").fetchone()
            return json.loads(row["data_json"]) if row else None

    def save_position(self, pos: dict[str, Any]) -> None:
        with self.lock, self.conn:
            self.conn.execute(
                "INSERT INTO position(id,data_json) VALUES(1,?) ON CONFLICT(id) DO UPDATE SET data_json=excluded.data_json",
                (json.dumps(pos, ensure_ascii=False),),
            )

    def delete_position(self) -> None:
        with self.lock, self.conn:
            self.conn.execute("DELETE FROM position WHERE id=1")

    # ---------------------------------------------------------------- trades
    def insert_trade(self, trade: dict[str, Any]) -> int:
        cols = [
            "symbol", "side", "qty", "entry_price", "exit_price", "entry_ts", "exit_ts", "stop_price", "take_price",
            "gross_pnl", "fees", "pnl", "r_multiple", "reason", "config_version", "config_hash", "config_json",
        ]
        with self.lock, self.conn:
            cur = self.conn.execute(
                f"INSERT INTO trades({','.join(cols)}) VALUES ({','.join('?' for _ in cols)})",
                tuple(trade[c] for c in cols),
            )
            return int(cur.lastrowid)

    def trades(self, limit: int = 50) -> list[dict[str, Any]]:
        limit = max(1, min(int(limit), 500))
        with self.lock:
            rows = self.conn.execute("SELECT * FROM trades ORDER BY exit_ts DESC, id DESC LIMIT ?", (limit,)).fetchall()
            return [dict(r) for r in rows]

    def all_trade_stats(self) -> dict[str, Any]:
        with self.lock:
            rows = self.conn.execute("SELECT pnl, r_multiple, exit_ts FROM trades").fetchall()
        pnls = [float(r["pnl"]) for r in rows]
        gains = sum(x for x in pnls if x > 0)
        losses = -sum(x for x in pnls if x < 0)
        n = len(pnls)
        start_today = now_ms() - (now_ms() % 86400000)
        return {
            "closed": n,
            "wins": sum(1 for x in pnls if x > 0),
            "win_rate": (sum(1 for x in pnls if x > 0) / n * 100.0) if n else 0.0,
            "profit_factor": (gains / losses) if losses > 0 else (None if n else 0.0),
            "avg_r": (sum(float(r["r_multiple"]) for r in rows) / n) if n else 0.0,
            "best_trade": max(pnls) if pnls else 0.0,
            "worst_trade": min(pnls) if pnls else 0.0,
            "today_pnl": sum(float(r["pnl"]) for r in rows if int(r["exit_ts"]) >= start_today),
        }

    def reset_paper(self, initial_capital: float) -> None:
        with self.lock, self.conn:
            self.conn.execute("DELETE FROM trades")
            self.conn.execute("DELETE FROM position")
            self.conn.execute(
                "UPDATE paper_account SET initial_capital=?, balance=?, fees_paid=0 WHERE id=1",
                (float(initial_capital), float(initial_capital)),
            )
            self._set_meta("bot_enabled", "0")
            self._set_meta("last_processed_bar", "")

    # ------------------------------------------------------------------ logs
    def register_log_hook(self, callback: Callable[[dict[str, Any]], None]) -> None:
        """Suscriptor interno de logs (p. ej. Web Push); nunca debe romper el trading."""
        if callback not in self._log_hooks:
            self._log_hooks.append(callback)

    def add_log(self, level: str, event: str, message: str, data: dict[str, Any] | None = None) -> int:
        ts = now_ms()
        with self.lock:
            cur = self.conn.execute(
                "INSERT INTO logs(ts,level,event,message,data_json) VALUES (?,?,?,?,?)",
                (ts, level, event, message, json.dumps(data, ensure_ascii=False) if data is not None else None),
            )
            self.conn.commit()
            log_id = int(cur.lastrowid)
        record = {"id": log_id, "ts": ts, "level": level, "event": event, "message": message, "data": data}
        for callback in list(self._log_hooks):
            try:
                callback(record)
            except Exception:
                pass
        return log_id

    # ------------------------------------------------------------- web push
    def save_push_subscription(self, *, endpoint: str, p256dh: str, auth: str, lang: str = "es", user_agent: str = "") -> int:
        now = now_ms()
        digest = hashlib.sha256(endpoint.encode("utf-8")).hexdigest()
        language = "en" if str(lang).lower().startswith("en") else "es"
        with self.lock, self.conn:
            self.conn.execute(
                """INSERT INTO push_subscriptions(endpoint,endpoint_hash,p256dh,auth,lang,user_agent,created_at,updated_at)
                   VALUES (?,?,?,?,?,?,?,?)
                   ON CONFLICT(endpoint_hash) DO UPDATE SET endpoint=excluded.endpoint,p256dh=excluded.p256dh,
                     auth=excluded.auth,lang=excluded.lang,user_agent=excluded.user_agent,updated_at=excluded.updated_at,
                     last_error=NULL""",
                (endpoint, digest, p256dh, auth, language, str(user_agent or "")[:240], now, now),
            )
            row = self.conn.execute("SELECT id FROM push_subscriptions WHERE endpoint_hash=?", (digest,)).fetchone()
            subscription_id = int(row["id"])
            # Cupo por espacio de trabajo; los dispositivos más antiguos se retiran.
            extras = self.conn.execute(
                "SELECT id FROM push_subscriptions ORDER BY updated_at DESC, id DESC LIMIT -1 OFFSET ?", (12,)
            ).fetchall()
            for extra in extras:
                self.conn.execute("DELETE FROM push_subscriptions WHERE id=?", (int(extra["id"]),))
            return subscription_id

    def push_subscriptions(self) -> list[dict[str, Any]]:
        with self.lock:
            return [dict(row) for row in self.conn.execute("SELECT * FROM push_subscriptions ORDER BY updated_at DESC, id DESC")]

    def delete_push_subscription_by_id(self, subscription_id: int) -> bool:
        with self.lock, self.conn:
            return self.conn.execute("DELETE FROM push_subscriptions WHERE id=?", (int(subscription_id),)).rowcount > 0

    def delete_push_subscription(self, endpoint: str) -> bool:
        digest = hashlib.sha256(endpoint.encode("utf-8")).hexdigest()
        with self.lock, self.conn:
            return self.conn.execute("DELETE FROM push_subscriptions WHERE endpoint_hash=?", (digest,)).rowcount > 0

    def clear_push_subscriptions(self) -> int:
        with self.lock, self.conn:
            return self.conn.execute("DELETE FROM push_subscriptions").rowcount

    def mark_push_delivery(self, subscription_id: int, success: bool, error: str = "") -> None:
        with self.lock, self.conn:
            if success:
                self.conn.execute("UPDATE push_subscriptions SET last_success_at=?, last_error=NULL WHERE id=?", (now_ms(), int(subscription_id)))
            else:
                self.conn.execute("UPDATE push_subscriptions SET last_failure_at=?, last_error=? WHERE id=?", (now_ms(), str(error)[:240], int(subscription_id)))

    def push_status(self) -> dict[str, Any]:
        with self.lock:
            row = self.conn.execute(
                "SELECT COUNT(*) AS n, MAX(updated_at) AS updated_at, MAX(last_success_at) AS last_success_at, MAX(last_failure_at) AS last_failure_at FROM push_subscriptions"
            ).fetchone()
            return {key: (int(row[key]) if row[key] is not None else (0 if key == "n" else None)) for key in ("n", "updated_at", "last_success_at", "last_failure_at")}

    def logs(self, limit: int = 50) -> list[dict[str, Any]]:
        limit = max(1, min(int(limit), 1000))
        with self.lock:
            rows = self.conn.execute("SELECT * FROM logs ORDER BY ts DESC, id DESC LIMIT ?", (limit,)).fetchall()
            result = []
            for r in rows:
                item = dict(r)
                item["data"] = json.loads(item.pop("data_json")) if item.get("data_json") else None
                result.append(item)
            return result

    # ----------------------------------------------------------------- users
    def user_count(self) -> int:
        with self.lock:
            return int(self.conn.execute("SELECT COUNT(*) AS n FROM users").fetchone()["n"])

    def list_users(self) -> list[dict[str, Any]]:
        """Metadatos de cuentas para administración. Nunca incluye hashes de contraseña."""
        with self.lock:
            rows = self.conn.execute(
                """SELECT u.id,u.username,u.role,u.is_active,u.must_change_password,u.created_at,u.last_login_at,
                          (SELECT COUNT(*) FROM sessions s WHERE s.user_id=u.id AND s.expires_at>=?) AS active_sessions
                   FROM users u ORDER BY u.id""",
                (now_ms(),),
            ).fetchall()
        result: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            item["is_active"] = bool(item["is_active"])
            item["must_change_password"] = bool(item["must_change_password"])
            item["active_sessions"] = int(item["active_sessions"] or 0)
            result.append(item)
        return result

    def set_user_password(self, username: str, password_hash: str) -> bool:
        with self.lock, self.conn:
            return self.conn.execute("UPDATE users SET password_hash=? WHERE username=?", (password_hash, username)).rowcount > 0

    def create_user(self, username: str, password_hash: str, *, role: str = "user", must_change_password: bool = False) -> int:
        with self.lock, self.conn:
            cur = self.conn.execute(
                "INSERT INTO users(username,password_hash,created_at,role,must_change_password) VALUES (?,?,?,?,?)",
                (username, password_hash, now_ms(), role, 1 if must_change_password else 0),
            )
            return int(cur.lastrowid)

    def get_user(self, username: str = "admin") -> dict[str, Any] | None:
        with self.lock:
            row = self.conn.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
            return dict(row) if row else None

    def get_user_by_id(self, user_id: int) -> dict[str, Any] | None:
        with self.lock:
            row = self.conn.execute("SELECT * FROM users WHERE id=?", (int(user_id),)).fetchone()
            return dict(row) if row else None

    def touch_last_login(self, user_id: int) -> None:
        with self.lock, self.conn:
            self.conn.execute("UPDATE users SET last_login_at=? WHERE id=?", (now_ms(), int(user_id)))

    def set_password(self, username: str, password_hash: str) -> bool:
        """Compatibilidad: cambia la clave y revoca solo las sesiones de ese usuario."""
        with self.lock, self.conn:
            cur = self.conn.execute("UPDATE users SET password_hash=? WHERE username=?", (password_hash, username))
            self.conn.execute(
                "DELETE FROM sessions WHERE user_id=(SELECT id FROM users WHERE username=?)", (username,)
            )
            return cur.rowcount > 0

    def update_user_password(
        self, user_id: int, password_hash: str, *, must_change_password: bool, keep_token_hash: str | None = None
    ) -> bool:
        """Cambia el hash y revoca las sesiones del usuario, opcionalmente conservando la actual."""
        with self.lock, self.conn:
            cur = self.conn.execute(
                "UPDATE users SET password_hash=?, must_change_password=? WHERE id=?",
                (password_hash, 1 if must_change_password else 0, int(user_id)),
            )
            if keep_token_hash:
                self.conn.execute(
                    "DELETE FROM sessions WHERE user_id=? AND token_hash<>?", (int(user_id), keep_token_hash)
                )
            else:
                self.conn.execute("DELETE FROM sessions WHERE user_id=?", (int(user_id),))
            return cur.rowcount > 0

    def update_user_access(self, user_id: int, *, role: str | None = None, active: bool | None = None) -> bool:
        assignments: list[str] = []
        values: list[Any] = []
        if role is not None:
            assignments.append("role=?")
            values.append(role)
        if active is not None:
            assignments.append("is_active=?")
            values.append(1 if active else 0)
        if not assignments:
            return self.get_user_by_id(user_id) is not None
        values.append(int(user_id))
        with self.lock, self.conn:
            cur = self.conn.execute(f"UPDATE users SET {', '.join(assignments)} WHERE id=?", tuple(values))
            if active is False:
                self.conn.execute("DELETE FROM sessions WHERE user_id=?", (int(user_id),))
            return cur.rowcount > 0

    def delete_user_sessions(self, user_id: int, except_token_hash: str | None = None) -> None:
        with self.lock, self.conn:
            if except_token_hash:
                self.conn.execute(
                    "DELETE FROM sessions WHERE user_id=? AND token_hash<>?", (int(user_id), except_token_hash)
                )
            else:
                self.conn.execute("DELETE FROM sessions WHERE user_id=?", (int(user_id),))

    def add_session(self, token_hash: str, user_id: int, csrf: str, expires_at: int) -> None:
        with self.lock, self.conn:
            self.conn.execute("DELETE FROM sessions WHERE expires_at < ?", (now_ms(),))
            self.conn.execute(
                "INSERT INTO sessions(token_hash,user_id,csrf_token,created_at,expires_at) VALUES (?,?,?,?,?)",
                (token_hash, user_id, csrf, now_ms(), expires_at),
            )

    def get_session(self, token_hash: str) -> dict[str, Any] | None:
        with self.lock:
            row = self.conn.execute(
                """SELECT s.token_hash,s.user_id,s.csrf_token,s.expires_at,u.username,u.role,u.is_active,u.must_change_password
                   FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token_hash=?""",
                (token_hash,),
            ).fetchone()
            if not row:
                return None
            if int(row["expires_at"]) < now_ms() or not bool(row["is_active"]):
                with self.conn:
                    self.conn.execute("DELETE FROM sessions WHERE token_hash=?", (token_hash,))
                return None
            result = dict(row)
            result["is_active"] = bool(result["is_active"])
            result["must_change_password"] = bool(result["must_change_password"])
            return result

    def delete_session(self, token_hash: str) -> None:
        with self.lock, self.conn:
            self.conn.execute("DELETE FROM sessions WHERE token_hash=?", (token_hash,))

    def delete_all_sessions(self) -> None:
        with self.lock, self.conn:
            self.conn.execute("DELETE FROM sessions")

    # --------------------------------------------------- credenciales cifradas
    def save_exchange_credentials(self, *, api_key_enc: bytes, api_secret_enc: bytes, api_key_hint: str, fingerprint: str, verified_at: int, account: dict[str, Any]) -> None:
        now = now_ms()
        with self.lock, self.conn:
            self.conn.execute(
                """INSERT INTO exchange_credentials(id,api_key_enc,api_secret_enc,api_key_hint,fingerprint,created_at,updated_at,verified_at,account_json)
                   VALUES(1,?,?,?,?,?,?,?,?)
                   ON CONFLICT(id) DO UPDATE SET api_key_enc=excluded.api_key_enc, api_secret_enc=excluded.api_secret_enc,
                     api_key_hint=excluded.api_key_hint, fingerprint=excluded.fingerprint, updated_at=excluded.updated_at,
                     verified_at=excluded.verified_at, account_json=excluded.account_json""",
                (sqlite3.Binary(api_key_enc), sqlite3.Binary(api_secret_enc), api_key_hint, fingerprint, now, now, int(verified_at), json.dumps(account, ensure_ascii=False)),
            )

    def credential_meta(self) -> dict[str, Any] | None:
        with self.lock:
            row = self.conn.execute(
                "SELECT api_key_hint,fingerprint,created_at,updated_at,verified_at,account_json FROM exchange_credentials WHERE id=1"
            ).fetchone()
            if not row:
                return None
            item = dict(row)
            item["account"] = json.loads(item.pop("account_json")) if item.get("account_json") else None
            return item

    def get_exchange_credentials(self) -> dict[str, Any] | None:
        with self.lock:
            row = self.conn.execute("SELECT api_key_enc,api_secret_enc,api_key_hint,fingerprint,verified_at,account_json FROM exchange_credentials WHERE id=1").fetchone()
            if not row:
                return None
            item = dict(row)
            item["api_key_enc"] = bytes(item["api_key_enc"])
            item["api_secret_enc"] = bytes(item["api_secret_enc"])
            item["account"] = json.loads(item.pop("account_json")) if item.get("account_json") else None
            return item

    def update_exchange_account(self, verified_at: int, account: dict[str, Any]) -> None:
        with self.lock, self.conn:
            self.conn.execute(
                "UPDATE exchange_credentials SET verified_at=?, updated_at=?, account_json=? WHERE id=1",
                (int(verified_at), now_ms(), json.dumps(account, ensure_ascii=False)),
            )

    def delete_exchange_credentials(self) -> bool:
        with self.lock, self.conn:
            cur = self.conn.execute("DELETE FROM exchange_credentials WHERE id=1")
            return cur.rowcount > 0

    # --------------------------------------------------- Testnet separado
    def save_testnet_credentials(self, *, api_key_enc: bytes, api_secret_enc: bytes, api_key_hint: str, fingerprint: str, verified_at: int, account: dict[str, Any]) -> None:
        now = now_ms()
        with self.lock, self.conn:
            self.conn.execute(
                """INSERT INTO testnet_credentials(id,api_key_enc,api_secret_enc,api_key_hint,fingerprint,created_at,updated_at,verified_at,account_json)
                   VALUES(1,?,?,?,?,?,?,?,?)
                   ON CONFLICT(id) DO UPDATE SET api_key_enc=excluded.api_key_enc, api_secret_enc=excluded.api_secret_enc,
                     api_key_hint=excluded.api_key_hint, fingerprint=excluded.fingerprint, updated_at=excluded.updated_at,
                     verified_at=excluded.verified_at, account_json=excluded.account_json""",
                (sqlite3.Binary(api_key_enc), sqlite3.Binary(api_secret_enc), api_key_hint, fingerprint, now, now, int(verified_at), json.dumps(account, ensure_ascii=False)),
            )

    def testnet_credential_meta(self) -> dict[str, Any] | None:
        with self.lock:
            row = self.conn.execute("SELECT api_key_hint,fingerprint,created_at,updated_at,verified_at,account_json FROM testnet_credentials WHERE id=1").fetchone()
            if not row:
                return None
            item = dict(row)
            item["account"] = json.loads(item.pop("account_json")) if item.get("account_json") else None
            return item

    def get_testnet_credentials(self) -> dict[str, Any] | None:
        with self.lock:
            row = self.conn.execute("SELECT api_key_enc,api_secret_enc,api_key_hint,fingerprint,verified_at,account_json FROM testnet_credentials WHERE id=1").fetchone()
            if not row:
                return None
            item = dict(row)
            item["api_key_enc"] = bytes(item["api_key_enc"])
            item["api_secret_enc"] = bytes(item["api_secret_enc"])
            item["account"] = json.loads(item.pop("account_json")) if item.get("account_json") else None
            return item

    def update_testnet_account(self, verified_at: int, account: dict[str, Any]) -> None:
        with self.lock, self.conn:
            self.conn.execute("UPDATE testnet_credentials SET verified_at=?, updated_at=?, account_json=? WHERE id=1", (int(verified_at), now_ms(), json.dumps(account, ensure_ascii=False)))

    def delete_testnet_credentials(self) -> bool:
        with self.lock, self.conn:
            cur = self.conn.execute("DELETE FROM testnet_credentials WHERE id=1")
            return cur.rowcount > 0

    def load_testnet_position(self) -> dict[str, Any] | None:
        with self.lock:
            row = self.conn.execute("SELECT data_json FROM testnet_position WHERE id=1").fetchone()
            return json.loads(row["data_json"]) if row else None

    def save_testnet_position(self, pos: dict[str, Any]) -> None:
        with self.lock, self.conn:
            self.conn.execute("INSERT INTO testnet_position(id,data_json) VALUES(1,?) ON CONFLICT(id) DO UPDATE SET data_json=excluded.data_json", (json.dumps(pos, ensure_ascii=False),))

    def delete_testnet_position(self) -> None:
        with self.lock, self.conn:
            self.conn.execute("DELETE FROM testnet_position WHERE id=1")

    def insert_testnet_trade(self, trade: dict[str, Any]) -> int:
        fields = ["symbol", "side", "qty", "entry_price", "exit_price", "entry_ts", "exit_ts", "stop_price", "take_price", "gross_pnl", "fees", "pnl", "r_multiple", "reason", "entry_order_id", "exit_order_id", "config_version"]
        with self.lock, self.conn:
            cur = self.conn.execute(f"INSERT INTO testnet_trades({','.join(fields)}) VALUES ({','.join('?' for _ in fields)})", tuple(trade.get(k) for k in fields))
            return int(cur.lastrowid)

    def testnet_trades(self, limit: int = 30) -> list[dict[str, Any]]:
        with self.lock:
            return [dict(r) for r in self.conn.execute("SELECT * FROM testnet_trades ORDER BY exit_ts DESC, id DESC LIMIT ?", (int(limit),)).fetchall()]

    def clear_testnet_journal(self) -> None:
        with self.lock, self.conn:
            self.conn.execute("DELETE FROM testnet_trades")

    # --------------------------------------------------- OKX Demo separado
    def save_okx_credentials(self, *, api_key_enc: bytes, api_secret_enc: bytes, passphrase_enc: bytes, api_key_hint: str, fingerprint: str, verified_at: int, account: dict[str, Any]) -> None:
        now = now_ms()
        with self.lock, self.conn:
            self.conn.execute("""INSERT INTO okx_credentials(id,api_key_enc,api_secret_enc,passphrase_enc,api_key_hint,fingerprint,created_at,updated_at,verified_at,account_json)
                VALUES(1,?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET api_key_enc=excluded.api_key_enc,api_secret_enc=excluded.api_secret_enc,passphrase_enc=excluded.passphrase_enc,
                api_key_hint=excluded.api_key_hint,fingerprint=excluded.fingerprint,updated_at=excluded.updated_at,verified_at=excluded.verified_at,account_json=excluded.account_json""",
                (sqlite3.Binary(api_key_enc), sqlite3.Binary(api_secret_enc), sqlite3.Binary(passphrase_enc), api_key_hint, fingerprint, now, now, int(verified_at), json.dumps(account, ensure_ascii=False)))

    def okx_credential_meta(self) -> dict[str, Any] | None:
        with self.lock:
            row = self.conn.execute("SELECT api_key_hint,fingerprint,created_at,updated_at,verified_at,account_json FROM okx_credentials WHERE id=1").fetchone()
            if not row: return None
            item = dict(row); item["account"] = json.loads(item.pop("account_json")) if item.get("account_json") else None; return item

    def get_okx_credentials(self) -> dict[str, Any] | None:
        with self.lock:
            row = self.conn.execute("SELECT api_key_enc,api_secret_enc,passphrase_enc,api_key_hint,fingerprint,verified_at,account_json FROM okx_credentials WHERE id=1").fetchone()
            if not row: return None
            item = {k: bytes(row[k]) if k.endswith("_enc") else row[k] for k in row.keys()}
            item["account"] = json.loads(item.pop("account_json")) if item.get("account_json") else None; return item

    def update_okx_account(self, verified_at: int, account: dict[str, Any]) -> None:
        with self.lock, self.conn:
            self.conn.execute("UPDATE okx_credentials SET verified_at=?,updated_at=?,account_json=? WHERE id=1", (int(verified_at), now_ms(), json.dumps(account, ensure_ascii=False)))

    def delete_okx_credentials(self) -> bool:
        with self.lock, self.conn:
            return self.conn.execute("DELETE FROM okx_credentials WHERE id=1").rowcount > 0

    def load_okx_position(self) -> dict[str, Any] | None:
        with self.lock:
            row = self.conn.execute("SELECT data_json FROM okx_position WHERE id=1").fetchone(); return json.loads(row["data_json"]) if row else None

    def save_okx_position(self, pos: dict[str, Any]) -> None:
        with self.lock, self.conn:
            self.conn.execute("INSERT INTO okx_position(id,data_json) VALUES(1,?) ON CONFLICT(id) DO UPDATE SET data_json=excluded.data_json", (json.dumps(pos, ensure_ascii=False),))

    def delete_okx_position(self) -> None:
        with self.lock, self.conn:
            self.conn.execute("DELETE FROM okx_position WHERE id=1")

    def insert_okx_trade(self, trade: dict[str, Any]) -> int:
        fields = ["symbol", "side", "qty", "entry_price", "exit_price", "entry_ts", "exit_ts", "stop_price", "take_price", "gross_pnl", "fees", "pnl", "r_multiple", "reason", "entry_order_id", "exit_order_id", "config_version"]
        with self.lock, self.conn:
            cur = self.conn.execute(f"INSERT INTO okx_trades({','.join(fields)}) VALUES ({','.join('?' for _ in fields)})", tuple(trade.get(k) for k in fields)); return int(cur.lastrowid)

    def okx_trades(self, limit: int = 30) -> list[dict[str, Any]]:
        with self.lock:
            return [dict(r) for r in self.conn.execute("SELECT * FROM okx_trades ORDER BY exit_ts DESC,id DESC LIMIT ?", (int(limit),)).fetchall()]

    def correct_okx_trade_execution(self, trade_id: int, *, expected: dict[str, Any], corrected: dict[str, Any], source: str, note: str) -> dict[str, Any]:
        """Corrige una fila histórica con datos verificados del exchange y conserva el antes/después."""
        allowed = {"exit_price", "exit_ts", "gross_pnl", "fees", "pnl", "r_multiple", "exit_order_id"}
        if not corrected or not set(corrected) <= allowed or not str(source).strip() or not str(note).strip(): raise ValueError("Corrección histórica incompleta o con campos no permitidos.")
        with self.lock:
            row = self.conn.execute("SELECT * FROM okx_trades WHERE id=?", (int(trade_id),)).fetchone()
            if not row: raise KeyError(f"No existe el trade histórico {trade_id}.")
            before = dict(row)
            for key, value in expected.items():
                if key not in before: raise ValueError(f"Campo esperado desconocido: {key}")
                old, wanted = before[key], value
                same = (isinstance(old, (int, float)) and isinstance(wanted, (int, float)) and not isinstance(old, bool) and math.isclose(float(old), float(wanted), rel_tol=1e-12, abs_tol=1e-12)) or old == wanted
                if not same: raise ValueError(f"El trade {trade_id} no coincide con el estado esperado en {key}; no se sobrescribió.")
            after = {**before, **corrected}
            if not (float(after["exit_price"]) > 0 and int(after["exit_ts"]) > 0): raise ValueError("Salida corregida inválida.")
            if abs((float(after["gross_pnl"]) - float(after["fees"])) - float(after["pnl"])) > 1e-8: raise ValueError("PnL corregido no concilia con bruto menos comisiones.")
            risk = abs(float(before["entry_price"]) - float(before["stop_price"])) * float(before["qty"])
            if risk <= 0 or abs(float(after["r_multiple"]) - float(after["pnl"]) / risk) > 1e-8: raise ValueError("R corregido no concilia con el riesgo inicial.")
            assignments = ",".join(f"{key}=?" for key in corrected)
            with self.conn:
                self.conn.execute(f"UPDATE okx_trades SET {assignments} WHERE id=?", tuple(corrected[k] for k in corrected) + (int(trade_id),))
                self.conn.execute("INSERT INTO okx_trade_corrections(trade_id,corrected_at,source,note,before_json,after_json) VALUES(?,?,?,?,?,?)", (int(trade_id), now_ms(), str(source), str(note), json.dumps(before, ensure_ascii=False), json.dumps(after, ensure_ascii=False)))
            return dict(self.conn.execute("SELECT * FROM okx_trades WHERE id=?", (int(trade_id),)).fetchone())

    def okx_trade_corrections(self, trade_id: int | None = None) -> list[dict[str, Any]]:
        with self.lock:
            rows = self.conn.execute("SELECT * FROM okx_trade_corrections WHERE trade_id=? ORDER BY id", (int(trade_id),)).fetchall() if trade_id is not None else self.conn.execute("SELECT * FROM okx_trade_corrections ORDER BY id").fetchall()
            return [dict(row) for row in rows]

    def save_okx_entry_snapshot(self, *, snapshot_id: str, entry_order_id: str | None, symbol: str, side: int, signal_ts: int, opened_at: int, timeframe: str, image_svg: bytes) -> None:
        with self.lock, self.conn:
            self.conn.execute("""INSERT INTO okx_entry_snapshots(snapshot_id,entry_order_id,symbol,side,signal_ts,opened_at,timeframe,created_at,image_svg)
                VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(snapshot_id) DO NOTHING""", (str(snapshot_id), entry_order_id, symbol, int(side), int(signal_ts), int(opened_at), timeframe, now_ms(), sqlite3.Binary(image_svg)))

    def okx_entry_snapshot(self, snapshot_id: str) -> dict[str, Any] | None:
        with self.lock:
            row = self.conn.execute("SELECT snapshot_id,entry_order_id,symbol,side,signal_ts,opened_at,timeframe,created_at,image_svg FROM okx_entry_snapshots WHERE snapshot_id=?", (str(snapshot_id),)).fetchone()
            return dict(row) if row else None

    def okx_snapshot_id_for_order(self, entry_order_id: str | None) -> str | None:
        if not entry_order_id: return None
        with self.lock:
            row = self.conn.execute("SELECT snapshot_id FROM okx_entry_snapshots WHERE entry_order_id=? ORDER BY created_at DESC LIMIT 1", (str(entry_order_id),)).fetchone()
            return str(row["snapshot_id"]) if row else None

    def save_okx_trade_review(self, *, review_id: str, entry_order_id: str | None, symbol: str, timeframe: str, image_svg: bytes) -> None:
        with self.lock, self.conn:
            self.conn.execute("""INSERT INTO okx_trade_reviews(review_id,entry_order_id,symbol,timeframe,created_at,image_svg)
                VALUES(?,?,?,?,?,?) ON CONFLICT(review_id) DO NOTHING""", (str(review_id), entry_order_id, symbol, timeframe, now_ms(), sqlite3.Binary(image_svg)))

    def okx_trade_review(self, review_id: str) -> dict[str, Any] | None:
        with self.lock:
            row = self.conn.execute("SELECT review_id,entry_order_id,symbol,timeframe,created_at,image_svg FROM okx_trade_reviews WHERE review_id=?", (str(review_id),)).fetchone()
            return dict(row) if row else None

    def okx_review_id_for_order(self, entry_order_id: str | None) -> str | None:
        if not entry_order_id: return None
        with self.lock:
            row = self.conn.execute("SELECT review_id FROM okx_trade_reviews WHERE entry_order_id=? ORDER BY created_at DESC LIMIT 1", (str(entry_order_id),)).fetchone()
            return str(row["review_id"]) if row else None

    def clear_okx_journal(self) -> None:
        with self.lock, self.conn:
            self.conn.execute("DELETE FROM okx_trades")
            self.conn.execute("DELETE FROM okx_trade_corrections")
            self.conn.execute("DELETE FROM okx_entry_snapshots")
            self.conn.execute("DELETE FROM okx_trade_reviews")

    # OKX cuenta real: SOLO LECTURA, tabla separada de OKX Demo.
    def save_okx_real_credentials(self, *, api_key_enc: bytes, api_secret_enc: bytes, passphrase_enc: bytes, api_key_hint: str, fingerprint: str, verified_at: int, account: dict[str, Any]) -> None:
        now = now_ms()
        with self.lock, self.conn:
            self.conn.execute("""INSERT INTO okx_real_credentials(id,api_key_enc,api_secret_enc,passphrase_enc,api_key_hint,fingerprint,created_at,updated_at,verified_at,account_json)
                VALUES(1,?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET api_key_enc=excluded.api_key_enc,api_secret_enc=excluded.api_secret_enc,passphrase_enc=excluded.passphrase_enc,
                api_key_hint=excluded.api_key_hint,fingerprint=excluded.fingerprint,updated_at=excluded.updated_at,verified_at=excluded.verified_at,account_json=excluded.account_json""",
                (sqlite3.Binary(api_key_enc), sqlite3.Binary(api_secret_enc), sqlite3.Binary(passphrase_enc), api_key_hint, fingerprint, now, now, int(verified_at), json.dumps(account, ensure_ascii=False)))

    def okx_real_credential_meta(self) -> dict[str, Any] | None:
        with self.lock:
            row = self.conn.execute("SELECT api_key_hint,fingerprint,created_at,updated_at,verified_at,account_json FROM okx_real_credentials WHERE id=1").fetchone()
            if not row: return None
            item = dict(row); item["account"] = json.loads(item.pop("account_json")) if item.get("account_json") else None; return item

    def get_okx_real_credentials(self) -> dict[str, Any] | None:
        with self.lock:
            row = self.conn.execute("SELECT api_key_enc,api_secret_enc,passphrase_enc FROM okx_real_credentials WHERE id=1").fetchone()
            return {k: bytes(row[k]) for k in row.keys()} if row else None

    def update_okx_real_account(self, verified_at: int, account: dict[str, Any]) -> None:
        with self.lock, self.conn:
            self.conn.execute("UPDATE okx_real_credentials SET verified_at=?,updated_at=?,account_json=? WHERE id=1", (int(verified_at), now_ms(), json.dumps(account, ensure_ascii=False)))

    def delete_okx_real_credentials(self) -> bool:
        with self.lock, self.conn:
            return self.conn.execute("DELETE FROM okx_real_credentials WHERE id=1").rowcount > 0
