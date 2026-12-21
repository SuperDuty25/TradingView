# Binance USDⓈ-M · Cuenta Real (DINERO REAL)

> No confundir con **Binance BT · Testnet** (dinero ficticio) ni con la consulta opcional de **solo lectura**. Esta guía aplica al ejecutor real que vive en **Binance → Cuenta Real**.

## Estado

- Servicio independiente `BinanceLiveTradingService` con tablas SQLite `binance_live_credentials`, `binance_live_position`, `binance_live_trades`.
- Cliente `BinanceLiveClient` con host oficial `https://fapi.binance.com`; las métricas de cuenta/posición y las órdenes reales usan firma HMAC SHA-256. No comparte credenciales, posición ni historial con Testnet, OKX o la consulta read-only.
- La conexión valida primero los permisos de la API (`/sapi/v1/account/apiRestrictions`): exige Futuros USDⓈ-M habilitado y rechaza claves con retiros habilitados. También exige que la cuenta pueda operar (`canTrade`). Si falla, no guarda credenciales.
- Antes de abrir exige cuenta en modo de posición **unilateral (ONE_WAY)**, margen cruzado, sin otras posiciones ni órdenes abiertas en USDⓈ-M.
- Entrada real a mercado y dos órdenes protectoras `STOP_MARKET` + `TAKE_PROFIT_MARKET` con `closePosition=true`. Verifica que ambas aparezcan abiertas. Si no puede confirmar protección, intenta cerrar de emergencia con `reduceOnly`; si tampoco confirma, bloquea y exige reconciliación.
- Reconciliación de reinicio y desarme de nuevas entradas: las entradas reales nunca se reanudan solas tras reiniciar. Una posición existente protegida se sigue gestionando; una posición sin protección confirmada se cierra de emergencia/bloquea según corresponda.
- Límites propios iniciales: **5 USDT de pérdida diaria real** y **3 operaciones reales/día**, editables en la pestaña. El PnL local es estimado; el saldo autoritativo es el de Binance.
- UI: cuenta real, control, límites, posición actual, eventos reales e historial local de operaciones cerradas. La conexión de solo lectura anterior queda en un desplegable opcional independiente.
- No hay funciones de retiro, transferencia ni depósito. El bot nunca puede retirar fondos.
- **Aún no se ha probado con una orden real en Binance**; las pruebas son con exchange simulado y cubren permisos, aislamiento, confirmación, entrada, protección, cierre y desarme al reiniciar. La primera prueba real debe ser mínima y supervisada.

## Preparar Binance real

1. Entra a Binance → API Management. Crea una API dedicada para DesDiBot.
2. Activa **Lectura y Trading** y el permiso de **Futuros USDⓈ-M**. **No actives retiros ni transferencias.** Si puedes, restringe la API por IP.
3. En tu cuenta real de Futuros USDⓈ-M configura **modo unilateral (One-way)** y **margen cruzado**. Cierra otras posiciones/órdenes USDⓈ-M antes de armar.
4. Deposita en la cuenta de Futuros solo el capital que puedas permitirte perder.
5. En **Parámetros** revisa estrategia, riesgo, apalancamiento, SL/TP y duración. `usarBE` debe estar desactivado.
6. Entra a **Binance → Cuenta Real** y pulsa **Conectar API real de Binance**. Ingresa API Key y Secret reales, lee los requisitos y marca la confirmación de dinero real.
7. Ajusta los límites de pérdida/operaciones reales y pulsa **Armar con dinero real**. Confirma el diálogo. La próxima señal válida en una vela cerrada podrá enviar una orden real a mercado y su protección.

## Operar y frenar

- **Detener entradas** deja de buscar nuevas entradas, pero conserva la gestión de la posición real abierta.
- **Cerrar todo real** cancela las protecciones y envía un cierre `reduceOnly` a mercado; pide confirmación.
- **Desconectar** solo borra credenciales locales y únicamente se permite con el bot detenido y sin posición. No cancela nada en Binance.
- El gráfico del Resumen dibuja la posición de Binance Real con entrada, SL, TP y zonas de riesgo/beneficio, usando velas públicas Binance.
- Si cae la conexión o una orden queda incierta, el bot bloquea nuevas entradas y requiere reconciliar. Revisa siempre la cuenta real en Binance.

## Límites de esta entrega

- No incluye transferencias, depósitos ni retiros.
- No incluye cuentas de portafolio multi-activo, modo Hedge ni otros productos Binance: solo USDⓈ-M perpetuos en cuenta estándar, modo unilateral, margen cruzado.
- Las capturas SVG automáticas de entrada están disponibles por ahora solo para OKX; Binance BT/Real guardan posición, eventos y trades estimados.
- No promete rentabilidad. La estrategia y el capital son decisión del usuario.