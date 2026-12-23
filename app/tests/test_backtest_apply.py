from __future__ import annotations

from smcdesk.config import DEFAULTS


def test_backtest_apply_migrates_the_full_effective_config(app, client, authed):
    run = client.post(
        "/api/backtest/run",
        headers=authed,
        json={
            "dataset": "BTCUSDT-15m",
            "from": "2024-01-01",
            "to": "2024-12-31",
            "changes": {"rr": 4.5, "htfLen": 6, "usarBE": False, "usarKZ": False, "capital": 1000, "tick": 0.01},
        },
    )
    assert run.status_code == 200, run.text
    tested = run.json()["params"]
    # El laboratorio devuelve la foto completa que ejecutó, no solo el subconjunto
    # que su formulario envía en `changes`. Esto es lo que permite migrar sin
    # reconstruir ni inventar campos fijados por el motor.
    assert set(tested) == set(DEFAULTS)
    assert tested["rr"] == 4.5 and tested["htfLen"] == 6 and tested["capital"] == 1000.0
    assert tested["tick"] == 0.01
    # Los campos fijos del laboratorio también viajan con el resultado.
    assert tested["usarBE"] is False and tested["usarKZ"] is False
    assert tested["chartTf"] == "15m" and tested["symbol"] == "BTCUSDT"

    # Guardar parámetros es una mutación autenticada y protegida por CSRF.
    assert client.post("/api/backtest/apply", json={"params": tested}).status_code == 403
    applied = client.post("/api/backtest/apply", headers=authed, json={"params": tested})
    assert applied.status_code == 200, applied.text
    body = applied.json()
    assert body["applied"] is True and body["version"] == 2
    assert "rr" in body["changed_keys"] and "tick" in body["changed_keys"]
    assert body["capital_not_copied"] is True
    # El capital inicial del backtest solo siembra la simulación. No se copia al
    # capital paper ni sustituye el saldo real que usan OKX y Binance para sizing.
    for key, value in tested.items():
        if key != "capital":
            assert body["config"][key] == value, key
    assert body["config"]["capital"] == DEFAULTS["capital"] == 200.0

    info = app.state.store.config_info(2)
    assert info["note"] == "Migración desde backtest"
    logs = client.get("/api/logs?limit=30", headers=authed).json()["logs"]
    applied_log = next(row for row in logs if row["event"] == "config.updated" and "backtest" in row["message"].lower())
    assert applied_log["data"]["source"] == "backtest" and applied_log["data"]["version"] == 2
    state = client.get("/api/state", headers=authed).json()
    assert state["config"]["config"] == body["config"] and state["config"]["version"] == 2

    # Aplicar dos veces es idempotente y no crea versiones vacías.
    again = client.post("/api/backtest/apply", headers=authed, json={"params": tested})
    assert again.status_code == 200
    assert again.json()["applied"] is False and again.json()["version"] == 2
    assert again.json()["changed_keys"] == []


def test_backtest_apply_rejects_incomplete_or_invalid_params(client, authed):
    r = client.post("/api/backtest/apply", headers=authed, json={"params": {"rr": 4.0}})
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_backtest_params"
    r = client.post("/api/backtest/apply", headers=authed, json={"params": {**DEFAULTS, "apal": 0}})
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_backtest_params"
    r = client.post("/api/backtest/apply", headers=authed, json={"params": {**DEFAULTS, "chartTf": "4h", "htfTf": "4h"}})
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_backtest_params"
    assert client.get("/api/config", headers=authed).json()["version"] == 1


def test_backtest_apply_blocks_market_change_while_real_executor_is_armed(app, client, authed):
    app.state.okx_live.enabled = True
    try:
        proposed = {**DEFAULTS, "symbol": "ETHUSDT", "rr": 4.0}
        r = client.post("/api/backtest/apply", headers=authed, json={"params": proposed})
        assert r.status_code == 409 and r.json()["error"]["code"] == "testnet_market_locked"
        assert "OKX - Cuenta Real" in r.json()["error"]["message"]
        assert client.get("/api/config", headers=authed).json()["config"]["symbol"] == "BTCUSDT"

        # El mismo bloqueo debe proteger también a las rutas reales del editor.
        r = client.patch("/api/config", headers=authed, json={"changes": {"symbol": "ETHUSDT"}})
        assert r.status_code == 409 and r.json()["error"]["code"] == "testnet_market_locked"

        # Un cambio de riesgo/estrategia sin cambiar mercado sigue disponible.
        r = client.post("/api/backtest/apply", headers=authed, json={"params": {**DEFAULTS, "rr": 4.0}})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["applied"] is True and body["config"]["rr"] == 4.0
        assert body["active_accounts"] == ["OKX - Cuenta Real"]
    finally:
        app.state.okx_live.enabled = False
