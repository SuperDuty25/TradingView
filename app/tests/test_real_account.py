from __future__ import annotations

import sqlite3

import pytest

from smcdesk.real_account import ExchangeError
from smcdesk.vault import protect, unprotect


def test_dpapi_roundtrip_encrypts_and_does_not_store_plaintext():
    secret = "ClavePruebaQueNoDebeVerse-0123456789"
    cipher = protect(secret)
    assert isinstance(cipher, bytes) and secret.encode() not in cipher
    assert unprotect(cipher) == secret
    with pytest.raises(Exception):
        unprotect(cipher[:-4] + b"\x00\x00\x00\x00")


class FakeReadOnlyClient:
    calls = []
    fail_next = False

    def __init__(self, api_key, api_secret):
        self.api_key, self.api_secret = api_key, api_secret

    def fetch_readonly_account(self):
        type(self).calls.append(self.api_key[-4:])
        if type(self).fail_next:
            raise ExchangeError("Binance rechazó la API key o sus permisos. No se guardó nada.", "binance_permissions", 400)
        return {
            "fetched_at": 1797690000000, "account_type": "Binance USDⓈ-M · Futuros",
            "summary": {"wallet_balance": 200.0, "unrealized_pnl": 0.0, "margin_balance": 200.0, "available_balance": 200.0, "maintenance_margin": 0.0, "usdt_wallet": 200.0, "usdt_available": 200.0, "usdt_margin_balance": 200.0, "usdt_unrealized": 0.0},
            "positions": [], "open_orders_count": 0, "open_orders": [], "orders_error": None,
        }


def test_real_account_connection_read_only_encrypted_and_disconnect(app, client, authed):
    FakeReadOnlyClient.calls = []; FakeReadOnlyClient.fail_next = False
    app.state.real_account.client_factory = lambda key, secret: FakeReadOnlyClient(key, secret)
    status = client.get("/api/real-account", headers=authed).json()
    assert status["connected"] is False and status["read_only"] is True and status["execution_enabled"] is False
    key, secret = "TESTKEY1234567890ABCD", "TESTSECRET1234567890ABCDEFGHIJKLMNOP"
    r = client.post("/api/real-account/connect", json={"api_key": key, "api_secret": secret})
    assert r.status_code == 403  # exige CSRF
    r = client.post("/api/real-account/connect", headers=authed, json={"api_key": key, "api_secret": secret})
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["connected"] is True and data["read_only"] is True and data["execution_enabled"] is False
    assert data["api_key_hint"] == "••••ABCD" and len(data["fingerprint"]) == 16
    assert data["account"]["summary"]["available_balance"] == 200.0 and data["account"]["positions"] == []
    assert key not in r.text and secret not in r.text
    assert FakeReadOnlyClient.calls == ["ABCD"]
    # El cuerpo paginado de modo Real refleja solo lectura y sigue sin habilitar ejecución.
    mode = client.get("/api/mode", headers=authed).json()
    assert mode["current"] == "demo" and mode["modes"][1]["available"] is False
    credentials_blocker = next(item for item in mode["real_blockers"] if item["key"] == "credentials")
    assert credentials_blocker["ready"] is False and "solo lectura" in credentials_blocker["detail"]
    assert client.post("/api/mode", headers=authed, json={"mode": "real"}).status_code == 409
    # La base contiene cifrado DPAPI, no texto plano.
    raw = sqlite3.connect(app.state.store.path).execute("SELECT api_key_enc,api_secret_enc FROM exchange_credentials").fetchone()
    assert key.encode() not in raw[0] and secret.encode() not in raw[1]
    assert unprotect(bytes(raw[0])) == key and unprotect(bytes(raw[1])) == secret
    r = client.post("/api/real-account/refresh", headers=authed)
    assert r.status_code == 200 and FakeReadOnlyClient.calls == ["ABCD", "ABCD"]
    assert not any(secret in item["message"] or key in item["message"] for item in app.state.store.logs())
    r = client.delete("/api/real-account", headers=authed)
    assert r.status_code == 200 and r.json()["connected"] is False and r.json()["account"] is None
    assert app.state.store.credential_meta() is None
    assert client.post("/api/real-account/refresh", headers=authed).status_code == 409


def test_real_account_rejects_bad_credentials_without_saving(app, client, authed):
    FakeReadOnlyClient.calls = []; FakeReadOnlyClient.fail_next = True
    app.state.real_account.client_factory = lambda key, secret: FakeReadOnlyClient(key, secret)
    r = client.post("/api/real-account/connect", headers=authed, json={"api_key": "TESTKEY1234567890ABCD", "api_secret": "TESTSECRET1234567890ABCDEFGHIJKLMNOP"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "binance_permissions"
    assert app.state.store.credential_meta() is None
    r = client.post("/api/real-account/connect", headers=authed, json={"api_key": "corta", "api_secret": "x"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_credentials_input"
