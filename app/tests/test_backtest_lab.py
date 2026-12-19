from __future__ import annotations
import pytest

def test_backtest_datasets_and_read_only_run(client, authed):
    r = client.get("/api/backtest/datasets", headers=authed)
    assert r.status_code == 200
    ds = r.json()["datasets"]; assert any(d["id"] == "BTCUSDT-5m" for d in ds) and any(d["id"] == "BTCUSDT-1m" for d in ds)
    assert client.post("/api/backtest/run", json={"dataset": "BTCUSDT-15m"}).status_code == 403
    r = client.post("/api/backtest/run", headers=authed, json={"dataset": "BTCUSDT-15m", "from": "2024-01-01", "to": "2024-12-31", "changes": {}})
    assert r.status_code == 200, r.text
    out = r.json(); assert out["stats"]["n"] == 3 and out["stats"]["netoPct"] < 0 and len(out["trades"]) == 3
    assert out["dataset"]["timeframe"] == "15m" and out["notice"]
    assert all("pnl" in t and "entry_time" in t for t in out["trades"])

def test_backtest_rejects_bad_dataset_range_and_low_tf_pair(client, authed):
    assert client.post("/api/backtest/run", headers=authed, json={"dataset": "NO-EXISTE"}).status_code == 422
    r = client.post("/api/backtest/run", headers=authed, json={"dataset": "BTCUSDT-5m", "from": "2024-01-01", "to": "2024-01-01"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "backtest_range_short"
    r = client.post("/api/backtest/run", headers=authed, json={"dataset": "BTCUSDT-5m", "from": "2026-01-01", "to": "2026-01-31", "changes": {"htfTf": "5m"}})
    assert r.status_code == 422