"""
Descarga velas históricas públicas de Binance (spot) desde data.binance.vision
y las guarda en un único CSV: backtest/data/<SIMBOLO>-<TF>.csv

Uso:
    python descargar_datos.py                      # BTCUSDT 15m, 2019-01 hasta el último mes cerrado
    python descargar_datos.py ETHUSDT 15m 2020-01

No necesita cuenta ni claves: son ficheros públicos mensuales de Binance.
"""
import csv
import io
import os
import sys
import urllib.request
import zipfile
from datetime import date

BASE = "https://data.binance.vision/data/spot/monthly/klines/{s}/{tf}/{s}-{tf}-{y:04d}-{m:02d}.zip"


def meses(desde_y, desde_m, hasta_y, hasta_m):
    y, m = desde_y, desde_m
    while (y, m) <= (hasta_y, hasta_m):
        yield y, m
        m += 1
        if m == 13:
            y, m = y + 1, 1


def main():
    simbolo = sys.argv[1] if len(sys.argv) > 1 else "BTCUSDT"
    tf = sys.argv[2] if len(sys.argv) > 2 else "15m"
    desde = sys.argv[3] if len(sys.argv) > 3 else "2019-01"
    dy, dm = map(int, desde.split("-"))
    hoy = date.today()
    hy, hm = (hoy.year, hoy.month - 1) if hoy.month > 1 else (hoy.year - 1, 12)

    carpeta = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
    os.makedirs(carpeta, exist_ok=True)
    salida = os.path.join(carpeta, f"{simbolo}-{tf}.csv")

    filas = []
    for y, m in meses(dy, dm, hy, hm):
        url = BASE.format(s=simbolo, tf=tf, y=y, m=m)
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                datos = r.read()
        except Exception as e:  # mes inexistente (antes del listado) u otro error
            print(f"{y}-{m:02d}: no disponible ({e})")
            continue
        with zipfile.ZipFile(io.BytesIO(datos)) as z:
            texto = z.read(z.namelist()[0]).decode()
        n = 0
        for linea in texto.splitlines():
            p = linea.split(",")
            if not p[0].isdigit():  # cabecera (algunos ficheros la traen)
                continue
            t = int(p[0])
            if t > 10**14:  # desde 2025 Binance usa microsegundos
                t //= 1000
            filas.append((t, float(p[1]), float(p[2]), float(p[3]), float(p[4]), float(p[5])))
            n += 1
        print(f"{y}-{m:02d}: {n} velas")

    filas.sort()
    unicas = []
    for f in filas:
        if not unicas or f[0] != unicas[-1][0]:
            unicas.append(f)
    with open(salida, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["time_ms", "open", "high", "low", "close", "volume"])
        w.writerows(unicas)
    print(f"Guardado {salida}: {len(unicas)} velas")


if __name__ == "__main__":
    main()
