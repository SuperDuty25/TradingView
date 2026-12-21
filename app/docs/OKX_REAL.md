# OKX Cuenta Real · ejecución con dinero real (v0.10.0)

> Esta guía describe la pestaña **OKX Real**. No confundir con **OKX BT**, que usa OKX Demo y dinero ficticio.

## Qué está implementado

- Cliente de órdenes reales OKX `OkxLiveClient`: **no envía** `x-simulated-trading`.
- Servicio `OkxLiveTradingService` aislado del Demo: tablas SQLite `okx_live_credentials`, `okx_live_position`, `okx_live_trades`, `okx_live_entry_snapshots`; claves y logs propios.
- Validación al conectar: la API debe devolver permiso `trade` además de lectura. Si falta, rechaza y **no guarda** la credencial.
- Posición en modo neto, margen cruzado, una sola posición. Rechaza armar si hay posiciones SWAP u órdenes pendientes ajenas.
- Entrada a mercado con protección OCO de Stop Loss y Take Profit. Si el OCO no se confirma, intenta cierre de emergencia; si tampoco puede confirmarlo, bloquea y avisa.
- Reconciliación de arranque: si había una posición real registrada, el proceso sigue gestionándola con su OCO.
- **Desarme al reiniciar:** las entradas nuevas nunca se reanudan automáticamente tras reiniciar el backend. Aunque `okx_live_okx_enabled` estuviera en 1, el servicio lo pasa a 0 y pide volver a pulsar Armar Real.
- Límites propios: pérdida diaria en USDT reales (por defecto 5) y máximo de operaciones diarias (por defecto 3). Ambos editables y persistentes. Se miden sobre PnL local estimado; el saldo real autoritativo es el de OKX.
- Captura SVG automática al confirmar la entrada real, en tabla propia y con endpoint autenticado `/api/okx-live/snapshots/...`.
- Confirmación explícita doble en la UI: casilla al conectar + diálogo adicional antes de armar. El backend exige `confirm_real: true`.
- Cierre manual real `reduceOnly` con confirmación. Desconectar solo borra credenciales locales; no cancela órdenes en OKX.
- **No existe ninguna ruta de retiros, transferencias ni depósitos.** El bot no puede retirar fondos.

## Antes de usar dinero real

1. Entra a tu cuenta real OKX → API → crea/edita una API **solo para este bot**:
   - Permisos: **Consultar + Hacer trading**.
   - **No activar Retirar/Withdraw ni Transferencia.**
   - Permite los mercados **SWAP/perpetuos** y las criptos que usarás (BTC/ETH).
   - Si puedes, restringe por IP. No pegues claves en chats, capturas ni archivos del repo.
   - Si usas una subcuenta dedicada, mejor.
2. Configura la cuenta OKX real en **modo de posición neto** y margen cruzado. No tengas otras posiciones SWAP ni órdenes SWAP pendientes cuando conectes/armes. DesDiBot rechaza la cuenta si no está limpia, para no tocar posiciones ajenas.
3. Deposita en la cuenta de futuros solo el capital que puedas permitirte perder. Recuerda que el apalancamiento alto aumenta el nocional y las comisiones, aunque el riesgo se limite con el tamaño.
4. En **Parámetros**, revisa estrategia, riesgo (`riesgoPct`), apalancamiento, `usarBE` debe estar desactivado, y duración máxima. La estrategia puede perder: los resultados históricos no garantizan nada.
5. En la nueva pestaña **OKX Real**, ingresa API Key, Secret y Passphrase reales. La app valida permiso trade y guarda cifrado.
6. Ajusta **límite de pérdida diaria** y **máximo de operaciones/día**. Con riesgo 0,1 % cada Stop Loss ronda 0,1 % del capital; no pongas límites incompatibles con tu plan.
7. Pulsa **Armar con dinero real** y confirma el diálogo. A partir de la siguiente vela cerrada con señal válida podrá enviar una orden real a mercado y su OCO.

## Durante la operación

- El bot solo opera con **velas cerradas nuevas** de la temporalidad configurada; no entra por una señal histórica.
- Una posición se cierra por TP/SL de OKX, por el cierre por tiempo si `maxHoras > 0`, o por **Cerrar todo real**. Con `maxHoras = 0` no hay cierre automático por tiempo.
- El precio real de fill puede diferir del teórico por spread/deslizamiento. Las comisiones reales son las de tu cuenta; el PnL local es una estimación y puede no coincidir exactamente con el saldo real (funding, comisiones reales, impuestos). Consulta siempre OKX como autoridad.
- **Detener entradas** no cierra la posición abierta; sigue gestionándola con su OCO. **Cerrar todo real** envía un cierre `reduceOnly` a mercado y pide confirmación.
- El bot se presenta como un solo proceso. No lo ejecutes simultáneamente en PC y Railway sobre la misma cuenta real. Railway puede dormirse: no sirve para operar si se duerme.
- Al reiniciar el backend, las entradas nuevas quedan desarmadas. Si había una posición real abierta, se sigue gestionando; revísala también en OKX.

## Verificación y límites

- Si la cuenta no está en modo neto o tiene posiciones/órdenes SWAP ajenas, el servicio no se arma.
- Si la API no tiene permiso trade, no se guarda.
- Si una orden de entrada o un OCO queda en estado incierto, el bot bloquea nuevas entradas para evitar duplicados y pide reconciliación.
- La salida por captura es un SVG generado en servidor; nunca bloquea una orden si falla.
- Los tests automáticos usan un exchange simulado; **la primera orden real mínima debe hacerse cuando el usuario lo decida y con supervisión**, idealmente con fondos pequeños.
- Esta implementación no garantiza rentabilidad. La decisión de parámetros y capital es del usuario.

## Endpoints (todos autenticados; mutaciones con CSRF)

- `GET /api/okx-live` estado real.
- `POST /api/okx-live/connect`, `/refresh`, `/start` (body `{"confirm_real": true}`), `/stop`, `/close-all` (`{"confirm": true}`), `/reconcile`.
- `PATCH /api/okx-live/settings` límites.
- `DELETE /api/okx-live` desconectar (solo permitido sin entradas armadas ni posición).
- `GET /api/okx-live/snapshots/{id}` captura autenticada.