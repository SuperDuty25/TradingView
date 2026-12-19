from __future__ import annotations

import json
from pathlib import Path
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient


def test_fernet_vault_env_key_and_tamper(monkeypatch):
    from smcdesk.vault import VaultError, protect, unprotect, vault_info
    key = Fernet.generate_key().decode()
    monkeypatch.setenv("DESDIBOT_VAULT_KEY", key)
    assert vault_info()["backend"] == "fernet_env"
    cipher = protect("SecretoNube-0123456789")
    assert cipher.startswith(b"DBF1:") and b"SecretoNube" not in cipher
    assert unprotect(cipher) == "SecretoNube-0123456789"
    with pytest.raises(VaultError):
        unprotect(cipher[:-6] + b"AAAAAA")
    monkeypatch.delenv("DESDIBOT_VAULT_KEY")
    with pytest.raises(VaultError):
        unprotect(cipher)
    assert vault_info()["backend"] in ("dpapi", "unavailable")


def test_cloud_startup_bootstrap_admin_health_and_fernet_storage(tmp_path, monkeypatch):
    from smcdesk.api import create_app
    monkeypatch.setenv("DESDIBOT_VAULT_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("DESDIBOT_ADMIN_PASSWORD", "NubeSegura2026")
    monkeypatch.setenv("SMC_DATA_DIR", str(tmp_path / "data"))
    app = create_app(tmp_path / "data", auto_market=False)
    with TestClient(app) as c:
        h = c.get("/api/health").json()
        assert h["vault"] == "fernet_env" and h["persistent_volume"] is True and h["cloud_ready"] is True
        assert c.get("/api/auth/status").json()["setup_required"] is False
        r = c.post("/api/auth/login", json={"password": "NubeSegura2026"})
        assert r.status_code == 200, r.text
        assert (app.state.store.user_count()) == 1
        assert "DESDIBOT_ADMIN_PASSWORD" not in __import__("os").environ
        assert "auth.bootstrap" in [x["event"] for x in app.state.store.logs(50)]


def test_railway_json_single_replica_and_healthcheck():
    root = Path(__file__).resolve().parents[2]
    cfg = json.loads((root / "railway.json").read_text(encoding="utf-8"))
    assert cfg["deploy"]["numReplicas"] == 1
    assert cfg["deploy"]["healthcheckPath"] == "/api/health"
    assert "--host 0.0.0.0" in cfg["deploy"]["startCommand"] and "--no-browser" in cfg["deploy"]["startCommand"]
    assert (root / ".python-version").read_text(encoding="utf-8").strip().startswith("3.12")
    assert "cryptography==" in (root / "app" / "requirements.txt").read_text(encoding="utf-8")


def test_run_py_cloud_defaults(monkeypatch):
    import run
    monkeypatch.setenv("PORT", "9099"); monkeypatch.setenv("RAILWAY_ENVIRONMENT", "production")
    assert run._default_port() == 9099 and run._default_host() == "0.0.0.0"
    monkeypatch.delenv("PORT", raising=False); monkeypatch.delenv("RAILWAY_ENVIRONMENT", raising=False)
    assert run._default_port() == 8765 and run._default_host() == "127.0.0.1"

def test_chart_fallback_okx_when_binance_geo_blocked(monkeypatch):
    from smcdesk import market
    sample = [{"time": 1700000000, "open": 1.0, "high": 2.0, "low": 0.5, "close": 1.5, "volume": 10.0, "closed": True}]
    monkeypatch.setattr(market, "_chart_from_binance", lambda *a, **k: (_ for _ in ()).throw(market.MarketError("Binance: HTTP Error 451")))
    monkeypatch.setattr(market, "_chart_from_okx", lambda *a, **k: sample)
    monkeypatch.setenv("SMC_CHART_PROVIDER", "auto")
    assert market.fetch_chart("BTCUSDT", "15m", 100) == sample
    monkeypatch.setenv("SMC_CHART_PROVIDER", "okx")
    monkeypatch.setattr(market, "_chart_from_okx", lambda *a, **k: (market._CHART_SOURCE.update(label="OKX SWAP · USDT lineal · velas públicas") or sample))
    assert market.fetch_chart("BTCUSDT", "15m", 100) == sample and market.chart_source_label().startswith("OKX")