# TradingView · DesDiBot

DesDiBot es una aplicación de análisis y trading algorítmico con estrategia SMC Pro, backtesting histórico y ejecución separada en OKX Demo/Binance Testnet o en tu cuenta real OKX. La ejecución real OKX está disponible desde v0.10.0, apagada por defecto, con confirmación explícita; las cuentas reales Binance siguen en solo lectura.

| Carpeta | Contenido |
|---|---|
| [`app/`](app/) | DesDiBot: PWA local FastAPI, Demo, OKX BT, Binance BT, backtesting y Cuenta real solo lectura. |
| [`smc/`](smc/) | Indicador y estrategia SMC Pro (Pine Script v6) y su documentación. |
| [`backtest/`](backtest/) | Réplica Python original del motor SMC, resultados y datasets históricos públicos. |

## Instalar y clonar en otra PC

Guía completa paso a paso: [`app/docs/INSTALACION_OTRA_PC.md`](app/docs/INSTALACION_OTRA_PC.md).

Resumen en PowerShell:

```powershell
git clone https://github.com/SuperDuty25/TradingView.git
cd TradingView\app
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -B run.py
```

La primera vez abre `http://127.0.0.1:8765` y pide crear una contraseña local. Se necesita Windows con Python 3.12+ (las credenciales usan DPAPI del usuario). Las API keys, sesiones y la base `app/var/` **no están en GitHub**: hay que volver a conectarlas en la PC nueva. La guía explica también actualización, pruebas y datasets incluidos.