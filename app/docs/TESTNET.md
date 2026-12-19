# Binance Futures Testnet · DesDiBot 0.5.0

## Qué está operativo

DesDiBot 0.5.0 incluye una sección **Testnet** en la navegación, separada de Demo y de la Cuenta real de solo lectura. Las órdenes de esta sección solo pueden ir al host oficial `https://testnet.binancefuture.com`; la cuenta real nunca se usa para operar. El dinero de Testnet es ficticio.

**Todavía no se ha enviado ninguna orden a Binance Testnet real.** Todo el flujo se probó con un exchange simulado en pruebas unitarias y de navegador. Para pasar a la prueba real falta que el usuario cree una API key en el sitio oficial de Testnet y la conecte en la nueva pantalla.

## Flujo de uso

1. Entra en **Testnet** en la barra lateral. La guía explica cómo obtener credenciales en `testnet.binancefuture.com`, no en la cuenta real.
2. Pega API Key y Secret de Testnet en el formulario local, marca la autorización y pulsa **Validar y conectar Testnet**. Se cifran por separado con Windows DPAPI en `testnet_credentials`; no se mezclan con `exchange_credentials` de la cuenta real. La API nunca devuelve los secretos.
3. Revisa el saldo ficticio, la posición y las órdenes informados por Testnet. Pulsa **Actualizar cuenta** si necesitas releerlos.
4. Configura **límite de pérdida diaria** (por defecto 5 USDT ficticios) y **máximo de operaciones diarias** (por defecto 3). Se guardan localmente. El bot bloquea nuevas entradas al alcanzarlos; no cierra automáticamente la posición abierta por alcanzar el límite.
5. Pulsa **Iniciar Testnet**. Si Demo estaba activo, se detienen sus nuevas entradas. No se puede iniciar Demo mientras Testnet esté armado o tenga posición; no se arma Testnet con una posición Demo abierta.
6. Con el bot armado, el servicio consulta velas públicas de **Testnet** cada ~2 s. Solo evalúa velas cerradas nuevas con el motor SMC y la configuración vigente. La primera vez descarta las señales del historial descargado: espera una vela que cierre después de armar.
7. Al aparecer una señal válida, calcula cantidad y riesgo, envía entrada MARKET y coloca **STOP_MARKET + TAKE_PROFIT_MARKET con closePosition**, con protección obligatoria. Si falla, intenta cerrar de emergencia con reduceOnly y verifica que no quede posición.
8. **Detener entradas** desarma nuevas señales pero el servicio sigue vigilando SL/TP y tiempo máximo de una posición abierta. **Cerrar todo Testnet** es una acción separada con confirmación: cancela protecciones, envía reduceOnly MARKET y verifica que la posición quedó en cero.
9. **Desconectar Testnet** elimina credenciales y el historial local Testnet; solo se permite detenido y sin posición. No toca la API real, la cuenta real, Demo ni sus datos.

## Arquitectura y persistencia

- `smcdesk/testnet.py`: cliente REST HMAC exclusivo de Testnet y adaptador de ejecución. Constructor rechaza cualquier host que no sea `testnet.binancefuture.com`. Usa Decimal y filtros reales (`MARKET_LOT_SIZE`, `PRICE_FILTER`, `MIN_NOTIONAL`). Métodos de solo lectura, órdenes MARKET/STOP_MARKET/TAKE_PROFIT_MARKET, consulta por cliente ID y cancelación.
- `smcdesk/testnet_service.py`: `TestnetTradingService` independiente. Su estado no se mezcla con `TradingService` de Demo. Mantiene historial en memoria y sigue velas usando `smcdesk.market.fetch_klines/fetch_recent` con `base_url=TESTNET_BASE`; nunca usa el feed público de producción para disparar órdenes Testnet.
- `smcdesk/market.py`: descarga de velas acepta `base_url` opcional. El Demo sigue usando el feed público de producción sin cambios.
- SQLite: `testnet_credentials` (DPAPI), `testnet_position` (snapshot JSON), `testnet_trades` (historial local). Metadatos `testnet_enabled`, `testnet_block_reason`, `testnet_last_bar:symbol:tf`, límites y equity inicial. Los logs usan la tabla existente con eventos `testnet.*`.
- API autenticada y mutaciones con CSRF: `GET /api/testnet`, `POST /api/testnet/connect`, `POST /api/testnet/refresh`, `DELETE /api/testnet`, `PATCH /api/testnet/settings`, `POST /api/testnet/start|stop|close-all|reconcile`. `close-all` exige `{"confirm": true}`.
- La interfaz es la vista **Testnet**. El chip superior y la etiqueta de la barra lateral cambian a TESTNET mientras está armado o con posición; si está desarmado vuelve a DEMO. La vista tiene saldo/posiciones del exchange, control, límites, posición local protegida, historial estimado y registro. Funciona en tema claro/oscuro y móvil.

## Protecciones, incertidumbre y recuperación

- **Pre-armado:** se exige `position_mode=ONE_WAY`, sin posiciones ni órdenes abiertas, reglas del símbolo disponibles, saldo ficticio positive y configuración sin BE. El apalancamiento es el máximo configurado (`apal`); el margen solicitado es cruzado. El tamaño respeta riesgo % y tope de apalancamiento, redondeando hacia abajo al paso del símbolo.
- **Stop Loss / Take Profit:** ambos closePosition, lado contrario a la entrada, `workingType=MARK_PRICE`, ID determinista por operación. Si el fill real queda fuera de los niveles previstos o una protección falla/no aparece como abierta, el adaptador intenta cerrar de emergencia la posición real con reduceOnly y confirmar plano.
- **Respuestas inciertas:** un timeout de envío no reenvía ciegamente. Consulta la orden por `clientOrigId`; si no puede confirmar, lanza estado incierto y bloquea nuevas entradas. Si el cierre de emergencia no confirma, el estado queda bloqueado para revisión manual.
- **Reinicio:** al arrancar con credenciales Testnet, el servicio reconcilia. Con posición y ambas protecciones sigue su gestión; si falta una protección intenta cerrar de emergencia y bloquea. Si el exchange tiene actividad no registrada, bloquea las entradas. El bloqueo exige corregir en Testnet y **Reconciliar**.
- **Cierre por SL/TP del exchange:** el bucle consulta la posición y las órdenes; si detecta que el exchange cerró por la orden local de SL o TP, registra el trade usando su precio de ejecución. Si desaparece la posición sin SL/TP identificable, bloquea por `external_close_unknown`.
- **Tiempo máximo:** si la posición supera `maxHoras` de su snapshot, envía cierre reduceOnly por el adaptador y registra `Tiempo máx.`.
- **Límites diarios:** PnL neto local del día UTC = bruto − comisión configurada estimada. Se revisa antes de nuevas entradas. Si el límite se alcanza, se registra y se omiten señales nuevas; las posiciones existentes siguen protegidas.

## Limitaciones explícitas de 0.5.0

- **Break-even automático no está habilitado en Testnet.** El motor SMC puede usar `usarBE` en Demo, pero `Iniciar Testnet` se rechaza con `testnet_be_unsupported` si esa opción está activa. Hay que desactivarla en Parámetros para armar Testnet. Mover stops requiere una operación de reemplazo segura que aún no se implementó.
- El historial `testnet_trades` calcula PnL/R bruto menos comisión configurada y no incluye funding, slippage real ni otras comisiones del exchange. El saldo y PnL no realizado autoritativos son los que devuelve Testnet en la tarjeta de cuenta.
- No hay envío de eventos SSE específico de Testnet: la vista consulta `/api/testnet` cada ~3 s. 
- El número de límites por día usa el día UTC; es una medida de seguridad local, no una afirmación fiscal.
- No se implementó todavía gestión de fills parciales más allá del adaptador (que usa la cantidad real de la posición), cancelación/reemplazo individual ni transferencias, depósitos o retiros.

## Verificación

- **Pruebas del adaptador** `tests/test_testnet_execution.py` (12): reglas reales, cantidad/riesgo, largo/corto, apalancamiento/cruzado, SL/TP closePosition, fallo de protección con cierre de emergencia, fallo de emergencia incierto, timeout con orden aceptada sin duplicar, timeout sin aceptación sin reenviar, cierre manual idempotente, recuperación, Hedge/cuenta con posición.
- **Pruebas de servicio/API** `tests/test_testnet_service.py` (8): cifrado separado DPAPI, CSRF, start/stop/desconexión, límites, señal→posición protegida, cierre manual, detección de SL del exchange, salida por tiempo máximo, reinicio con posición protegida/no protegida, bloqueo por riesgo, BE rechazado, y feed nuevo: **no opera señales históricas** y solo entra con una vela nueva cerrada.
- **Suite total: 48 pruebas superadas.**
- **Edge/Playwright con exchange simulado:** conectar, limpiar inputs, saldo, límites, armar, ver posición con SL/TP, tema claro/oscuro, Cerrar todo con confirmación y trade registrado, Detener y Desconectar; móvil 390 px sin overflow. Sin errores JS.
- **Testnet público real:** se descargaron 19 velas cerradas de BTCUSDT y recientes de 1m con `base_url=TESTNET_BASE`; tick/step/mínimos reales verificados. No se usó todavía una API key Testnet válida ni se envió orden real de prueba.

## Siguiente paso real

1. Crear/usar una cuenta en el sitio oficial de Binance Futures Testnet y obtener API key + secret de **ese** entorno.
2. En DesDiBot → Testnet, conectar las credenciales y confirmar que el saldo ficticio y las posiciones se leen del exchange.
3. Hacer una prueba controlada: armar, esperar una señal real (puede tardar muchas velas), observar que la primera orden cree posición y dos protecciones, y comprobar el log y el exchange. No forzar señales ni usar la API real.
4. Si el exchange rechaza el formato de alguna orden protectora, el estado debe quedar bloqueado/plano; diagnosticar con logs y pruebas simuladas antes de reintentar. Nunca deshabilitar la protección obligatoria para “probar”.
5. Solo cuando Testnet real esté validado se podría planificar la siguiente fase de dinero real, con nueva autorización explícita y límites conservadores. El modo real sigue bloqueado.
