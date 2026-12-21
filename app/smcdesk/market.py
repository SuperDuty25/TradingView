"""Datos públicos de Binance USDⓈ-M. Solo lectura; no hay claves ni órdenes."""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from .config import INTERVALS
from .strategy import Bar

REST_BASE = os.environ.get("SMC_BINANCE_REST", "https://fapi.binance.com").rstrip("/")
WS_BASE = os.environ.get("SMC_BINANCE_WS", "wss://fstream.binance.com/ws").rstrip("/")


class MarketError(RuntimeError):
    pass


def stream_url(symbol: str, interval: str) -> str:
    return f"{WS_BASE}/{symbol.lower()}@kline_{interval}"


def fetch_klines(symbol: str, interval: str, limit: int = 1500, timeout: int = 15, *, base_url: str | None = None) -> list[Bar]:
    """Descarga velas públicas del perpetuo y devuelve solo las cerradas."""
    query = urllib.parse.urlencode({"symbol": symbol, "interval": interval, "limit": limit})
    url = f"{(base_url or REST_BASE).rstrip('/')}/fapi/v1/klines?{query}"
    req = urllib.request.Request(url, headers={"User-Agent": "DesDiBot/0.2 (paper-local)"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            if response.status != 200:
                raise MarketError(f"Binance respondió HTTP {response.status}")
            raw = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise MarketError(f"No se pudo consultar Binance: {type(exc).__name__}: {exc}") from exc
    if not isinstance(raw, list) or len(raw) < 10:
        raise MarketError("Binance devolvió un historial inesperado o vacío.")
    bars: list[Bar] = []
    for row in raw[:-1]:  # la última vela de /klines es la vela en formación
        try:
            bars.append(Bar(int(row[0]), float(row[1]), float(row[2]), float(row[3]), float(row[4]), float(row[5])))
        except (ValueError, TypeError, IndexError) as exc:
            raise MarketError("Vela de Binance mal formada.") from exc
    bars.sort(key=lambda b: b.t)
    dedup: list[Bar] = []
    for b in bars:
        if not dedup or b.t > dedup[-1].t:
            dedup.append(b)
    return dedup


def fetch_recent(symbol: str, interval: str, limit: int = 6, timeout: int = 10, *, base_url: str | None = None) -> list[dict[str, Any]]:
    """Últimas velas incluyendo la vela en formación, en el formato kline interno.

    La penúltima y anteriores se marcan cerradas; la última se devuelve ``x=False``.
    El servicio ignora las que ya procesó, así que se puede sondear cada 2 s sin
    duplicar señales.
    """
    query = urllib.parse.urlencode({"symbol": symbol, "interval": interval, "limit": max(2, limit)})
    url = f"{(base_url or REST_BASE).rstrip('/')}/fapi/v1/klines?{query}"
    req = urllib.request.Request(url, headers={"User-Agent": "DesDiBot/0.2 (paper-local)"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            raw = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise MarketError(f"No se pudo consultar Binance: {type(exc).__name__}: {exc}") from exc
    if not isinstance(raw, list) or not raw:
        raise MarketError("Binance no devolvió velas recientes.")
    out: list[dict[str, Any]] = []
    last_index = len(raw) - 1
    for idx, row in enumerate(raw):
        try:
            out.append({
                "s": symbol, "i": interval, "t": int(row[0]), "o": row[1], "h": row[2], "l": row[3],
                "c": row[4], "v": row[5], "x": idx < last_index,
            })
        except (ValueError, TypeError, IndexError) as exc:
            raise MarketError("Vela reciente de Binance mal formada.") from exc
    return out



_CHART_SOURCE = {"label": "Binance USDⓈ-M · futuros perpetuos"}


def chart_source_label() -> str:
    return _CHART_SOURCE["label"]


def _chart_from_binance(symbol: str, interval: str, limit: int, timeout: int) -> list[dict[str, Any]]:
    query = urllib.parse.urlencode({"symbol": symbol, "interval": interval, "limit": limit})
    url = f"{REST_BASE}/fapi/v1/klines?{query}"
    req = urllib.request.Request(url, headers={"User-Agent": "DesDiBot/0.2 (paper-local-chart)"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            raw = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise MarketError(f"Binance: {type(exc).__name__}: {exc}") from exc
    if not isinstance(raw, list) or not raw:
        raise MarketError("Binance no devolvió velas para el gráfico.")
    candles: list[dict[str, Any]] = []
    last_index = len(raw) - 1
    for idx, row in enumerate(raw):
        try:
            candles.append({"time": int(row[0]) // 1000, "open": float(row[1]), "high": float(row[2]), "low": float(row[3]), "close": float(row[4]), "volume": float(row[5]), "closed": idx < last_index})
        except (ValueError, TypeError, IndexError) as exc:
            raise MarketError("Vela del gráfico mal formada.") from exc
    _CHART_SOURCE["label"] = "Binance USDⓈ-M · futuros perpetuos"
    return candles


def _chart_from_okx(symbol: str, interval: str, limit: int, timeout: int) -> list[dict[str, Any]]:
    """Velas públicas SWAP USDT de OKX. Funciona desde regiones donde Binance devuelve HTTP 451."""
    from .okx import okx_bar, okx_inst_id
    params = urllib.parse.urlencode({"instId": okx_inst_id(symbol), "bar": okx_bar(interval), "limit": min(300, max(2, limit))})
    url = "https://www.okx.com/api/v5/market/candles?" + params
    req = urllib.request.Request(url, headers={"User-Agent": "DesDiBot/0.9 (public-chart)", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            raw = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise MarketError(f"OKX: {type(exc).__name__}: {exc}") from exc
    if str(raw.get("code")) != "0": raise MarketError(f"OKX rechazó velas públicas: {raw.get('msg') or raw.get('code')}")
    rows = raw.get("data") or []
    if not isinstance(rows, list) or not rows: raise MarketError("OKX no devolvió velas para el gráfico.")
    candles = []
    for row in sorted(rows, key=lambda x: int(x[0])):
        try:
            candles.append({"time": int(row[0]) // 1000, "open": float(row[1]), "high": float(row[2]), "low": float(row[3]), "close": float(row[4]), "volume": float(row[6] if len(row) > 6 and row[6] not in (None, "") else row[5]), "closed": str(row[8]) == "1"})
        except (ValueError, TypeError, IndexError) as exc:
            raise MarketError("Vela OKX del gráfico mal formada.") from exc
    _CHART_SOURCE["label"] = "OKX SWAP · USDT lineal · velas públicas"
    return candles


def fetch_chart(symbol: str, interval: str, limit: int = 500, timeout: int = 10, provider: str | None = None) -> list[dict[str, Any]]:
    """Velas OHLCV para el gráfico. `provider` explícito alinea los niveles de una posición abierta."""
    if symbol not in ("BTCUSDT", "ETHUSDT"): raise MarketError("Símbolo de gráfico no admitido.")
    if interval not in ("1m", "5m", "15m", "1h", "4h", "1d") or interval not in INTERVALS: raise MarketError("Intervalo de gráfico no admitido.")
    limit = max(50, min(int(limit), 1000)); provider = (provider if provider is not None else os.environ.get("SMC_CHART_PROVIDER", "auto")).strip().lower()
    if provider not in ("okx", "binance", "auto"): raise MarketError("Proveedor de gráfico no admitido.")
    if provider == "okx": return _chart_from_okx(symbol, interval, limit, timeout)
    if provider == "binance":
        try: return _chart_from_binance(symbol, interval, limit, timeout)
        except MarketError as exc: raise MarketError(f"No se pudo cargar el gráfico desde Binance: {exc}") from exc
    errors = []
    try: return _chart_from_binance(symbol, interval, limit, timeout)
    except MarketError as exc: errors.append(str(exc))
    try: return _chart_from_okx(symbol, interval, limit, timeout)
    except MarketError as exc: errors.append(str(exc))
    raise MarketError("No se pudo cargar el gráfico desde Binance ni OKX: " + " | ".join(errors))


# --------------------------------------------------- feed público del motor paper
_PAPER_FEED = {"source": "binance", "label": "Binance USDⓈ-M · futuros perpetuos", "retry_after": 0.0}
_PAPER_LABELS = {"binance": "Binance USDⓈ-M · futuros perpetuos", "okx": "OKX SWAP · velas públicas"}


def paper_feed_label() -> str:
    """Nombre del proveedor público que alimentó por última vez el motor paper."""
    return str(_PAPER_FEED.get("label") or _PAPER_LABELS["binance"])


def _paper_provider_order() -> list[str]:
    mode = (os.environ.get("SMC_PAPER_FEED_PROVIDER") or os.environ.get("SMC_CHART_PROVIDER") or "auto").strip().lower()
    if mode == "okx": return ["okx"]
    if mode == "binance": return ["binance"]
    # Tras un fallo de geobloqueo, no insistir a Binance cada 2 s; reintentarlo cada 5 min.
    return ["okx", "binance"] if float(_PAPER_FEED.get("retry_after") or 0) > time.time() else ["binance", "okx"]


def fetch_paper_klines(symbol: str, interval: str, limit: int = 1500, timeout: int = 15) -> list[Bar]:
    """Historial del motor paper; usa el proveedor configurado y cae a OKX si Binance falla."""
    errors: list[str] = []
    for provider in _paper_provider_order():
        try:
            if provider == "okx":
                candles = _chart_from_okx(symbol, interval, min(int(limit), 300), timeout)
                bars = [Bar(int(c["time"]) * 1000, float(c["open"]), float(c["high"]), float(c["low"]), float(c["close"]), float(c.get("volume") or 0)) for c in candles if c.get("closed")]
                if not bars: raise MarketError("OKX no devolvió velas cerradas para el motor paper.")
                result = bars
            else:
                result = fetch_klines(symbol, interval, limit, timeout)
            _PAPER_FEED.update(source=provider, label=_PAPER_LABELS[provider])
            if provider == "binance": _PAPER_FEED["retry_after"] = 0.0
            return result
        except MarketError as exc:
            errors.append(f"{provider}: {exc}")
            if provider == "binance": _PAPER_FEED["retry_after"] = time.time() + 300.0
    raise MarketError("No se pudo cargar el feed público. " + " | ".join(errors))


def fetch_paper_recent(symbol: str, interval: str, limit: int = 6, timeout: int = 10) -> list[dict[str, Any]]:
    """Velas recientes del motor paper, con el mismo fallback público Binance → OKX."""
    errors: list[str] = []
    for provider in _paper_provider_order():
        try:
            if provider == "okx":
                candles = _chart_from_okx(symbol, interval, max(2, min(int(limit), 300)), timeout)
                if not candles: raise MarketError("OKX no devolvió velas recientes para el motor paper.")
                result = [{"s": symbol, "i": interval, "t": int(c["time"]) * 1000, "o": str(c["open"]), "h": str(c["high"]), "l": str(c["low"]), "c": str(c["close"]), "v": str(c.get("volume") or 0), "x": bool(c.get("closed"))} for c in candles]
            else:
                result = fetch_recent(symbol, interval, limit, timeout)
            _PAPER_FEED.update(source=provider, label=_PAPER_LABELS[provider])
            if provider == "binance": _PAPER_FEED["retry_after"] = 0.0
            return result
        except MarketError as exc:
            errors.append(f"{provider}: {exc}")
            if provider == "binance": _PAPER_FEED["retry_after"] = time.time() + 300.0
    raise MarketError("No se pudo actualizar el feed público. " + " | ".join(errors))
