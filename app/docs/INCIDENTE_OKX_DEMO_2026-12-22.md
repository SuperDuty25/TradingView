# Incidente OKX Demo — 21/22 de diciembre de 2026

## Conclusión

La operación fue un **corto real de OKX Demo Trading con dinero ficticio**, no una operación de la cuenta real. La alerta «La posición OKX Demo observada no coincide con la registrada» fue un **falso positivo del código de DesDiBot**, no una modificación ajena de la cuenta. El OCO de Stop Loss sí estaba activo en OKX y fue el exchange quien cerró la posición.

El saldo autoritativo de OKX Demo pasó de **49.593,601712 USDT** antes de la entrada a **49.044,799025 USDT** después del cierre: una pérdida realizada de **−548,802687 USDT**. El panel de la versión 0.15.1 mostró **−407,33 USDT**, porque tomó como salida el cierre de una vela anterior y no la ejecución real del cierre.

## Cronología (America/Caracas, UTC−4)

| Hora local | Hecho comprobado | Fuente |
|---|---|---|
| 21-dic 21:05:02.958 | Venta de entrada por 77 contratos = 0,77 BTC de BTC-USDT-SWAP a 44.841,78 USDT. | Orden de OKX `4207695673058127873`; historial de posiciones |
| 21-dic 21:05:03.368 | OKX crea el OCO `4207695686848999425`: SL 45.476,20 mark, TP 42.900,30 mark, 77 contratos, `reduceOnly=true`. | Historial de algo de OKX |
| 21-dic 21:05:03.752 | DesDiBot registra `okx.trade_open`, con `contracts=77.0`, `side=−1`, entrada 44.841,78. | SQLite de producción, log 2672 |
| 21-dic 21:05:07.747 | Primer `okx.blocked` / `position_mismatch`, 4,0 s después de abrir. | Log 2673 |
| 21-dic 22:33:19.170 | Último de **1.531** bloqueos idénticos. El sondeo medio fue de 3,458 s. | Logs 2673–4203 |
| 21-dic 22:33:20.711 | El OCO se ejecuta: `state=effective`, `actualSide=sl`, `actualSz=77`. OKX cierra con una compra de mercado `reduceOnly`; precio medio de cierre **45.509,335205**. | Algo, orden de cierre `4207873436184473601`, historial de posiciones |
| 21-dic 22:33:22.632 | DesDiBot detecta que ya no hay posición y registra el cierre con 45.325,70 y −407,33 USDT. | SQLite de producción, log 4204 |
| 22-dic 00:12:19.249 | Tras la reconciliación, DesDiBot registra cuenta sin posiciones ni órdenes y limpia el bloqueo. El bot permanece detenido (`enabled=false`). | Log 4205; estado actual de `/api/okx` |

## Dos defectos distintos

### 1. Falso desajuste de posición en cualquier corto

Después de la entrada, el registro local guarda la **magnitud** de los contratos (`contracts=77.0`) y la dirección por separado (`side=−1`). En modo neto, OKX devuelve el tamaño firmado: `pos=−77` para el corto. El monitor comparaba directamente `−77` con `77`, obtenía una diferencia de 154 y bloqueaba la cuenta, aunque la dirección y el tamaño real coincidían.

La comprobación de dirección sí interpretaba el signo correctamente; la de tamaño no tomaba valor absoluto. Los largos no se veían afectados porque OKX los devuelve con signo positivo. El mismo servicio base es heredado por el ejecutor OKX de cuenta real, por lo que el defecto también habría afectado cortos con dinero real; no se usó ni modificó ninguna credencial real en esta investigación.

### 2. El cierre local usaba una vela, no el fill

Al desaparecer la posición, el bot consultaba el OCO pero no obtenía el precio de ejecución. Usaba como salida el último cierre de vela de 5 minutos disponible (`45.325,70`, cierre de las 22:25). El cierre de mercado ocurrió a las 22:33:20.711 con precio medio **45.509,335205**. La vela de las 22:33 aún no había cerrado cuando el bot detectó la posición plana.

Con el precio real y la comisión configurada de 0,05 % por lado:

| Concepto | Valor |
|---|---:|
| Cantidad equivalente | 0,77 BTC |
| Precio de entrada | 44.841,78 USDT |
| Precio medio de cierre | 45.509,335205 USDT |
| Pérdida bruta | −514,017508 USDT |
| Comisión entrada | 17,264085 USDT |
| Comisión cierre | 17,521094 USDT |
| Comisiones totales | 34,785179 USDT |
| **Pérdida neta realizada en OKX** | **−548,802687 USDT** |
| Riesgo planificado (`|entrada−SL| × 0,77`) | 488,5034 USDT |
| **R múltiplo efectivo** | **−1,123437** |
| Valor que mostró DesDiBot 0.15.1 | −407,33288 USDT; R −0,833838 |
| Pérdida subestimada | 141,469808 USDT |

El saldo coincide con las órdenes y el historial de posiciones: 49.593,601712 − 548,802687 = 49.044,799025 USDT. La comisión local calculada con el precio medio real coincide con la comisión efectivamente cobrada por OKX (diferencia inferior a 0,000001 USDT).

El stop estaba en 45.476,20 sobre precio mark. La ejecución a mercado promedió 45.509,335205, **33,135205 USDT por encima del nivel de disparo**: eso añadió 25,514108 USDT de pérdida frente al riesgo planificado. Es deslizamiento adverso de una orden a mercado, no una prueba de que el SL no existiera. El bot no envió el cierre; el `clOrdId` de la orden de cierre lo generó OKX a partir de su OCO.

### 3. Por qué el registro se llenó de mensajes iguales

`_block()` deshabilitaba nuevas entradas pero no evitaba registrar de nuevo el mismo estado. El bucle seguía consultando mientras existía una posición —necesario para detectar su cierre— y cada sondeo llamaba otra vez a `_monitor_position()` y a `_block()`. Resultado: **1.531 entradas `okx.blocked`**, una cada ~3,46 s durante casi 88 minutos, que además desplazaron los eventos anteriores de la ventana visible de 1.000 logs.

El bloqueo en sí fue conservador: no envió más órdenes mientras creía que había una inconsistencia, pero dejó de gestionar entradas. La posición ya estaba protegida en OKX por el OCO. La alerta que pidió reconciliar fue causada por el punto 1; el cierre y la pérdida no fueron causados por el OCO ausente ni por una intervención manual.

## Correcciones preparadas en v0.15.2

1. El monitor compara la **magnitud absoluta** observada con la registrada y conserva la dirección por separado. Un corto en net-mode con `pos=−77` frente al registro `contracts=77, side=−1` ya no genera bloqueo; un cambio real de dirección o tamaño sí lo genera.
2. `okx.blocked` se registra una sola vez por estado. Un nuevo episodio se registra tras reconciliar y volver a bloquear. El evento incluye contratos observados/registrados y lado registrado para diagnóstico.
3. Al detectar el cierre, el bot lee `GET /api/v5/account/positions-history` (solo lectura), empareja la posición por instrumento y `cTime` de apertura, y usa `closeAvgPx`, `uTime` y el `ordId` real de la orden de cierre del algo. Si esa lectura no está disponible, vuelve a la estimación anterior y deja el aviso explícito `okx.close_price_estimated`.
4. El PnL/R del historial sigue siendo una estimación local con la comisión configurada, pero ahora parte del precio medio real de cierre. En este incidente coincide al centavo con el realizado de OKX.

La suite completa queda en **89 pruebas verdes** (87 previas + 2 regresiones): un corto no se bloquea ni registra duplicados por el mismo estado; un cierre por OCO calcula PnL/R con el precio real del historial de OKX y guarda el `ordId` de cierre.

## Datos preservados y recomendación operativa

- **Actualización 0.18.1:** por pedido expreso del usuario, el registro histórico de producción se corrigió con los datos autoritativos reconsultados de `positions-history`: salida media **45.509,3352051948051948**, hora de salida **1797906800711** (02:33:20.711 UTC), bruto **−514,017508**, comisión **34,785179354**, realizado **−548,802687354 USDT**, R **−1,1234367813079704**. La fila ya no muestra −407,33 ni −0,83. El valor anterior quedó preservado literalmente en `okx_trade_corrections.before_json`, junto con `after_json`, fuente, nota y fecha; el evento visible `okx.trade_corrected` documenta el cambio. La revisión SVG ya usaba los valores reales.
- No se rearmó el bot, no se enviaron órdenes y no se cambiaron credenciales. La cuenta OKX Demo está plana, sin órdenes abiertas, y el bot está detenido. Los procedimientos de esta revisión fueron lecturas de estado e historial.
- La política antigua de **5 USDT fijos no era un tope por operación** y quedó reemplazada en v0.18.0 por los dos límites configurables de OKX: máximo de operaciones perdedoras/día y porcentaje del capital de referencia. Antes de cada entrada se reserva el peor caso planificado al SL más comisiones; un gap o deslizamiento de mercado sigue siendo un riesgo no acotable por el software.
- Tras corregir la pérdida a −548,802687354 y reconstruir el ancla con el saldo real, el capital de referencia es **49.593,60171208 USDT**, el tope del 5 % es **2.479,680085604 USDT**, la pérdida consumida es **548,8026873578 USDT (1,1066 %)** y el remanente **1.930,8773982462 USDT**. Hay **1 de 5 operaciones perdedoras**; ningún umbral está alcanzado. El bot permanece detenido manualmente, plano, con 0 órdenes y sin bloqueo; no se enviaron órdenes ni se cambiaron credenciales.

## Fuentes consultadas

- Página pública de Railway, despliegue activo 0.15.1; base SQLite de producción en `/data/smc_control.sqlite3` consultada en solo lectura por Railway SSH (`logs`, `okx_trades`, `meta`); `GET /api/okx` y `/api/health` desde la sesión ya abierta en Chrome.
- API privada de OKX Demo, consultas GET de solo lectura con las credenciales cifradas existentes: `/api/v5/account/balance`, `/api/v5/account/config`, `/api/v5/account/positions`, `/api/v5/account/positions-history`, `/api/v5/trade/orders-history`, `/api/v5/trade/orders-algo-history`, `/api/v5/account/bills`, `/api/v5/trade/fills-history`. No se imprimieron credenciales ni se ejecutó ningún POST en OKX.
- Código local verificado contra el desplegado por SHA-256: `okx.py`, `okx_service.py` y `api.py` coincidían antes del parche.
