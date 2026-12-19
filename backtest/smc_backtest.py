"""
Réplica en Python de SMC_Pro_Estrategia.pine para hacer backtests con años de datos.

Traduce línea a línea el motor f_smc, el envoltorio f_htf (vela 4H YA CERRADA, sin repintado),
el modelo de entrada (toque del OB 4H → confirmación en 15m) y la ejecución del Probador de
estrategias de TradingView:
  · la orden de entrada se llena en la APERTURA de la vela siguiente a la señal (+ slippage);
  · stop / limit se evalúan con el recorrido intrabarra de TradingView
    (apertura → extremo más cercano → extremo opuesto → cierre);
  · comisión porcentual por lado y slippage en ticks en órdenes de mercado y stop;
  · cierre por tiempo con strategy.close_all → se llena en la apertura siguiente.

Es una APROXIMACIÓN: los datos (Binance spot) y algunos detalles internos de TradingView
(desempate exacto de ta.pivothigh con máximos iguales, redondeos) pueden diferir un poco.

Uso rápido:
    python smc_backtest.py                         # configuración por defecto de la estrategia
    python smc_backtest.py --soloChoch 0 --maxUsos 2
"""
import argparse
import csv
import os
from datetime import datetime, timezone

H4_MS = 4 * 3600 * 1000


# ---------------------------------------------------------------------------
# Datos
# ---------------------------------------------------------------------------
def cargar(ruta):
    t, o, h, l, c = [], [], [], [], []
    with open(ruta) as fh:
        r = csv.reader(fh)
        next(r)
        for p in r:
            t.append(int(p[0]))
            o.append(float(p[1]))
            h.append(float(p[2]))
            l.append(float(p[3]))
            c.append(float(p[4]))
    return t, o, h, l, c


def a_4h(t, o, h, l, c):
    """Agrega velas de 15m en velas de 4H alineadas a 00:00 UTC (como TradingView en Binance)."""
    T, O, H, L, C = [], [], [], [], []
    for i in range(len(t)):
        k = t[i] - t[i] % H4_MS
        if not T or T[-1] != k:
            T.append(k)
            O.append(o[i])
            H.append(h[i])
            L.append(l[i])
            C.append(c[i])
        else:
            H[-1] = max(H[-1], h[i])
            L[-1] = min(L[-1], l[i])
            C[-1] = c[i]
    return T, O, H, L, C


# ---------------------------------------------------------------------------
# Indicadores base (equivalentes a ta.atr y ta.pivothigh / ta.pivotlow)
# ---------------------------------------------------------------------------
def atr14(h, l, c, n=14):
    out = [None] * len(c)
    acc = 0.0
    prev = None
    for i in range(len(c)):
        tr = h[i] - l[i] if i == 0 else max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1]))
        if i < n - 1:
            acc += tr
        elif i == n - 1:
            acc += tr
            prev = acc / n
            out[i] = prev
        else:
            prev = (prev * (n - 1) + tr) / n
            out[i] = prev
    return out


def pivotes(src, L, alto):
    """Devuelve una lista: en la vela i, el valor del pivote confirmado (centro i-L) o None.
    Supuesto de desempate: el centro debe ser ESTRICTAMENTE mayor (menor) que las L velas
    de la izquierda y mayor o igual (menor o igual) que las L de la derecha."""
    n = len(src)
    out = [None] * n
    for i in range(2 * L, n):
        cidx = i - L
        v = src[cidx]
        ok = True
        for k in range(1, L + 1):
            a, b = src[cidx - k], src[cidx + k]
            if alto:
                if a >= v or b > v:
                    ok = False
                    break
            else:
                if a <= v or b < v:
                    ok = False
                    break
        if ok:
            out[i] = v
    return out


# ---------------------------------------------------------------------------
# Motor SMC (f_smc)
# ---------------------------------------------------------------------------
class SMC:
    def __init__(self, t, o, h, l, c, L, needSweep, needFvg, maxScan, tol):
        self.t, self.o, self.h, self.l, self.c = t, o, h, l, c
        self.L, self.needSweep, self.needFvg, self.maxScan, self.tol = L, needSweep, needFvg, maxScan, tol
        self.atr = atr14(h, l, c)
        self.ph = pivotes(h, L, True)
        self.pl = pivotes(l, L, False)
        self.trend = 0
        self.swHi = self.swHiIdx = None
        self.swHiOn = False
        self.swLo = self.swLoIdx = None
        self.swLoOn = False
        self.bslIdx = self.sslIdx = None
        self.trTop = self.trBot = None
        self.hP, self.hI, self.lP, self.lI = [], [], [], []
        # OB activos: listas de [top, bot, time]; índice 0 = el más reciente
        self.bulls, self.bears = [], []
        # contadores para diagnóstico
        self.nObBull = self.nObBear = 0

    def step(self, i):
        o, h, l, c, t = self.o, self.h, self.l, self.c, self.t
        atr = self.atr[i]
        evt = 0

        # Liquidez tomada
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

        # Nuevos swings → pools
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

        # Mitigación por cierre
        self.bulls = [z for z in self.bulls if not c[i] < z[1]]
        self.bears = [z for z in self.bears if not c[i] > z[0]]

        # Ruptura alcista
        if self.swHiOn and c[i] > self.swHi:
            evt = 2 if self.trend < 0 else 1
            self.trend = 1
            self.swHiOn = False
            span = min(i - self.swHiIdx, self.maxScan)
            cT = cB = cOff = None
            for off in range(1, span + 1):
                j = i - off
                if c[j] < o[j] and (cB is None or l[j] < cB):
                    cB, cT, cOff = l[j], h[j], off
            if cOff is not None:
                fvgOk = False
                for jj in range(0, cOff - 1):
                    if l[i - jj] > h[i - jj - 2]:
                        fvgOk = True
                        break
                sweepOk = self.sslIdx is not None and self.sslIdx >= self.swHiIdx
                if (not self.needFvg or fvgOk) and (not self.needSweep or sweepOk):
                    self.bulls.insert(0, [cT, cB, t[i - cOff]])
                    self.nObBull += 1
                    if len(self.bulls) > 10:
                        self.bulls.pop()

        # Ruptura bajista
        if self.swLoOn and c[i] < self.swLo:
            evt = -2 if self.trend > 0 else -1
            self.trend = -1
            self.swLoOn = False
            span = min(i - self.swLoIdx, self.maxScan)
            cT = cB = cOff = None
            for off in range(1, span + 1):
                j = i - off
                if c[j] > o[j] and (cT is None or h[j] > cT):
                    cT, cB, cOff = h[j], l[j], off
            if cOff is not None:
                fvgOk = False
                for jj in range(0, cOff - 1):
                    if h[i - jj] < l[i - jj - 2]:
                        fvgOk = True
                        break
                sweepOk = self.bslIdx is not None and self.bslIdx >= self.swLoIdx
                if (not self.needFvg or fvgOk) and (not self.needSweep or sweepOk):
                    self.bears.insert(0, [cT, cB, t[i - cOff]])
                    self.nObBear += 1
                    if len(self.bears) > 10:
                        self.bears.pop()

        return evt, atr


def estado_htf(T, O, H, L_, C, cfg):
    """Para cada vela 4H H devuelve el estado tras procesar la vela H-1 (equivale a x[1] con lookahead_on)."""
    m = SMC(T, O, H, L_, C, cfg["htfLen"], cfg["reqSweep"], cfg["reqFvg"], cfg["scanMax"], cfg["eqTol"])
    out = [None] * len(T)
    prev = (0, None, None, [], [])
    for i in range(len(T)):
        out[i] = prev
        m.step(i)
        prev = (m.trend, m.trTop, m.trBot, [z[:] for z in m.bulls[:3]], [z[:] for z in m.bears[:3]])
    return out, m


# ---------------------------------------------------------------------------
# Killzones (opcional)
# ---------------------------------------------------------------------------
def _sesion(s):
    a, b = s.split("-")
    return int(a[:2]) * 60 + int(a[2:]), int(b[:2]) * 60 + int(b[2:])


def _ny_offset_h(ms_utc):
    """Desfase de America/New_York respecto a UTC (reglas de EE. UU. vigentes desde 2007)."""
    from datetime import timedelta
    d = datetime.fromtimestamp(ms_utc / 1000, timezone.utc)
    y = d.year
    mar1 = datetime(y, 3, 1, tzinfo=timezone.utc)
    ini = mar1 + timedelta(days=(6 - mar1.weekday()) % 7 + 7, hours=7)   # 2º domingo de marzo, 02:00 EST
    nov1 = datetime(y, 11, 1, tzinfo=timezone.utc)
    fin = nov1 + timedelta(days=(6 - nov1.weekday()) % 7, hours=6)       # 1er domingo de noviembre, 02:00 EDT
    return -4 if ini <= d < fin else -5


def kz_flags(t, cfg):
    if not cfg["usarKZ"]:
        return None
    tz = None
    try:
        from zoneinfo import ZoneInfo
        tz = ZoneInfo(cfg["kzTz"])
    except Exception:
        if cfg["kzTz"] != "America/New_York":
            raise RuntimeError("Instala 'tzdata' (pip install tzdata) para usar otra zona horaria")
    ses = []
    if cfg["kzLonOn"]:
        ses.append(_sesion(cfg["kzLon"]))
    if cfg["kzNyOn"]:
        ses.append(_sesion(cfg["kzNy"]))
    if cfg["kzAsiaOn"]:
        ses.append(_sesion(cfg["kzAsia"]))
    out = []
    for x in t:
        if tz is not None:
            d = datetime.fromtimestamp(x / 1000, tz)
            mm = d.hour * 60 + d.minute
        else:
            mm = ((x // 60000) + _ny_offset_h(x) * 60) % 1440
        out.append(any(a <= mm < b for a, b in ses))
    return out


# ---------------------------------------------------------------------------
# Estrategia + emulador de broker
# ---------------------------------------------------------------------------
DEF = dict(
    htfLen=5, nSlots=3, intLen=5, reqSweep=True, reqFvg=True, scanMax=100, eqTol=0.1,
    modoZona="Ninguno", usarKZ=False, kzTz="America/New_York",
    kzLonOn=True, kzLon="0200-0500", kzNyOn=True, kzNy="0700-1000", kzAsiaOn=False, kzAsia="2000-2359",
    usarSesgo=True, soloChoch=True, maxEspera=48,
    slBuf=0.2, rr=3.0, minRR=2.0, modoTP="Más conservador", apal=5,
    usarBE=False, beR=1.0, beOff=0.0, maxHoras=48,
    dirOp="Ambas", riesgoPct=1.0, capital=200.0, comision=0.05, slipTicks=2, tick=0.01,
    # variantes nuevas (por defecto = comportamiento original)
    maxUsos=1, toque="50%",
)


def zona_ok(m, up, modo, top, bot):
    if modo == "Ninguno":
        return True
    if top is None or bot is None:
        return False
    rng = top - bot
    if rng <= 0:
        return False
    if modo == "Premium/Discount":
        return m < bot + rng * 0.5 if up else m > bot + rng * 0.5
    # OTE
    if up:
        return top - rng * 0.79 <= m <= top - rng * 0.62
    return bot + rng * 0.62 <= m <= bot + rng * 0.79


def liq_obj(pool, thr, up):
    best = None
    for p in pool:
        if up and p >= thr and (best is None or p < best):
            best = p
        if not up and p <= thr and (best is None or p > best):
            best = p
    return best


def backtest(datos, cfg, htf_cache=None):
    t, o, h, l, c = datos
    n = len(t)
    T, O, H, L_, C = a_4h(t, o, h, l, c)
    if htf_cache is not None and htf_cache.get("key") == _htf_key(cfg):
        hst, hm = htf_cache["val"]
    else:
        hst, hm = estado_htf(T, O, H, L_, C, cfg)
        if htf_cache is not None:
            htf_cache["key"], htf_cache["val"] = _htf_key(cfg), (hst, hm)
    hidx = {k: i for i, k in enumerate(T)}

    eng = SMC(t, o, h, l, c, cfg["intLen"], cfg["reqSweep"], cfg["reqFvg"], cfg["scanMax"], cfg["eqTol"])
    kz = kz_flags(t, cfg)
    desde = cfg.get("desde_ms", 0)
    hasta = cfg.get("hasta_ms", 1 << 62)

    com = cfg["comision"] / 100.0
    slip = cfg["slipTicks"] * cfg["tick"]
    liqDist = 100.0 / cfg["apal"] * 0.8
    nS = cfg["nSlots"]
    maxUsos = cfg["maxUsos"]

    equity = cfg["capital"]
    trades = []
    diag = dict(armL=0, armS=0, confL=0, confS=0, rechSesgoL=0, rechSesgoS=0, rechRRL=0, rechRRS=0,
                rechPosL=0, rechPosS=0, rechKZL=0, rechKZS=0, expiradoL=0, expiradoS=0,
                invalidadoL=0, invalidadoS=0, senalL=0, senalS=0)

    armL = armS = False
    armLBar = armSBar = None
    armLT = armLB = armLM = armST = armSB = armSM = None
    usadosL, usadosS = {}, {}

    pos = None          # dict con la posición abierta
    pend_entry = None   # orden de entrada pendiente para la apertura siguiente
    pend_close = False  # close_all pendiente

    for i in range(n):
        # ---------------- Broker: órdenes que se llenan durante la vela i ----------------
        if pend_entry is not None:
            d = pend_entry
            px = o[i] + slip * d["dir"]
            pos = dict(dir=d["dir"], qty=d["qty"], ent=px, sl=d["sl"], tp=d["tp"], risk=d["risk"],
                       t0=t[i], i0=i, sig=d["sig"], be=False, riskUsd=d["riskUsd"])
            equity -= px * d["qty"] * com
            pos["comEnt"] = px * d["qty"] * com
            pend_entry = None
        if pos is not None and pend_close:
            _cerrar(pos, o[i] - slip * pos["dir"], t[i], i, "Tiempo máx.", trades, com)
            equity += trades[-1]["pnl"] + pos["comEnt"]
            pos = None
            pend_close = False
        if pos is not None:
            res = _intrabar(pos, o[i], h[i], l[i], slip)
            if res is not None:
                px, motivo = res
                _cerrar(pos, px, t[i], i, motivo, trades, com)
                equity += trades[-1]["pnl"] + pos["comEnt"]
                pos = None
        plano = pos is None

        # ---------------- Script en el cierre de la vela i ----------------
        evt, atrL = eng.step(i)
        k4 = t[i] - t[i] % H4_MS
        hTrend, hTop, hBot, hBulls, hBears = hst[hidx[k4]]

        if armL and (c[i] < armLB or i - armLBar > cfg["maxEspera"]):
            if c[i] < armLB:
                diag["invalidadoL"] += 1
            else:
                diag["expiradoL"] += 1
            armL = False
        if armS and (c[i] > armST or i - armSBar > cfg["maxEspera"]):
            if c[i] > armST:
                diag["invalidadoS"] += 1
            else:
                diag["expiradoS"] += 1
            armS = False

        pL = _pick(hBulls, usadosL, True, nS, cfg, hTop, hBot, l[i], h[i], c[i], maxUsos)
        pS = _pick(hBears, usadosS, False, nS, cfg, hTop, hBot, l[i], h[i], c[i], maxUsos)
        if not armL and pL is not None:
            armL, armLBar, (armLT, armLB, armLM) = True, i, pL
            diag["armL"] += 1
        if not armS and pS is not None:
            armS, armSBar, (armST, armSB, armSM) = True, i, pS
            diag["armS"] += 1

        confL = evt == 2 if cfg["soloChoch"] else evt > 0
        confS = evt == -2 if cfg["soloChoch"] else evt < 0
        sesgoL = (not cfg["usarSesgo"]) or hTrend == 1
        sesgoS = (not cfg["usarSesgo"]) or hTrend == -1
        kzOk = (kz is None) or kz[i]

        senalL = senalS = False
        slL = tpL = riskL = slS = tpS = riskS = None
        if armL and confL and atrL is not None:
            diag["confL"] += 1
            slL = armLB - atrL * cfg["slBuf"]
            riskL = c[i] - slL
            tp3 = c[i] + cfg["rr"] * riskL
            lq = liq_obj(eng.hP, c[i] + cfg["minRR"] * riskL, True)
            tpL = _tp(cfg["modoTP"], tp3, lq, True)
            okL = riskL > 0 and (tpL - c[i]) / riskL >= cfg["minRR"] and riskL / c[i] * 100 < liqDist
            if not sesgoL:
                diag["rechSesgoL"] += 1
            elif not plano:
                diag["rechPosL"] += 1
            elif not kzOk:
                diag["rechKZL"] += 1
            elif not okL:
                diag["rechRRL"] += 1
            else:
                senalL = True
        if armS and confS and atrL is not None:
            diag["confS"] += 1
            slS = armST + atrL * cfg["slBuf"]
            riskS = slS - c[i]
            tp3 = c[i] - cfg["rr"] * riskS
            lq = liq_obj(eng.lP, c[i] - cfg["minRR"] * riskS, False)
            tpS = _tp(cfg["modoTP"], tp3, lq, False)
            okS = riskS > 0 and (c[i] - tpS) / riskS >= cfg["minRR"] and riskS / c[i] * 100 < liqDist
            if not sesgoS:
                diag["rechSesgoS"] += 1
            elif not plano:
                diag["rechPosS"] += 1
            elif not kzOk:
                diag["rechKZS"] += 1
            elif not okS:
                diag["rechRRS"] += 1
            elif not senalL:
                senalS = True

        if senalL:
            usadosL[armLM] = usadosL.get(armLM, 0) + 1
            armL = False
        if senalS:
            usadosS[armSM] = usadosS.get(armSM, 0) + 1
            armS = False

        enRango = desde <= t[i] < hasta
        if enRango and senalL and cfg["dirOp"] != "Solo cortos":
            diag["senalL"] += 1
            q = min(equity * cfg["riesgoPct"] / 100 / riskL, equity * cfg["apal"] / c[i])
            if q > 0:
                pend_entry = dict(dir=1, qty=q, sl=slL, tp=tpL, risk=riskL, sig=i, riskUsd=q * riskL)
        if enRango and senalS and cfg["dirOp"] != "Solo largos":
            diag["senalS"] += 1
            q = min(equity * cfg["riesgoPct"] / 100 / riskS, equity * cfg["apal"] / c[i])
            if q > 0:
                pend_entry = dict(dir=-1, qty=q, sl=slS, tp=tpS, risk=riskS, sig=i, riskUsd=q * riskS)

        # Break-even (desde el cierre de esta vela; afecta a la vela siguiente)
        if cfg["usarBE"] and pos is not None and not pos["be"]:
            ep = pos["ent"]
            if pos["dir"] == 1 and h[i] >= ep + cfg["beR"] * pos["risk"]:
                pos["be"], pos["sl"] = True, ep + cfg["beOff"] * pos["risk"]
            if pos["dir"] == -1 and l[i] <= ep - cfg["beR"] * pos["risk"]:
                pos["be"], pos["sl"] = True, ep - cfg["beOff"] * pos["risk"]

        # Cierre por tiempo
        if pos is not None and t[i] - pos["t0"] >= cfg["maxHoras"] * 3600000:
            pend_close = True

    diag["obBull4H"] = hm.nObBull
    diag["obBear4H"] = hm.nObBear
    return trades, diag


def _htf_key(cfg):
    return (cfg["htfLen"], cfg["reqSweep"], cfg["reqFvg"], cfg["scanMax"], cfg["eqTol"])


def _tp(modo, tp3, lq, up):
    if modo == "3R fijo" or lq is None:
        return tp3
    if modo == "Siguiente liquidez":
        return lq
    return min(tp3, lq) if up else max(tp3, lq)


def _pick(obs, usados, up, nS, cfg, top, bot, lo, hi, cl, maxUsos):
    for k in range(min(nS, len(obs))):
        tt, bb, tm = obs[k]
        if usados.get(tm, 0) >= maxUsos:
            continue
        m = (tt + bb) / 2
        nivel = m if cfg["toque"] == "50%" else (tt if up else bb)
        touch = (lo <= nivel and cl >= bb) if up else (hi >= nivel and cl <= tt)
        if touch and zona_ok(m, up, cfg["modoZona"], top, bot):
            return (tt, bb, tm)
    return None


def _intrabar(pos, o, h, l, slip):
    """Recorrido intrabarra de TradingView. Devuelve (precio, motivo) o None."""
    d, sl, tp = pos["dir"], pos["sl"], pos["tp"]
    # Hueco en la apertura
    if d == 1:
        if o <= sl:
            return o - slip, "SL" if not pos["be"] else "BE"
        if o >= tp:
            return o, "TP"
    else:
        if o >= sl:
            return o + slip, "SL" if not pos["be"] else "BE"
        if o <= tp:
            return o, "TP"
    primero_alto = abs(h - o) < abs(l - o)
    tramos = [("H", h), ("L", l)] if primero_alto else [("L", l), ("H", h)]
    for lado, _ in tramos:
        if lado == "H":
            if d == 1 and h >= tp:
                return tp, "TP"
            if d == -1 and h >= sl:
                return sl + slip, "SL" if not pos["be"] else "BE"
        else:
            if d == 1 and l <= sl:
                return sl - slip, "SL" if not pos["be"] else "BE"
            if d == -1 and l <= tp:
                return tp, "TP"
    return None


def _cerrar(pos, px, tms, i, motivo, trades, com):
    bruto = (px - pos["ent"]) * pos["qty"] * pos["dir"]
    comSal = px * pos["qty"] * com
    pnl = bruto - comSal - pos["comEnt"]
    trades.append(dict(dir=pos["dir"], t_ent=pos["t0"], t_sal=tms, ent=pos["ent"], sal=px, qty=pos["qty"],
                       pnl=pnl, R=pnl / pos["riskUsd"] if pos["riskUsd"] > 0 else 0.0, motivo=motivo,
                       barras=i - pos["i0"]))


# ---------------------------------------------------------------------------
# Estadísticas
# ---------------------------------------------------------------------------
def stats(trades, capital):
    n = len(trades)
    if n == 0:
        return dict(n=0)
    gan = [x["pnl"] for x in trades if x["pnl"] > 0]
    per = [x["pnl"] for x in trades if x["pnl"] <= 0]
    eq = capital
    pico = capital
    dd = 0.0
    for x in trades:
        eq += x["pnl"]
        pico = max(pico, eq)
        dd = max(dd, (pico - eq) / pico * 100 if pico > 0 else 0)
    Rs = [x["R"] for x in trades]
    mediaR = sum(Rs) / n
    var = sum((r - mediaR) ** 2 for r in Rs) / (n - 1) if n > 1 else 0.0
    eeR = (var ** 0.5) / (n ** 0.5) if n > 1 else 0.0
    return dict(
        n=n, largos=sum(1 for x in trades if x["dir"] == 1), cortos=sum(1 for x in trades if x["dir"] == -1),
        aciertos=len(gan) / n * 100,
        pf=(sum(gan) / -sum(per)) if per and sum(per) < 0 else float("inf"),
        neto=eq - capital, netoPct=(eq - capital) / capital * 100, ddMax=dd,
        mediaR=mediaR, eeR=eeR, tStat=(mediaR / eeR if eeR > 0 else 0.0),
        tp=sum(1 for x in trades if x["motivo"] == "TP"), sl=sum(1 for x in trades if x["motivo"] == "SL"),
        be=sum(1 for x in trades if x["motivo"] == "BE"), tiempo=sum(1 for x in trades if x["motivo"] == "Tiempo máx."),
    )


def fmt(s):
    if s.get("n", 0) == 0:
        return "0 operaciones"
    return (f"{s['n']} ops ({s['largos']}L/{s['cortos']}C) | aciertos {s['aciertos']:.1f}% | PF {s['pf']:.2f} | "
            f"neto {s['netoPct']:+.1f}% | DD máx {s['ddMax']:.1f}% | media {s['mediaR']:+.3f}R ± {s['eeR']:.3f} "
            f"(t={s['tStat']:+.2f}) | TP {s['tp']} SL {s['sl']} BE {s['be']} Tiempo {s['tiempo']}")


def ms(fecha):
    return int(datetime.strptime(fecha, "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp() * 1000)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--datos", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "BTCUSDT-15m.csv"))
    ap.add_argument("--desde", default=None, help="AAAA-MM-DD (equivale a 'Backtest desde')")
    ap.add_argument("--hasta", default=None, help="AAAA-MM-DD (exclusivo)")
    ap.add_argument("--csv", default=None, help="Guardar la lista de operaciones en este CSV")
    for k, v in DEF.items():
        if isinstance(v, bool):
            ap.add_argument(f"--{k}", type=int, default=None)
        else:
            ap.add_argument(f"--{k}", type=type(v), default=None)
    a = ap.parse_args()
    cfg = dict(DEF)
    for k, v in DEF.items():
        x = getattr(a, k)
        if x is not None:
            cfg[k] = bool(x) if isinstance(v, bool) else x
    if a.desde:
        cfg["desde_ms"] = ms(a.desde)
    if a.hasta:
        cfg["hasta_ms"] = ms(a.hasta)
    datos = cargar(a.datos)
    trades, diag = backtest(datos, cfg)
    print(fmt(stats(trades, cfg["capital"])))
    print("Embudo:", diag)
    if a.csv:
        with open(a.csv, "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(trades[0].keys()) if trades else ["sin_operaciones"])
            w.writeheader()
            for x in trades:
                x = dict(x)
                x["t_ent"] = datetime.fromtimestamp(x["t_ent"] / 1000, timezone.utc).strftime("%Y-%m-%d %H:%M")
                x["t_sal"] = datetime.fromtimestamp(x["t_sal"] / 1000, timezone.utc).strftime("%Y-%m-%d %H:%M")
                w.writerow(x)


if __name__ == "__main__":
    main()
