# Laboratorio de backtesting · BTCUSDT 5m · primera ronda

## Herramienta
`app/tools/backtest_lab.py` generaliza el backtester original para cualquier temporalidad admitida. Se validó reproduciendo exactamente el baseline oficial BTC 15m/4h: 31 ops, 41,9 % aciertos, PF 0,62, −5,7 % neto, DD 8,8 %.

Datos: BTCUSDT spot 5m públicos, 306.720 velas, 2024-01-01 a 2026-11-30 (1065 días). Simulación con una posición, entrada en apertura siguiente a la vela de señal, comisión 0,05 % por lado, deslizamiento 2 ticks. Entrenamiento 2024–2025; validación fuera de muestra 2026. No son datos de OKX SWAP sino un proxy de investigación; los resultados reales en Demo pueden diferir.

## Configuración activa del usuario (5m/1h/50×)
46 operaciones en el periodo completo (0,30/semana), aciertos 34,8 %, PF 0,88, neto −3,7 %, DD 15,2 %, media −0,070 R.

## Búsqueda
60 configuraciones: 4 semillas conocidas + 56 combinaciones reproducibles con semilla 20261219 sobre htfTf, pivotes, filtros sweep/FVG/CHoCH/sesgo, zona, toque, slots, usos, espera, RR, TP, SL y duración.
Las variantes de alta frecuencia (17–22 ops/semana) dieron expectancy −0,25 a −0,29 R y pérdida compuesta cercana al 100 % del capital simulado. La mejor variante selectiva conocida (#14) en 5m/1h dio 372 ops (2,45/semana), PF0,76, −44 %; no sirve.

## Único candidato positivo
Parámetros: htfTf=2h, intLen=4, htfLen=4, reqSweep=true, reqFvg=true, soloChoch=false, usarSesgo=true, modoZona='OTE (62–79%)', toque='Borde', nSlots=1, maxUsos=3, maxEspera=12, rr=1.0, minRR=2.0, modoTP='Siguiente liquidez', slBuf=1.0, maxHoras=2, chartTf=5m, apal=50, riesgo=1 %, capital simulado1000.

- Entrenamiento 2024–2025: 20 ops, 0,19/sem, +3,34 %, PF1,90, DD1,94 %, media +0,167R, t0,94.
- Validación 2026: 5 ops, 0,10/sem, +3,25 %, PF6,37, DD0,58 %, media +0,652R, t0,85.
- Periodo completo: 25 ops, 0,16/sem, aciertos48 %, PF2,54, +6,69 %, DD1,94 %, media +0,264R, t1,30. Salidas: 2 TP, 1 SL, 22 por tiempo máximo.

Conclusión: hay una zona candidata con resultado neto positivo, pero muestra minúscula, no significativa y muy lejos de 20–25 ops/semana. No debe considerarse rentabilidad demostrada ni aplicarse todavía. Para lograr frecuencia con expectativa positiva hace falta investigar otra familia de entrada/scalping en 5m/1m, validar con costes y prueba forward en OKX Demo.

Resultados completos: `app/var/backtest_lab_search5m.json`.