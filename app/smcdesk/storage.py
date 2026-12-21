"""Persistencia SQLite: configuración versionada, cuenta paper, usuarios y logs."""
from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import threading
import time
from typing import Any

from .config import DEFAULTS, config_hash, validate_config


def now_ms() -> int:
    return int(time.time() * 1000)


class Storage:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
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
                    created_at INTEGER NOT NULL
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
                CREATE TABLE IF NOT EXISTS okx_real_credentials (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    api_key_enc BLOB NOT NULL, api_secret_enc BLOB NOT NULL, passphrase_enc BLOB NOT NULL,
                    api_key_hint TEXT NOT NULL, fingerprint TEXT NOT NULL, created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL,
                    verified_at INTEGER, account_json TEXT
                );
                """
            )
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
    def add_log(self, level: str, event: str, message: str, data: dict[str, Any] | None = None) -> int:
        with self.lock, self.conn:
            cur = self.conn.execute(
                "INSERT INTO logs(ts,level,event,message,data_json) VALUES (?,?,?,?,?)",
                (now_ms(), level, event, message, json.dumps(data, ensure_ascii=False) if data is not None else None),
            )
            return int(cur.lastrowid)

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

    def set_user_password(self, username: str, password_hash: str) -> bool:
        with self.lock, self.conn:
            return self.conn.execute("UPDATE users SET password_hash=? WHERE username=?", (password_hash, username)).rowcount > 0
    def create_user(self, username: str, password_hash: str) -> int:
        with self.lock, self.conn:
            cur = self.conn.execute("INSERT INTO users(username,password_hash,created_at) VALUES (?,?,?)", (username, password_hash, now_ms()))
            return int(cur.lastrowid)

    def get_user(self, username: str = "admin") -> dict[str, Any] | None:
        with self.lock:
            row = self.conn.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
            return dict(row) if row else None

    def set_password(self, username: str, password_hash: str) -> bool:
        with self.lock, self.conn:
            cur = self.conn.execute("UPDATE users SET password_hash=? WHERE username=?", (password_hash, username))
            self.conn.execute("DELETE FROM sessions")
            return cur.rowcount > 0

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
                "SELECT s.token_hash,s.user_id,s.csrf_token,s.expires_at,u.username FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token_hash=?",
                (token_hash,),
            ).fetchone()
            if not row:
                return None
            if int(row["expires_at"]) < now_ms():
                with self.conn:
                    self.conn.execute("DELETE FROM sessions WHERE token_hash=?", (token_hash,))
                return None
            return dict(row)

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

    def clear_okx_journal(self) -> None:
        with self.lock, self.conn:
            self.conn.execute("DELETE FROM okx_trades")
            self.conn.execute("DELETE FROM okx_entry_snapshots")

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
