# OKX Demo Trading en DesDiBot 0.6.0

## Estado

OKX Demo Trading es el **proveedor activo por defecto**. Binance Futures Testnet se conserva como opción independiente y **pausado**; sus credenciales, código y datos no se borran. La API real de Binance sigue siendo solo lectura y no participa en las órdenes OKX.

**Aún no se ha probado con una API key real de OKX Demo ni se ha enviado una orden a OKX.** El flujo se verificó con un exchange simulado y la API pública real de OKX (velas y filtros de instrumento).

## Cómo preparar OKX

1. Entrar a OKX y abrir **Demo Trading**. Es una cuenta separada con fondos ficticios.
2. En el panel Demo, crear una **API Key del entorno Demo** con permisos de lectura y trading de futuros/swap. No usar claves reales.
3. Guardar API Key, Secret y la **Passphrase** definida al crear la clave. OKX exige esa tercera credencial; no es la contraseña de la cuenta.
4. En DesDiBot abrir **OKX Demo**, pegar las tres credenciales en el formulario local (se cifran con DPAPI en `okx_credentials`, tabla separada) y confirmar que son de Demo Trading.
5. La cuenta debe estar en **modo neto** (`posMode = net_mode`), sin posiciones ni órdenes abiertas y con saldo ficticio USDT. El bot configura apalancamiento con `mgnMode=cross`; las órdenes usan `tdMode=cross`.
6. Pulsar **Iniciar OKX Demo**. Si Demo/paper estaba armado, se detienen sus nuevas entradas.

## Adaptación de instrumentos y órdenes

- `BTCUSDT` → `BTC-USDT-SWAP`: `ctVal=0.01 BTC`, `ctMult=1`, `lotSz=0.01`, `minSz=0.01`, `tickSz=0.1`.
- `ETHUSDT` → `ETH-USDT-SWAP`: `ctVal=0.1 ETH`, `ctMult=1`, `lotSz=0.01`, `minSz=0.01`, `tickSz=0.01`.
- El riesgo se calcula en moneda base y se convierte a **contratos** de OKX redondeando hacia abajo al `lotSz`; cantidad base real = contratos × `ctVal` × `ctMult`. Se respeta `minSz` y `maxMktSz`.
- Entrada: `POST /api/v5/trade/order`, `ordType=market`, `sz` en contratos, `clOrdId` idempotente.
- Protección: `POST /api/v5/trade/order-algo`, `ordType=oco`, `sz` igual a la posición, `tpTriggerPx`, `slTriggerPx`, `tpOrdPx=-1`, `slOrdPx=-1`, `tpTriggerPxType=mark`, `slTriggerPxType=mark`, `reduceOnly=true`, `algoClOrdId` idempotente. Si el OCO no aparece pendiente en OKX, se intenta cancelar y cerrar de emergencia con MARKET reduceOnly y verificar posición cero.
- `GET /api/v5/account/balance`, `GET /api/v5/account/positions`, `GET /api/v5/trade/orders-pending`, `GET /api/v5/trade/orders-algo-pending` y `GET /api/v5/trade/orders-algo-history` alimentan saldo, recuperación y reconciliación.
- Cliente exclusivo Demo: host fijo `www.okx.com`, firma HMAC-SHA256 OKX v5 y encabezado `x-simulated-trading: 1` en todas las llamadas privadas. No existe ruta a órdenes reales.
- Velas históricas/recientes públicas de OKX: `/api/v5/market/history-candles` y `/api/v5/market/candles`. El bot usa la vela reciente convertida a `Bar`; las velas históricas fijadas al armar no disparan operaciones.

## Separación y proveedor

- Backend: `smcdesk/okx.py` y `smcdesk/okx_service.py`, tablas `okx_credentials`, `okx_position`, `okx_trades`, metadatos `okx_*`.
- API: `/api/okx`, `/api/okx/connect|refresh|start|stop|close-all|reconcile|settings`, `DELETE /api/okx`; `/api/providers` y `/api/providers/switch`.
- `execution_provider` queda en `okx` por defecto. Binance `/api/testnet/start` devuelve 409 `binance_paused` mientras no sea el proveedor activo. Solo puede cambiarse de proveedor con ambos bots detenidos y sin posiciones. No se mezclan credenciales, posiciones, trades, límites ni logs.
- Interfaz: pestaña **OKX Demo** nueva con tres campos, estado, controles, riesgo, posición expresada en contratos, OCO, historial y registro. Pestaña **Binance** muestra aviso de pausa y su botón de inicio deshabilitado. El chip superior muestra `OKX` solo cuando OKX está armado o tiene posición.
- El paper de DesDiBot sigue siendo otra cuenta independiente. Iniciar OKX Demo detiene entradas Demo/paper, y no se puede iniciar ninguno de los dos con posición del otro abierta.

## Limitaciones de 0.6.0

- No hay break-even automático; desactivar `usarBE` antes de armar (el servicio devuelve `okx_be_unsupported`).
- PnL/R del historial local es bruto menos comisión configurada estimada; no incluye funding ni comisiones exactas de OKX. Para cierres detectados por desaparición de posición y OCO efectivo, el precio de salida local usa la última vela disponible y puede ser aproximado; el saldo/posiciones autoritativos son los de OKX.
- No se ha validado el formato exacto de OCO ni la respuesta real de una cuenta OKX Demo; la primera conexión debe hacerse con supervisión. Si OKX rechaza un parámetro, el estado debe quedar bloqueado, nunca deshabilitar la protección para forzar una orden.
- No hay SSE específico: el frontend consulta `/api/okx` cada ~3 segundos.

## Verificación

- `tests/test_okx_service.py` (2): cifrado triple separado, API `/api/providers` con Binance pausado, conversión de cantidad base a contratos, inicio, señal simulada, entrada, OCO con SL/TP, reduceOnly/cierre, historial, desconexión; y conservación de credenciales Binance con proveedor cambiado.
- Suite total **50 passed**.
- API pública real OKX consultada: velas de BTC-USDT-SWAP 15m y especificaciones BTC/ETH. No se usó ninguna clave ni cuenta OKX real.
- Recorrido Edge simulado: conectar → saldo1000 ficticio → armar → posición `BTC-USDT-SWAP` con OCO → cierre confirmado → detener; Binance visible con aviso de pausa y botón deshabilitado. Sin errores JavaScript.
