"""
Compara la configuración por defecto con variantes de la estrategia.
Cada variante se mide por separado EN MUESTRA (2019-2022) y FUERA DE MUESTRA (2023 → fin de datos),
empezando cada periodo con el capital inicial (como hace TradingView con 'Backtest desde').

Uso:
    python barrido.py              # imprime la tabla y guarda resultados_barrido.csv
"""
import csv
import os
import sys
from multiprocessing import Pool

from smc_backtest import DEF, backtest, cargar, ms, stats

AQUI = os.path.dirname(os.path.abspath(__file__))
DATOS = os.path.join(AQUI, "data", "BTCUSDT-15m.csv")

PERIODOS = [
    ("En muestra 2019-2022", "2019-01-01", "2023-01-01"),
    ("Fuera de muestra 2023-2026", "2023-01-01", "2100-01-01"),
]

VARIANTES = [
    ("0 Por defecto", {}),
    ("1 CHoCH o BOS", dict(soloChoch=False)),
    ("2 Hasta 2 trades por OB", dict(maxUsos=2)),
    ("3 Toque en el borde del OB", dict(toque="Borde")),
    ("4 Sin exigir barrido", dict(reqSweep=False)),
    ("5 Sin exigir FVG", dict(reqFvg=False)),
    ("6 Sin filtro de sesgo 4H", dict(usarSesgo=False)),
    ("7 Pivote 15m = 3", dict(intLen=3)),
    ("8 Pivote 4H = 3", dict(htfLen=3)),
    ("9 Espera 96 velas (24 h)", dict(maxEspera=96)),
    ("10 TP 3R fijo", dict(modoTP="3R fijo")),
    ("11 Break-even a 1R (+0,1R)", dict(usarBE=True, beOff=0.1)),
    ("12 CHoCH/BOS + borde + 2 por OB", dict(soloChoch=False, toque="Borde", maxUsos=2)),
    ("13 #12 + pivote 4H = 3", dict(soloChoch=False, toque="Borde", maxUsos=2, htfLen=3)),
    ("14 #12 + sin barrido ni FVG", dict(soloChoch=False, toque="Borde", maxUsos=2, reqSweep=False, reqFvg=False)),
]

_datos = None


def _init():
    global _datos
    _datos = cargar(DATOS)


def _run(args):
    nombre, cambios, per, d, h = args
    cfg = dict(DEF)
    cfg.update(cambios)
    cfg["desde_ms"], cfg["hasta_ms"] = ms(d), ms(h)
    trades, diag = backtest(_datos, cfg)
    return nombre, per, stats(trades, cfg["capital"]), diag


def main():
    trabajos = [(n, c, p, d, h) for n, c in VARIANTES for p, d, h in PERIODOS]
    with Pool(processes=max(1, (os.cpu_count() or 2) - 1), initializer=_init) as pool:
        res = pool.map(_run, trabajos)

    filas = []
    for nombre, per, s, diag in res:
        fila = dict(variante=nombre, periodo=per)
        fila.update({k: (round(v, 4) if isinstance(v, float) else v) for k, v in s.items()})
        fila.update({f"diag_{k}": v for k, v in diag.items()})
        filas.append(fila)
        if s.get("n", 0) == 0:
            print(f"{nombre:34s} | {per:28s} | 0 operaciones")
        else:
            print(f"{nombre:34s} | {per:28s} | n={s['n']:4d} acierto={s['aciertos']:5.1f}% PF={s['pf']:5.2f} "
                  f"neto={s['netoPct']:+7.1f}% DD={s['ddMax']:5.1f}% media={s['mediaR']:+.3f}R ±{s['eeR']:.3f} t={s['tStat']:+.2f}")
        sys.stdout.flush()

    claves = []
    for f in filas:
        for k in f:
            if k not in claves:
                claves.append(k)
    with open(os.path.join(AQUI, "resultados_barrido.csv"), "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=claves)
        w.writeheader()
        w.writerows(filas)


if __name__ == "__main__":
    main()
