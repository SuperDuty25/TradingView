from __future__ import annotations

import pytest

from smcdesk.service import TradingService
from smcdesk.storage import Storage


def reset_feed(monkeypatch):
    from smcdesk import market
    monkeypatch.setattr(market, "_PAPER_FEED", {"source": "binance", "label": "Binance USDⓈ-M · futuros perpetuos", "retry_after": 0.0})
    return market


def test_paper_feed_falls_back_to_okx_and_remembers_geo_block(monkeypatch):
    market = reset_feed(monkeypatch)
    monkeypatch.delenv("SMC_PAPER_FEED_PROVIDER", raising=False)
    monkeypatch.setenv("SMC_CHART_PROVIDER", "auto")
    calls = []
    def binance_fails(*a, **k):
        calls.append("binance"); raise market.MarketError("No se pudo consultar Binance: HTTP Error 451")
    sample = [{"time": 1700000000, "open": 1.0, "high": 2.0, "low": .5, "close": 1.5, "volume": 10.0, "closed": True},
              {"time": 1700000300, "open": 1.5, "high": 2.2, "low": 1.2, "close": 2.0, "volume": 12.0, "closed": True},
              {"time": 1700000600, "open": 2.0, "high": 2.5, "low": 1.8, "close": 2.2, "volume": 5.0, "closed": False}]
    def okx_chart(symbol, interval, limit, timeout):
        calls.append(("okx", symbol, interval, limit)); return sample
    monkeypatch.setattr(market, "fetch_klines", binance_fails)
    monkeypatch.setattr(market, "_chart_from_okx", okx_chart)
    bars = market.fetch_paper_klines("BTCUSDT", "5m", 1500)
    assert [(b.t, b.c) for b in bars] == [(1700000000000, 1.5), (1700000300000, 2.0)]
    assert market.paper_feed_label() == "OKX SWAP · velas públicas" and calls.count("binance") == 1
    # El siguiente poll usa OKX directamente durante la ventana de enfriamiento.
    market.fetch_paper_klines("BTCUSDT", "5m", 1500)
    assert calls.count("binance") == 1 and sum(1 for c in calls if isinstance(c, tuple) and c[0] == "okx") == 2
    recent = market.fetch_paper_recent("BTCUSDT", "5m", 6)
    assert len(recent) == 3 and recent[-1]["x"] is False and recent[0]["t"] == 1700000000000
    assert calls.count("binance") == 1


def test_configured_okx_provider_skips_blocked_binance_entirely(monkeypatch):
    market = reset_feed(monkeypatch)
    monkeypatch.delenv("SMC_PAPER_FEED_PROVIDER", raising=False); monkeypatch.setenv("SMC_CHART_PROVIDER", "okx")
    calls = []
    def binance_unexpected(*a, **k):
        calls.append("binance"); raise AssertionError("no debe consultar Binance cuando el proveedor configurado es OKX")
    monkeypatch.setattr(market, "fetch_klines", binance_unexpected); monkeypatch.setattr(market, "fetch_recent", binance_unexpected)
    monkeypatch.setattr(market, "_chart_from_okx", lambda symbol, interval, limit, timeout: [{"time": 1700000000, "open": 1.0, "high": 2.0, "low": .5, "close": 1.5, "volume": 10.0, "closed": True},
                                                                                                         {"time": 1700000300, "open": 1.5, "high": 2.1, "low": 1.4, "close": 2.0, "volume": 8.0, "closed": False}])
    assert len(market.fetch_paper_klines("BTCUSDT", "5m", 1500)) == 1
    assert [x["x"] for x in market.fetch_paper_recent("BTCUSDT", "5m", 6)] == [True, False]
    assert calls == [] and market.paper_feed_label().startswith("OKX")


def test_market_error_is_logged_once_per_incident(tmp_path):
    svc = TradingService(Storage(tmp_path / "paper.sqlite3"), auto_market=False)
    svc._note_market_error("MarketError: Binance HTTP Error 451")
    svc._note_market_error("MarketError: Binance HTTP Error 451")
    svc._note_market_error("MarketError: Binance HTTP Error 451")
    errors = [x for x in svc.store.logs(30) if x["event"] == "market.error"]
    assert len(errors) == 1 and "una sola vez" in errors[0]["message"]
    svc._note_market_error("MarketError: otro error distinto")
    assert len([x for x in svc.store.logs(30) if x["event"] == "market.error"]) == 2
    svc._last_market_error = ""  # simula una reconexión; si vuelve el incidente se registra una vez nueva
    svc._note_market_error("MarketError: Binance HTTP Error 451")
    assert len([x for x in svc.store.logs(30) if x["event"] == "market.error"]) == 3


def test_create_app_wires_the_resilient_public_feed(app):
    from smcdesk.market import fetch_paper_klines, fetch_paper_recent
    assert app.state.service._fetch is fetch_paper_klines and app.state.service._fetch_recent is fetch_paper_recent
