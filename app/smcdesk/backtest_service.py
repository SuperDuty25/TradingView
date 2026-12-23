"""Servicio de backtesting SMC para la interfaz de DesDiBot. Solo lectura histórica; no toca el bot armado."""
from __future__ import annotations
from datetime import datetime, timezone, timedelta
import math, re, threading
from pathlib import Path
from typing import Any
from .config import DEFAULTS, validate_config
from .service import ServiceError

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "backtest" / "data"
_NAME = re.compile(r"^(BTCUSDT|ETHUSDT)-(1m|5m|15m)$")
_LOCK = threading.Lock()
_META: dict[str, Any] = {}


def _load_lab():
    # Import perezoso: el motor histórico vive en tools y se comparte con la CLI del laboratorio.
    from tools.backtest_lab import load, run
    return load, run


def datasets() -> list[dict[str, Any]]:
    out = []
    for path in sorted(DATA.glob("*.csv")):
        m = _NAME.match(path.stem)
        if not m: continue
        if path.stem not in _META:
            # Leer solo la primera y última fila para el rango; no cargar cientos de miles de velas al listar.
            with path.open(encoding="utf-8-sig") as fh:
                header = fh.readline(); first = fh.readline()
                last = last_line = ""
                for last_line in fh: pass
            def tms(line): return int(line.split(",", 1)[0])
            rows = sum(1 for _ in path.open(encoding="utf-8-sig")) - 1
            _META[path.stem] = {"id": path.stem, "symbol": m.group(1), "timeframe": m.group(2), "rows": rows, "start_ms": tms(first), "end_ms": tms(last_line or first)}
        item = dict(_META[path.stem]); item.update({"label": f"{item['symbol']} · {item['timeframe']} · {item['rows']:,} velas".replace(",", "."), "source": "Binance spot histórico (proxy de investigación)", "start": datetime.fromtimestamp(item["start_ms"]/1000, timezone.utc).date().isoformat(), "end": datetime.fromtimestamp(item["end_ms"]/1000, timezone.utc).date().isoformat()})
        out.append(item)
    order = {"1m": 0, "5m": 1, "15m": 2}
    return sorted(out, key=lambda d: (d["symbol"], order.get(d["timeframe"], 9)))


def _day_ms(value: str, *, end: bool = False) -> int:
    try: dt = datetime.fromisoformat(value).replace(tzinfo=timezone.utc)
    except Exception: raise ServiceError("Fecha inválida. Usa formato AAAA-MM-DD.", 422, "invalid_backtest_date")
    if end: dt += timedelta(days=1)
    return int(dt.timestamp() * 1000)


def _json_safe(obj: Any) -> Any:
    if isinstance(obj, float) and (math.isnan(obj) or math.isinf(obj)): return None
    if isinstance(obj, dict): return {k: _json_safe(v) for k, v in obj.items()}
    if isinstance(obj, list): return [_json_safe(v) for v in obj]
    return obj


def run_backtest(payload: dict[str, Any]) -> dict[str, Any]:
    dataset_id = str(payload.get("dataset") or "")
    metas = {d["id"]: d for d in datasets()}
    if dataset_id not in metas: raise ServiceError("Dataset no disponible. Descarga o elige otro dataset histórico.", 422, "backtest_dataset_missing")
    meta = metas[dataset_id]; path = DATA / (dataset_id + ".csv")
    changes = payload.get("changes") or {}
    if not isinstance(changes, dict): raise ServiceError("Los parámetros deben ser un objeto.", 422, "invalid_backtest_params")
    # Solo parámetros conocidos. El símbolo y la temporalidad de señal los fija el dataset elegido.
    allowed = set(DEFAULTS) - {"chartTf", "symbol"}; clean = {k: v for k, v in changes.items() if k in allowed}
    clean.update({"chartTf": meta["timeframe"], "symbol": meta["symbol"]})
    if not _LOCK.acquire(blocking=False): raise ServiceError("Ya hay un backtest en ejecución. Espera a que termine.", 409, "backtest_busy")
    try:
        load, run = _load_lab(); data = load(path); first, last = data[0][0], data[0][-1]
        desde = _day_ms(str(payload["from"])) if payload.get("from") else first
        hasta = _day_ms(str(payload["to"]), end=True) if payload.get("to") else last + 1
        desde = max(desde, first); hasta = min(hasta, last + 1)
        if hasta - desde < 2 * 86400000: raise ServiceError("El rango debe abarcar al menos dos días dentro del dataset.", 422, "backtest_range_short")
        result = run(data, clean, since_ms=desde, until_ms=hasta)
        # El laboratorio completa los campos que no están en su formulario con
        # los valores con los que realmente ejecuta. Devolver solo `clean`
        # haría creer que una migración posterior usa esos mismos parámetros
        # cuando en realidad algunos habían quedado en el baseline del motor.
        effective = validate_config({key: result["cfg"][key] for key in DEFAULTS})
        stats = dict(result["stats"]); n = stats.get("n", 0); days = (hasta - desde) / 86400000
        if n == 0:
            return {"dataset": meta, "from": datetime.fromtimestamp(desde/1000, timezone.utc).date().isoformat(), "to": datetime.fromtimestamp((hasta-1)/1000, timezone.utc).date().isoformat(), "params": effective, "stats": {"n": 0}, "per_week": 0.0, "trades": [], "notice": "Sin operaciones en este rango con estos parámetros. Cambia temporalidades, filtros o fechas."}
        stats["per_week"] = round(n / days * 7, 2); stats["netoPct"] = round(stats["netoPct"], 2); stats["ddMax"] = round(stats["ddMax"], 2); stats["aciertos"] = round(stats["aciertos"], 1); stats["mediaR"] = round(stats["mediaR"], 3); stats["eeR"] = round(stats["eeR"], 4); stats["tStat"] = round(stats["tStat"], 2); stats["pf"] = round(stats["pf"], 2) if stats.get("pf") is not None else None
        out_trades = []
        for tr in result["trades"][-100:]:
            x = dict(tr); x["entry_time"] = datetime.fromtimestamp(x.pop("t_ent")/1000, timezone.utc).isoformat(); x["exit_time"] = datetime.fromtimestamp(x.pop("t_sal")/1000, timezone.utc).isoformat(); x["side_label"] = "LARGO" if x["dir"] > 0 else "CORTO"; x["pnl"] = round(x["pnl"], 2); x["R"] = round(x["R"], 3); out_trades.append(x)
        return _json_safe({"dataset": meta, "from": datetime.fromtimestamp(desde/1000, timezone.utc).date().isoformat(), "to": datetime.fromtimestamp((hasta-1)/1000, timezone.utc).date().isoformat(), "params": effective, "stats": stats, "trades": out_trades, "trades_total": n, "notice": "Backtest sobre velas históricas spot de Binance como proxy; no equivale a OKX SWAP ni garantiza resultados futuros. Costes aplicados: tarifa taker 0,05 % por lado (OKX Demo verificada), tick 0,1 USDT y 1 tick adverso por lado en entrada y salidas a mercado, incluido el TP del OCO. El spread real varía y el funding no está incluido."})
    except ServiceError: raise
    except Exception as exc:
        msg = str(exc)
        if hasattr(exc, "field") or type(exc).__name__ == "ConfigError": raise ServiceError(f"Parámetro inválido: {msg}", 422, "invalid_backtest_params")
        raise ServiceError(f"No se pudo completar el backtest: {type(exc).__name__}: {msg[:180]}", 500, "backtest_failed")
    finally:
        _LOCK.release()
