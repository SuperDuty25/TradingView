"""Laboratorio de backtesting de DesDiBot: reutiliza el motor original traducido, generalizado por temporalidad."""
from __future__ import annotations
import csv, sys
from pathlib import Path
from typing import Any
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backtest"))
sys.path.insert(0, str(ROOT / "app"))
import smc_backtest as sb
from smcdesk.config import DEFAULTS, validate_config
from smcdesk.strategy import Bar, aggregate, interval_ms

_ORIG_A = sb.a_4h
def _load_csv(path: str | Path) -> tuple[Any, ...]:
    rows = []
    with open(path, encoding="utf-8-sig", newline="") as fh:
        for x in csv.DictReader(fh):
            rows.append((int(x["time_ms"]), float(x["open"]), float(x["high"]), float(x["low"]), float(x["close"]), float(x["volume"])))
    t, o, h, l, c, v = zip(*rows)
    return (t, o, h, l, c)
_CACHE: dict[str, tuple[Any, ...]] = {}
def load(path: str | Path) -> tuple[Any, ...]:
    key = str(Path(path).resolve())
    if key not in _CACHE:
        _CACHE.clear()  # nube: conservar solo el dataset activo para no agotar memoria
        _CACHE[key] = _load_csv(path)
    return _CACHE[key]

def run(data, changes: dict[str, Any] | None = None, *, base: dict[str, Any] | None = None, since_ms: int = 0, until_ms: int = 1 << 62):
    """Ejecuta el motor original con la temporalidad indicada. Entra en apertura siguiente, cobra comisión/slippage."""
    cfg = dict(sb.DEF); cfg.update(DEFAULTS); cfg.update(base or {}); cfg.update(changes or {})
    validate_config({**DEFAULTS, **{k: cfg[k] for k in DEFAULTS if k in cfg}})
    if int(cfg.get("maxHoras", 48)) == 0: cfg["maxHoras"] = 1_000_000_000  # sin límite; el motor original necesita un entero positivo
    sb.H4_MS = interval_ms(cfg["htfTf"])
    def aggregate_from_arrays(t, o, h, l, c):
        bars = [Bar(t[i], o[i], h[i], l[i], c[i], 0.0) for i in range(len(t))]
        return aggregate(bars, sb.H4_MS)
    sb.a_4h = aggregate_from_arrays
    cfg["desde_ms"], cfg["hasta_ms"] = since_ms, until_ms
    trades, diag = sb.backtest(data, cfg)
    # OKX paga taker en el OCO TP a mercado (tpOrdPx=-1). El motor original solo aplica el
    # deslizamiento al SL/entrada/tiempo; añadimos aquí el mismo tick adverso al TP.
    _apply_tp_exit_slippage(trades, cfg)
    stats = sb.stats(trades, cfg["capital"])
    sig_in = sum(1 for s in [] )  # documental: las operaciones cerradas son trades
    return {"cfg": cfg, "trades": trades, "stats": stats, "diag": diag}


def _apply_tp_exit_slippage(trades, cfg):
    """Recalcula TP como salida a mercado: precio adverso y comisión sobre el nuevo nocional."""
    slip = float(cfg["slipTicks"]) * float(cfg["tick"]); com = float(cfg["comision"]) / 100.0
    if slip <= 0: return
    for tr in trades:
        if tr.get("motivo") != "TP": continue
        pnl_old, r_old = float(tr["pnl"]), float(tr["R"])
        if pnl_old == 0 or r_old == 0: continue
        risk_usd = pnl_old / r_old
        px = float(tr["sal"]) - slip * int(tr["dir"])
        qty, ent, direction = float(tr["qty"]), float(tr["ent"]), int(tr["dir"])
        pnl_new = (px - ent) * qty * direction - (ent + px) * qty * com
        tr["sal"] = px; tr["pnl"] = pnl_new; tr["R"] = pnl_new / risk_usd


def summary(res, days: float) -> dict[str, Any]:
    s = res["stats"]; n = s.get("n", 0)
    return {"n": n, "per_week": round(n / days * 7, 2) if days > 0 else 0, **{k: round(s[k], 3) for k in ("aciertos", "pf", "netoPct", "ddMax", "mediaR", "tStat") if k in s and isinstance(s[k], (int, float))}}