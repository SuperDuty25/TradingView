# Instalar DesDiBot desde cero en otra PC

Esta guía explica cómo clonar el repositorio y poner a funcionar **DesDiBot 0.8.0** en otro equipo Windows.

## 1. Requisitos

- Windows 10/11 de 64 bits. El cifrado de credenciales usa **Windows DPAPI del usuario actual**; no está soportado en Linux/macOS para guardar API keys.
- **Python 3.12 o superior** instalado y disponible como `python`. Marca “Add python.exe to PATH” al instalarlo. Si tienes varias versiones, usa `py -3.12`.
- **Git** para clonar y recibir actualizaciones (opcional: también puedes descargar el ZIP del repositorio).
- Microsoft Edge, Chrome u otro navegador moderno.
- Conexión a internet para instalar dependencias y consultar mercados.

No necesitas Node.js ni compilar el gráfico: el bundle ya está incluido en el repo.

## 2. Clonar el repositorio en la PC nueva

Abre PowerShell o Git Bash en una carpeta donde quieras el proyecto:

```powershell
git clone https://github.com/SuperDuty25/TradingView.git
cd TradingView\app
```

Si ya tienes una copia y solo quieres actualizarla:

```powershell
cd TradingView
git pull
cd app
```

También puedes ir a https://github.com/SuperDuty25/TradingView, pulsar **Code → Download ZIP**, extraerlo y abrir una terminal dentro de la carpeta `TradingView/app`.

## 3. Crear el entorno e instalar dependencias

Desde `TradingView\app`:

```powershell
python --version
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Alternativa en Windows: haz doble clic en `iniciar.bat`. Si `.venv` no existe, el script lo crea, instala `requirements.txt` y arranca la app.

## 4. Iniciar la app

```powershell
.\.venv\Scripts\python.exe -B run.py
```

Se abrirá `http://127.0.0.1:8765` en el navegador. La primera vez te pedirá **crear la cuenta administradora**: un nombre de usuario y una contraseña de al menos 10 caracteres con letras y números. No hay contraseña por defecto. Después se inicia sesión con usuario y contraseña.

La base de datos SQLite se crea localmente en `app/var/smc_control.sqlite3`; cada usuario adicional que crees desde el panel tiene su propio archivo bajo `app/var/workspaces/`. Nada de eso se descarga de GitHub ni se comparte entre instalaciones. Para una copia de seguridad, detén el backend y respalda toda la carpeta `app/var`.

Si quieres volver a abrirla después:

- doble clic en `app/iniciar.bat`, o
- desde `app`: `.\.venv\Scripts\python.exe -B run.py`.

## 5. Qué NO se copia y debes volver a configurar

El repositorio es público y por seguridad **no incluye `app/var/`, bases de datos, sesiones, logs ni credenciales**. La API key real y las credenciales Demo/BT quedan cifradas con DPAPI para el usuario de la PC anterior; no se pueden trasladar copiando archivos.

En la PC nueva, después de crear tu cuenta administradora:

1. **Parámetros → OKX cuenta real (solo lectura):** vuelve a pegar API Key, Secret y Passphrase de una API de solo lectura si quieres consultar tu cuenta real OKX.
2. **OKX BT:** entra a OKX Demo Trading y crea/usa una API key del entorno Demo; ingresa sus credenciales en la pestaña OKX BT. Esa cuenta Demo necesita modo neto y fondos ficticios.
3. **Binance cuenta real (opcional):** si quieres conservar la consulta de solo lectura de Binance, vuelve a conectar su API en Parámetros.
4. Configura de nuevo los parámetros de estrategia, límites y proveedor activo. No se copian del equipo anterior.

Nunca pegues claves en issues, chats, capturas ni archivos del repositorio.

## 6. Backtesting

Los datasets históricos públicos ya están incluidos en `backtest/data/`:

- BTCUSDT 1m (2026)
- BTCUSDT 5m (2024–2026)
- BTCUSDT 15m (2019–2026)
- ETHUSDT 15m (2019–2026)

No hace falta descargarlos para usar la pestaña **Backtest**. Para actualizarlos opcionalmente:

```powershell
cd ..\backtest
..\app\.venv\Scripts\python.exe -B descargar_datos.py BTCUSDT 5m 2024-01
```

Los CSV son públicos de Binance spot y se usan como proxy de investigación; no son el libro de órdenes de OKX SWAP.

## 7. Pruebas de desarrollo (opcional)

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider tests
```

Resultado esperado de esta versión: **54 passed**. Las pruebas de navegador usan Microsoft Edge instalado; no necesitas descargar Chromium de Playwright.

## 8. Notas de seguridad

- No ejecutes `run.py` con `--host 0.0.0.0` en redes no confiables. El valor seguro por defecto es `127.0.0.1`.
- Para acceso remoto privado, sigue [ACCESO_REMOTO.md](ACCESO_REMOTO.md).
- El modo real sigue bloqueado: las conexiones de cuentas reales son de solo lectura. Las únicas órdenes que puede enviar DesDiBot ahora mismo van a OKX Demo/Binance Testnet y son dinero ficticio.
