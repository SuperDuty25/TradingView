# Cuenta real, depósitos y retiros

## Estado actual en DesDiBot 0.4.0

- **Demo · Paper está activo:** 200 USDT simulados, precios públicos reales de Binance USDⓈ-M y ninguna orden real.
- **Cuenta real · solo lectura está disponible en Parámetros.** Puedes introducir una API key y su secret directamente en el backend local; se cifran con Windows DPAPI y se usan solo para consultar saldo, posiciones y órdenes abiertas. DesDiBot no tiene métodos para crear órdenes y **el modo de ejecución Real sigue bloqueado** (`409 real_not_ready`).
- **DesDiBot no mueve dinero fiduciario** ni ejecuta depósitos o retiros. Esas operaciones pertenecen a Binance y requieren tu acción autenticada en la app o web oficial del exchange.

Este documento explica el proceso general y las barreras de seguridad. Los nombres exactos de menús, redes, mínimos, comisiones y disponibilidad pueden variar por país y cambian con Binance; confirma siempre en tu cuenta oficial.

## Cómo se financiaría una cuenta de futuros USDⓈ-M

1. **Cuenta y habilitación:** necesitas una cuenta Binance verificada y con acceso a futuros USDⓈ-M permitido para tu perfil y jurisdicción. Los futuros apalancados son productos de alto riesgo; pueden perderse pérdidas superiores al margen asignado según el modo de margen y las condiciones del exchange.
2. **Obtener USDT:** deposita USDT desde otra wallet/exchange o compra USDT en Binance. Para un depósito externado elige **red y memo correctos**; enviar por una red equivocada puede perder los fondos. Empieza con un importe pequeño de prueba, comprueba la dirección y espera las confirmaciones necesarias.
3. **Llevar USDT a la billetera de futuros:** en Binance, transfiere internamente desde Spot (o Funding) hacia **USDⓈ-M Futures / Derivados USDⓈ-M**. Un saldo en Spot no es automáticamente tu margen de futuros. No es una comisión de DesDiBot ni lo hace el bot.
4. **Revisar el modo de margen:** el diseño acordado es **margen cruzado** y capital total de **200 USDT**. En cruzado el colateral y el riesgo se comparten a nivel de cuenta; la liquidación no depende solo de una posición aislada. No copies los 200 USDT a una segunda cuenta ni los interpretes como margen por operación.
5. **Conectaría recién una fase posterior:** cuando exista modo real, debería verificarse que el saldo disponible en la billetera de futuros coincide con lo que la app mostrará como capital real. Mientras tanto, cualquier depósito que hagas en Binance es ajeno a la simulación de DesDiBot y la app seguirá mostrando 200 USDT de paper.

## Cómo se retiraría

1. En DesDiBot, **detén las entradas** y usa la acción separada **Cerrar todo** si hubiera una posición real abierta en la futura versión. En el exchange, cancela también órdenes pendientes.
2. Comprueba que no quedan posiciones ni pérdidas/gastos pendientes de liquidar. El margen disponible puede no estar inmediatamente disponible por requisitos de margen o liquidación.
3. En Binance, transfiere USDT desde la billetera **USDⓈ-M Futures** de vuelta a Spot o Funding.
4. Desde Binance, retira USDT a tu wallet o cuenta bancaria/otro exchange por el canal permitido. Verifica red, dirección, etiqueta/memo, comisiones y límites; completa 2FA y whitelist de retiro si la tienes.
5. **DesDiBot nunca necesitaría ni debería tener permiso de retiro.** No se debe depender de que el bot “devuelva” el dinero: el dinero se retira desde Binance.

## Crear la API key y conectar en modo lectura

1. Entra en Binance con tu cuenta verificada y abre **Perfil → Gestión de API**. Los nombres pueden variar según país o versión.
2. Crea una API key «generada por el sistema», con un nombre como `DesDiBot Solo Lectura`. Completa la verificación de seguridad.
3. Activa la lectura de información. **No actives Retiros, transferencias internas ni permisos innecesarios.** Para consultar la cuenta USDⓈ-M, Binance puede exigir habilitar también Futuros; si lo hace, la clave tendrá capacidad de trading en el exchange aunque DesDiBot no llame a órdenes. Decide informado si aceptas eso; una clave solo de lectura estricta podría no ser suficiente para este endpoint.
4. Si tienes una IP fija de confianza, puedes restringir la API key a esa IP. El API Secret suele mostrarse una sola vez; trátalo como una contraseña.
5. En DesDiBot: **Parámetros → Cuenta real**, pega API Key y API Secret en los campos locales y marca la confirmación de solo lectura. Pulsa **Validar y conectar**.
6. DesDiBot consulta primero el reloj de Binance y luego `GET /fapi/v2/account` y `GET /fapi/v1/openOrders` con firma HMAC. Solo guarda la clave si ambas consultas de cuenta funcionan; un rechazo de permisos no guarda nada. Muestra el saldo, las posiciones y las órdenes abiertas existentes sin modificarlas.

**Protección de credenciales:** el API Key y el API Secret se cifran por separado con Windows DPAPI en el ámbito del usuario de Windows actual y se guardan en SQLite. No se devuelven al frontend, no van a localStorage, logs, repositorio ni configuración visible; el panel solo muestra los últimos cuatro caracteres de la API Key y una huella. Para consultar de nuevo el backend descifra en memoria y vuelve a pedir los datos. «Desconectar y borrar» elimina las credenciales locales. Si mueves la base a otro usuario de Windows, no podrá descifrarlas.

No pegues API keys, secretos, contraseñas, códigos 2FA ni frases semilla en el chat, capturas o correo. El formulario de **Cuenta real** es local y está protegido por la sesión del panel; si lo abres desde el móvil mediante Tailscale, la transmisión va cifrada por HTTPS.

El flujo v0.3.0 se validó con un cliente Binance simulado y pruebas DPAPI; falta que el usuario cree su API key real. Si Binance la rechaza, leer el mensaje local (clave incorrecta, permisos, IP o sincronización horaria) y no asumir que quedó conectada.

## Qué falta antes de habilitar el botón Real

El endpoint `GET /api/mode` enumera estos bloqueos y el modal de la interfaz los muestra:

1. **Adaptador de órdenes USDⓈ-M:** crear/conciliar órdenes, cantidades y precios con filtros reales del símbolo, idempotencia, reintentos y manejo de desincronizaciones.
2. **Credenciales de trading verificadas:** la v0.3.0 ya almacena de forma cifrada credenciales para lectura; para ejecutar faltarían una clave con permiso de trading autorizado, políticas de mínimo privilegio y rotación, y el adaptador que las use. Haber conectado lectura no marca `ready=true` para órdenes.
3. **Modelo de riesgo real:** funding, mark price, margen cruzado, requisitos de mantenimiento por tiers, liquidación, comisiones reales, slippage y protección SL/TP en el exchange. El paper actual no modela esos aspectos.
4. **Validación y autorización:** reconciliación contra el exchange, pruebas de fallos/reinicio, límites de pérdida, y tu confirmación explícita para pasar de Demo a Real. Cambiar de modo nunca debe transferir fondos ni usar automáticamente el saldo de Demo.

La opción de modo ya existe y deja claro el estado. No se debe presentar `Cuenta real` como conectada hasta completar y probar esos puntos.
