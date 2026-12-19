"""Replay del motor SMC original sobre velas cerradas.

Es una adaptación del motor de `backtest/smc_backtest.py` para evaluar la
última vela cerrada de un histórico. No calcula el PnL ni tamaños: eso vive en
el paper broker. Se conserva la lógica de estructura, liquidez, OB, FVG,
screening y construcción de SL/TP del baseline. Las diferencias deliberadas
del MVP están documentadas en app/README.md.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from .config import INTERVALS


@dataclass(frozen=True)
class Bar:
    t: int
    o: float
    h: float
    l: float
    c: float
    v: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {"t": self.t, "o": self.o, "h": self.h, "l": self.l, "c": self.c, "v": self.v}


def bar_from_dict(raw: dict[str, Any]) -> Bar:
    return Bar(int(raw["t"]), float(raw["o"]), float(raw["h"]), float(raw["l"]), float(raw["c"]), float(raw.get("v", 0.0)))


def interval_ms(tf: str) -> int:
    return INTERVALS[tf] * 1000


def aggregate(bars: list[Bar], step_ms: int) -> tuple[list[int], list[float], list[float], list[float], list[float]]:
    """Agrupa velas cerradas por bloques alineados con la época UTC."""
    T: list[int] = []
    O: list[float] = []
    H: list[float] = []
    L: list[float] = []
    C: list[float] = []
    for b in bars:
        k = b.t - b.t % step_ms
        if not T or T[-1] != k:
            T.append(k)
            O.append(b.o)
            H.append(b.h)
            L.append(b.l)
            C.append(b.c)
        else:
            H[-1] = max(H[-1], b.h)
            L[-1] = min(L[-1], b.l)
            C[-1] = b.c
    return T, O, H, L, C


def atr14(h: list[float], l: list[float], c: list[float], n: int = 14) -> list[float | None]:
    out: list[float | None] = [None] * len(c)
    acc = 0.0
    prev: float | None = None
    for i in range(len(c)):
        tr = h[i] - l[i] if i == 0 else max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1]))
        if i < n - 1:
            acc += tr
        elif i == n - 1:
            acc += tr
            prev = acc / n
            out[i] = prev
        else:
            assert prev is not None
            prev = (prev * (n - 1) + tr) / n
            out[i] = prev
    return out


def pivotes(src: list[float], length: int, high: bool) -> list[float | None]:
    n = len(src)
    out: list[float | None] = [None] * n
    for i in range(2 * length, n):
        cidx = i - length
        value = src[cidx]
        ok = True
        for k in range(1, length + 1):
            left, right = src[cidx - k], src[cidx + k]
            if high:
                if left >= value or right > value:
                    ok = False
                    break
            elif left <= value or right < value:
                ok = False
                break
        if ok:
            out[i] = value
    return out


class SMC:
    """Motor de estructura/liquidez/Order Blocks fiel al Python original."""

    def __init__(self, t: list[int], o: list[float], h: list[float], l: list[float], c: list[float], length: int, need_sweep: bool, need_fvg: bool, max_scan: int, tol: float):
        self.t, self.o, self.h, self.l, self.c = t, o, h, l, c
        self.L, self.needSweep, self.needFvg, self.maxScan, self.tol = length, need_sweep, need_fvg, max_scan, tol
        self.atr = atr14(h, l, c)
        self.ph = pivotes(h, length, True)
        self.pl = pivotes(l, length, False)
        self.trend = 0
        self.swHi: float | None = None
        self.swHiIdx: int | None = None
        self.swHiOn = False
        self.swLo: float | None = None
        self.swLoIdx: int | None = None
        self.swLoOn = False
        self.bslIdx: int | None = None
        self.sslIdx: int | None = None
        self.trTop: float | None = None
        self.trBot: float | None = None
        self.hP: list[float] = []
        self.hI: list[int] = []
        self.lP: list[float] = []
        self.lI: list[int] = []
        self.bulls: list[list[Any]] = []
        self.bears: list[list[Any]] = []

    def step(self, i: int) -> tuple[int, float | None]:
        o, h, l, c, t = self.o, self.h, self.l, self.c, self.t
        atr = self.atr[i]
        evt = 0

        for k in range(len(self.hP) - 1, -1, -1):
            if h[i] > self.hP[k]:
                self.bslIdx = i
                del self.hP[k]
                del self.hI[k]
        for k in range(len(self.lP) - 1, -1, -1):
            if l[i] < self.lP[k]:
                self.sslIdx = i
                del self.lP[k]
                del self.lI[k]

        ph, pl = self.ph[i], self.pl[i]
        if ph is not None:
            self.hP.append(ph)
            self.hI.append(i - self.L)
            if len(self.hP) > 40:
                self.hP.pop(0)
                self.hI.pop(0)
            self.swHi, self.swHiIdx, self.swHiOn, self.trTop = ph, i - self.L, True, ph
        if pl is not None:
            self.lP.append(pl)
            self.lI.append(i - self.L)
            if len(self.lP) > 40:
                self.lP.pop(0)
                self.lI.pop(0)
            self.swLo, self.swLoIdx, self.swLoOn, self.trBot = pl, i - self.L, True, pl

        self.trTop = h[i] if self.trTop is None else max(self.trTop, h[i])
        self.trBot = l[i] if self.trBot is None else min(self.trBot, l[i])
        self.bulls = [z for z in self.bulls if not c[i] < z[1]]
        self.bears = [z for z in self.bears if not c[i] > z[0]]

        if self.swHiOn and self.swHi is not None and self.swHiIdx is not None and c[i] > self.swHi:
            evt = 2 if self.trend < 0 else 1
            self.trend = 1
            self.swHiOn = False
            span = min(i - self.swHiIdx, self.maxScan)
            cT = cB = None
            cOff: int | None = None
            for off in range(1, span + 1):
                j = i - off
                if c[j] < o[j] and (cB is None or l[j] < cB):
                    cB, cT, cOff = l[j], h[j], off
            if cOff is not None:
                fvgOk = any(l[i - jj] > h[i - jj - 2] for jj in range(0, cOff - 1))
                sweepOk = self.sslIdx is not None and self.sslIdx >= self.swHiIdx
                if (not self.needFvg or fvgOk) and (not self.needSweep or sweepOk):
                    self.bulls.insert(0, [cT, cB, t[i - cOff]])
                    if len(self.bulls) > 10:
                        self.bulls.pop()

        if self.swLoOn and self.swLo is not None and self.swLoIdx is not None and c[i] < self.swLo:
            evt = -2 if self.trend > 0 else -1
            self.trend = -1
            self.swLoOn = False
            span = min(i - self.swLoIdx, self.maxScan)
            cT = cB = None
            cOff = None
            for off in range(1, span + 1):
                j = i - off
                if c[j] > o[j] and (cT is None or h[j] > cT):
                    cT, cB, cOff = h[j], l[j], off
            if cOff is not None:
                fvgOk = any(h[i - jj] < l[i - jj - 2] for jj in range(0, cOff - 1))
                sweepOk = self.bslIdx is not None and self.bslIdx >= self.swLoIdx
                if (not self.needFvg or fvgOk) and (not self.needSweep or sweepOk):
                    self.bears.insert(0, [cT, cB, t[i - cOff]])
                    if len(self.bears) > 10:
                        self.bears.pop()
        return evt, atr


def estado_htf(T: list[int], O: list[float], H: list[float], L: list[float], C: list[float], cfg: dict[str, Any]):
    """Estado que ve cada bloque HTF: el de la vela HTF anterior ya cerrada."""
    m = SMC(T, O, H, L, C, cfg["htfLen"], cfg["reqSweep"], cfg["reqFvg"], cfg["scanMax"], cfg["eqTol"])
    out: list[Any] = [None] * len(T)
    prev: tuple[Any, ...] = (0, None, None, [], [])
    for i in range(len(T)):
        out[i] = prev
        m.step(i)
        prev = (m.trend, m.trTop, m.trBot, [z[:] for z in m.bulls[:3]], [z[:] for z in m.bears[:3]])
    return out, m


def _session(s: str) -> tuple[int, int]:
    a, b = s.split("-")
    return int(a[:2]) * 60 + int(a[2:]), int(b[:2]) * 60 + int(b[2:])


def _ny_offset_h(ms_utc: int) -> int:
    """Desfase de Nueva York sin tzdata (reglas de EE. UU. desde 2007)."""
    d = datetime.fromtimestamp(ms_utc / 1000, timezone.utc)
    y = d.year
    mar1 = datetime(y, 3, 1, tzinfo=timezone.utc)
    ini = mar1 + timedelta(days=(6 - mar1.weekday()) % 7 + 7, hours=7)
    nov1 = datetime(y, 11, 1, tzinfo=timezone.utc)
    fin = nov1 + timedelta(days=(6 - nov1.weekday()) % 7, hours=6)
    return -4 if ini <= d < fin else -5


def kz_flags(t: list[int], cfg: dict[str, Any]) -> list[bool] | None:
    if not cfg["usarKZ"]:
        return None
    tz = None
    try:
        from zoneinfo import ZoneInfo
        tz = ZoneInfo(cfg["kzTz"])
    except Exception:
        if cfg["kzTz"] != "America/New_York":
            raise RuntimeError("Zona horaria no disponible; instala tzdata.")
    sessions: list[tuple[int, int]] = []
    if cfg["kzLonOn"]:
        sessions.append(_session(cfg["kzLon"]))
    if cfg["kzNyOn"]:
        sessions.append(_session(cfg["kzNy"]))
    if cfg["kzAsiaOn"]:
        sessions.append(_session(cfg["kzAsia"]))
    out: list[bool] = []
    for x in t:
        if tz is not None:
            d = datetime.fromtimestamp(x / 1000, tz)
            minute = d.hour * 60 + d.minute
        else:
            minute = ((x // 60000) + _ny_offset_h(x) * 60) % 1440
        out.append(any(a <= minute < b for a, b in sessions))
    return out


def _zona_ok(m: float, up: bool, modo: str, top: float | None, bot: float | None) -> bool:
    if modo == "Ninguno":
        return True
    if top is None or bot is None:
        return False
    rng = top - bot
    if rng <= 0:
        return False
    if modo == "Premium/Discount":
        return m < bot + rng * 0.5 if up else m > bot + rng * 0.5
    if up:
        return top - rng * 0.79 <= m <= top - rng * 0.62
    return bot + rng * 0.62 <= m <= bot + rng * 0.79


def _liq_obj(pool: list[float], threshold: float, up: bool) -> float | None:
    best: float | None = None
    for p in pool:
        if up and p >= threshold and (best is None or p < best):
            best = p
        if not up and p <= threshold and (best is None or p > best):
            best = p
    return best


def _tp(modo: str, tp3: float, lq: float | None, up: bool) -> float:
    if modo == "3R fijo" or lq is None:
        return tp3
    if modo == "Siguiente liquidez":
        return lq
    return min(tp3, lq) if up else max(tp3, lq)


def _pick(obs: list[list[Any]], usados: dict[int, int], up: bool, cfg: dict[str, Any], top: float | None, bot: float | None, lo: float, hi: float, close: float) -> tuple[float, float, int] | None:
    for k in range(min(cfg["nSlots"], len(obs))):
        tt, bb, tm = obs[k]
        if usados.get(tm, 0) >= cfg["maxUsos"]:
            continue
        mid = (tt + bb) / 2
        level = mid if cfg["toque"] == "50%" else (tt if up else bb)
        touch = (lo <= level and close >= bb) if up else (hi >= level and close <= tt)
        if touch and _zona_ok(mid, up, cfg["modoZona"], top, bot):
            return tt, bb, tm
    return None


def scan_signals(bars: list[Bar], cfg: dict[str, Any]) -> list[dict[str, Any]]:
    """Devuelve todas las señales crudas del histórico con la configuración dada.

    El replay asume que siempre se está plano al contabilizar ``usados``. El
    servicio paper solo toma la señal de la última vela y únicamente si su
    cuenta está plana, habilitada y la dirección está permitida. Esta
    simplificación está declarada en las limitaciones del MVP.
    """
    if len(bars) < max(30, cfg["intLen"] * 2 + 2, cfg["htfLen"] * 2 + 2):
        return []
    t = [b.t for b in bars]
    o = [b.o for b in bars]
    h = [b.h for b in bars]
    l = [b.l for b in bars]
    c = [b.c for b in bars]
    step_ms = interval_ms(cfg["htfTf"])
    T, O, H, L, C = aggregate(bars, step_ms)
    if len(T) < cfg["htfLen"] * 2 + 2:
        return []
    hst, _ = estado_htf(T, O, H, L, C, cfg)
    hidx = {k: i for i, k in enumerate(T)}
    eng = SMC(t, o, h, l, c, cfg["intLen"], cfg["reqSweep"], cfg["reqFvg"], cfg["scanMax"], cfg["eqTol"])
    kz = kz_flags(t, cfg)
    n = len(t)
    armL = armS = False
    armLBar = armSBar = 0
    armLT = armLB = armLM = None
    armST = armSB = armSM = None
    usadosL: dict[int, int] = {}
    usadosS: dict[int, int] = {}
    signals: list[dict[str, Any]] = []
    for i in range(n):
        evt, atrL = eng.step(i)
        k4 = t[i] - t[i] % step_ms
        hTrend, hTop, hBot, hBulls, hBears = hst[hidx[k4]]

        if armL and (c[i] < armLB or i - armLBar > cfg["maxEspera"]):
            armL = False
        if armS and (c[i] > armST or i - armSBar > cfg["maxEspera"]):
            armS = False

        pL = _pick(hBulls, usadosL, True, cfg, hTop, hBot, l[i], h[i], c[i])
        pS = _pick(hBears, usadosS, False, cfg, hTop, hBot, l[i], h[i], c[i])
        if not armL and pL is not None:
            armL, armLBar, (armLT, armLB, armLM) = True, i, pL
        if not armS and pS is not None:
            armS, armSBar, (armST, armSB, armSM) = True, i, pS

        confL = evt == 2 if cfg["soloChoch"] else evt > 0
        confS = evt == -2 if cfg["soloChoch"] else evt < 0
        sesgoL = (not cfg["usarSesgo"]) or hTrend == 1
        sesgoS = (not cfg["usarSesgo"]) or hTrend == -1
        kzOk = kz is None or kz[i]
        senalL = senalS = False
        slL = tpL = riskL = slS = tpS = riskS = None

        if armL and confL and atrL is not None and armLB is not None and armLM is not None:
            slL = armLB - atrL * cfg["slBuf"]
            riskL = c[i] - slL
            tp3 = c[i] + cfg["rr"] * riskL
            lq = _liq_obj(eng.hP, c[i] + cfg["minRR"] * riskL, True)
            tpL = _tp(cfg["modoTP"], tp3, lq, True)
            okL = riskL > 0 and (tpL - c[i]) / riskL >= cfg["minRR"] and riskL / c[i] * 100 < 100.0 / cfg["apal"] * 0.8
            if sesgoL and kzOk and okL:
                senalL = True

        if armS and confS and atrL is not None and armST is not None and armSM is not None:
            slS = armST + atrL * cfg["slBuf"]
            riskS = slS - c[i]
            tp3 = c[i] - cfg["rr"] * riskS
            lq = _liq_obj(eng.lP, c[i] - cfg["minRR"] * riskS, False)
            tpS = _tp(cfg["modoTP"], tp3, lq, False)
            okS = riskS > 0 and (c[i] - tpS) / riskS >= cfg["minRR"] and riskS / c[i] * 100 < 100.0 / cfg["apal"] * 0.8
            if sesgoS and kzOk and okS and not senalL:
                senalS = True

        if senalL:
            usadosL[armLM] = usadosL.get(armLM, 0) + 1
            armL = False
            signals.append({
                "bar_time": int(t[i]), "side": 1, "entry_ref": float(c[i]), "sl": float(slL), "tp": float(tpL),
                "risk_unit": float(riskL), "rr_real": float((tpL - c[i]) / riskL), "ob_time": int(armLM),
                "atr": float(atrL), "htf_trend": int(hTrend), "price": float(c[i]),
            })
        elif senalS:
            usadosS[armSM] = usadosS.get(armSM, 0) + 1
            armS = False
            signals.append({
                "bar_time": int(t[i]), "side": -1, "entry_ref": float(c[i]), "sl": float(slS), "tp": float(tpS),
                "risk_unit": float(riskS), "rr_real": float((c[i] - tpS) / riskS), "ob_time": int(armSM),
                "atr": float(atrL), "htf_trend": int(hTrend), "price": float(c[i]),
            })
    return signals

