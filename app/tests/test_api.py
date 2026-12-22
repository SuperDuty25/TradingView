from __future__ import annotations

from fastapi.testclient import TestClient


def test_health_and_first_run_auth(client):
    health = client.get("/api/health").json()
    assert health["mode"] == "PAPER" and health["app"] == "DesDiBot" and health["version"] == "0.25.0"
    assert client.get("/api/state").status_code == 401
    st = client.get("/api/auth/status").json()
    assert st["setup_required"] is True and st["authenticated"] is False
    assert st["username"] is None and st["role"] is None and st["csrf_token"] is None
    assert st["must_change_password"] is False and st["password_managed_by_env"] is False
    r = client.post("/api/auth/setup", json={"password": "corta", "confirmation": "corta"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "weak_password"
    r = client.post("/api/auth/setup", json={"password": "PruebaSegura2026", "confirmation": "PruebaSegura2026"})
    assert r.status_code == 200 and r.json()["csrf_token"]
    st = client.get("/api/auth/status").json()
    assert st["authenticated"] and st["setup_required"] is False and st["csrf_token"]
    assert client.post("/api/auth/setup", json={"password": "OtraSegura2026", "confirmation": "OtraSegura2026"}).status_code == 409


def test_config_controls_csrf_and_auth_flow(client, authed):
    h = authed
    meta = client.get("/api/meta").json()
    assert meta["app"]["mode"] == "PAPER" and len(meta["schema"]["groups"]) == 7
    assert client.post("/api/control/start").status_code == 403  # sin CSRF
    s = client.post("/api/control/start", headers=h).json()
    assert s["bot"]["enabled"] and s["bot"]["status"] == "running_flat"
    s = client.post("/api/control/stop", headers=h).json()
    assert s["bot"]["status"] == "stopped_flat"
    # Cambio válido -> versión nueva
    r = client.patch("/api/config", headers=h, json={"changes": {"riesgoPct": 0.5, "apal": 20}})
    assert r.status_code == 200
    assert r.json()["config"]["riesgoPct"] == 0.5 and r.json()["config"]["apal"] == 20 and r.json()["version"] == 2
    # Cambio inválido estructurado
    r = client.patch("/api/config", headers=h, json={"changes": {"apal": 51}})
    assert r.status_code == 422 and r.json()["error"]["field"] == "apal"
    # El capital no se cambia en caliente
    r = client.patch("/api/config", headers=h, json={"changes": {"capital": 300}})
    assert r.status_code == 409 and r.json()["error"]["code"] == "reset_required"
    # Restablecer cuenta con 300; se conserva el resto de config
    r = client.post("/api/control/reset-account", headers=h, json={"initial_capital": 300})
    assert r.status_code == 200
    assert r.json()["account"]["equity"] == 300 and r.json()["config"]["config"]["apal"] == 20
    assert r.json()["app"]["mode"] == "PAPER"
    assert len(client.get("/api/trades", headers=h).json()["trades"]) == 0
    assert any(x["event"] == "account.reset" for x in client.get("/api/logs", headers=h).json()["logs"])
    # Logout exige CSRF, invalida cookie y luego el login vuelve a entrar.
    assert client.post("/api/auth/logout", headers=h).status_code == 200
    assert client.get("/api/state").status_code == 401
    assert client.post("/api/auth/login", json={"password": "mal"}).status_code == 401
    r = client.post("/api/auth/login", json={"password": "PruebaSegura2026"})
    assert r.status_code == 200 and r.json()["csrf_token"]
    assert client.get("/api/state").status_code == 200


def test_close_all_without_position_is_idempotent(client, authed):
    r = client.post("/api/control/close-all", headers=authed)
    assert r.status_code == 200 and r.json()["position"] is None
    r = client.post("/api/control/close-all", headers=authed)
    assert r.status_code == 200 and r.json()["position"] is None


def test_market_locked_while_running(tmp_path):
    from smcdesk.api import create_app
    app = create_app(tmp_path, auto_market=False)
    with TestClient(app) as c:
        csrf = c.post("/api/auth/setup", json={"password": "PruebaSegura2026"}).json()["csrf_token"]
        h = {"X-CSRF-Token": csrf}
        assert c.patch("/api/config", headers=h, json={"changes": {"symbol": "ETHUSDT"}}).status_code == 200
        c.post("/api/control/start", headers=h)
        r = c.patch("/api/config", headers=h, json={"changes": {"symbol": "BTCUSDT"}})
        assert r.status_code == 422 and r.json()["error"]["code"] == "market_locked"
        # Otros parámetros sí se pueden guardar mientras está activo.
        r = c.patch("/api/config", headers=h, json={"changes": {"rr": 3.5}})
        assert r.status_code == 200 and r.json()["config"]["rr"] == 3.5


def test_account_mode_demo_default_and_real_blocked(client, authed):
    info = client.get("/api/mode", headers=authed).json()
    assert info["current"] == "demo" and info["modes"][0]["available"] is True and info["modes"][1]["available"] is False
    assert len(info["real_blockers"]) == 4 and all(not item["ready"] for item in info["real_blockers"])
    r = client.post("/api/mode", headers=authed, json={"mode": "real"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "real_not_ready"
    assert client.get("/api/state", headers=authed).json()["app"]["account_mode"] == "demo"
    r = client.post("/api/mode", headers=authed, json={"mode": "demo"})
    assert r.status_code == 200 and r.json()["app"]["account_mode"] == "demo"
    r = client.post("/api/mode", headers=authed, json={"mode": "otro"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_mode"
    assert client.post("/api/mode", json={"mode": "real"}).status_code == 403


def test_chart_endpoint_returns_public_futures_candles(client, authed, monkeypatch):
    from smcdesk import api as api_module
    sample = [{"time": 1700000000, "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.5, "volume": 12.0, "closed": True}]
    called = {}
    def fake_chart(symbol, interval, limit):
        called.update(symbol=symbol, interval=interval, limit=limit)
        return sample
    monkeypatch.setattr(api_module, "fetch_chart", fake_chart)
    r = client.get("/api/chart/candles?symbol=ETHUSDT&interval=1h&limit=50", headers=authed)
    assert r.status_code == 200
    data = r.json()
    assert data["symbol"] == "ETHUSDT" and data["interval"] == "1h" and data["candles"] == sample
    assert "Binance" in data["source"] and called == {"symbol": "ETHUSDT", "interval": "1h", "limit": 50}
    client.cookies.clear()
    assert client.get("/api/chart/candles").status_code == 401


def test_chart_provider_matches_active_position(client, authed, monkeypatch):
    from smcdesk import api as api_module
    sample = [{"time": 1700000000, "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.5, "volume": 12.0, "closed": True}]
    called = {}
    def fake_chart(symbol, interval, limit, provider=None):
        called.update(symbol=symbol, interval=interval, limit=limit, provider=provider)
        return sample
    monkeypatch.setattr(api_module, "fetch_chart", fake_chart)
    r = client.get("/api/chart/candles?symbol=BTCUSDT&interval=5m&limit=60&provider=okx", headers=authed)
    assert r.status_code == 200 and r.json()["provider"] == "okx" and called == {"symbol": "BTCUSDT", "interval": "5m", "limit": 60, "provider": "okx"}
    assert client.get("/api/chart/candles?symbol=BTCUSDT&provider=otro", headers=authed).status_code == 422


def test_market_fetch_chart_explicit_provider_overrides_auto(monkeypatch):
    from smcdesk import market
    sample = [{"time": 1700000000, "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.5, "volume": 12.0, "closed": True}]
    calls = []
    monkeypatch.setenv("SMC_CHART_PROVIDER", "binance")
    monkeypatch.setattr(market, "_chart_from_okx", lambda symbol, interval, limit, timeout: calls.append(("okx", symbol, interval, limit)) or sample)
    assert market.fetch_chart("BTCUSDT", "5m", 60, provider="okx") == sample
    assert calls == [("okx", "BTCUSDT", "5m", 60)]
    try:
        market.fetch_chart("BTCUSDT", "5m", 60, provider="otro")
    except market.MarketError:
        pass
    else:
        raise AssertionError("proveedor desconocido debe fallar")


def test_www_domain_redirects_to_apex_and_legacy_railway_host_is_gone(client):
    r = client.get("/api/health?origen=www", headers={"host": "www.desdibot.com"}, follow_redirects=False)
    assert r.status_code == 308 and r.headers["location"] == "https://desdibot.com/api/health?origen=www"
    apex = client.get("/api/health", headers={"host": "desdibot.com"}, follow_redirects=False)
    assert apex.status_code == 200 and apex.json()["ok"] is True
    legacy = client.get("/api/health", headers={"host": "desdibot-production.up.railway.app"}, follow_redirects=False)
    assert legacy.status_code == 410 and legacy.json()["error"]["code"] == "legacy_host_gone"


def test_password_minimum_allows_eight_characters_but_not_seven():
    from smcdesk import auth
    for valid in ("Abc12345", "Test2026*", "ClaveSegura2026"):
        auth.validate_password(valid, valid)
    for short in ("Abc1234", "Test26*"):
        try:
            auth.validate_password(short, short)
        except auth.PasswordError as exc:
            assert "8 caracteres" in str(exc)
        else:
            raise AssertionError("Una contraseña de menos de 8 caracteres debe rechazarse")
    try:
        auth.validate_password("sololetras", "sololetras")
    except auth.PasswordError as exc:
        assert "letra y un número" in str(exc)
    else:
        raise AssertionError("La contraseña debe seguir exigiendo letras y números")
