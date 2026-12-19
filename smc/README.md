# SMC Pro: estructura, liquidez, Order Blocks e ineficiencias

Este paquete tiene dos scripts de Pine Script v6 que comparten **el mismo motor y las mismas reglas**:

| Archivo | Uso |
|---|---|
| `SMC_Pro_Indicador.pine` | Muestra en el gráfico la estructura, la liquidez, los OB, los FVG, las señales, las alertas y un panel. |
| `SMC_Pro_Estrategia.pine` | Ejecuta el backtest con capital de 200 $, tamaño por riesgo, apalancamiento máximo x10 y cierre a las 48 h. |

Configuración de partida: **gráfico de 15m con sesgo y OB en 4H**, para BTC, acciones y forex.

---

## 0. Lo primero: el panel "¿HAY OPORTUNIDAD?"

No hace falta entender los conceptos técnicos para usarlo. El panel (arriba a la derecha) te dice en palabras normales qué está pasando y qué hacer:

| Estado | Qué significa | Qué hacer |
|---|---|---|
| ⚪ **SIN OPORTUNIDAD** | El precio no está en ninguna zona interesante. | Nada. Esperar. |
| ⏳ **POSIBLE LONG / SHORT** | El precio llegó a una zona de compra o de venta, pero falta la confirmación. | **No entrar todavía.** Esperar. |
| 🟢 **ABRIR LONG** / 🔴 **ABRIR SHORT** | Se cumplen todas las reglas. | Abrir la operación con la **Entrada**, el **Stop** y el **Objetivo** que muestra el panel. |
| 📈 / 📉 **LONG / SHORT ABIERTO** | Hay una operación en curso. | Mantenerla sin mover el stop ni el objetivo, salvo cuando el panel diga que ya está en break-even. |
| ⚠ **ZONA TOCADA, CONTRA TENDENCIA** | El precio tocó una zona, pero la tendencia de 4H va al revés. | No operar. |

Además, el panel muestra:
- la **tendencia de 4H**, que te dice si buscar LONG o SHORT;
- la **zona de compra** y la **zona de venta** más cercanas;
- **avisos** cuando una señal se descartó y por qué.

**Modo simple** (activado por defecto en el indicador): solo dibuja las zonas de compra y venta de 4H, las señales y el panel. Para ver todos los dibujos técnicos, desactívalo en ⚙ → Entradas → *MODO SIMPLE*.

Para no tener que mirar el gráfico todo el rato, crea una alerta con *"Cualquier llamada de alert()"*. Te avisará en el móvil cuando aparezca **ABRIR LONG** o **ABRIR SHORT**, con la entrada, el stop y el objetivo.

---

## 1. Definiciones exactas (lo que el código hace de verdad)

### Estructura
- **Swing alto o bajo:** se usa `ta.pivothigh` o `ta.pivotlow` con longitud *N*. Un swing es la vela más alta (o más baja) entre las *N* velas anteriores y las *N* siguientes, así que **se confirma *N* velas después**.
- **BOS:** una vela **cierra** por encima del último swing alto (o por debajo del último swing bajo) a favor de la tendencia actual.
- **CHoCH:** es la misma ruptura, pero **en contra** de la tendencia anterior. Es la primera señal de cambio.
- Las mechas no rompen estructura. Solo cuentan los cierres.

### Liquidez
- Cada swing confirmado se guarda como un **pool de liquidez**: BSL por encima de los máximos y SSL por debajo de los mínimos. Se guardan como máximo 40 por lado.
- Un pool queda **tomado** cuando el precio lo supera con la mecha o con el cuerpo. En ese momento se elimina de la lista.
- **Barrido (✕ BSL / ✕ SSL):** la mecha toma el nivel pero la vela **cierra de vuelta** al otro lado.
- **EQH y EQL:** un swing nuevo queda a ≤ *tolerancia × ATR(14)* de un pool que sigue sin tomar.

### Ineficiencias (FVG)
- **FVG alcista:** `low > high[2]`. **FVG bajista:** `high < low[2]`.
- Hay un filtro de tamaño mínimo de 0,25 × ATR(14) por defecto, para descartar huecos irrelevantes.
- La línea punteada central es el **CE (Consequent Encroachment)**, es decir, el 50% del hueco.
- El hueco se recorta a medida que se rellena. **Solo se invalida cuando una vela cierra al otro lado.**

### Order Block (con tus reglas)
Un OB se crea **únicamente** cuando hay una ruptura de estructura (BOS o CHoCH) y además:
1. **La vela del OB** es la última vela opuesta del tramo, en concreto la de mínimo más bajo (en el caso alcista), entre el swing roto y la ruptura. Su rango es la **vela completa con mechas**.
2. **Hay FVG en el desplazamiento:** existe al menos un FVG a favor entre la vela del OB y la ruptura.
3. **Hubo toma de liquidez previa:** dentro del mismo tramo (después del swing que se rompe) el precio tomó un pool del lado contrario.
4. **Mitigación:** el OB se invalida **solo cuando una vela cierra al otro lado** (por debajo del mínimo en un OB alcista).

Puedes desactivar las condiciones 2 y 3 desde los inputs para comparar resultados.

---

## 2. Modelo de entrada (tu modelo, convertido en reglas)

**Largo** (el corto es exactamente al revés):

1. **Sesgo 4H alcista:** el último quiebre en 4H fue alcista. Se puede desactivar.
2. Existe un **OB alcista 4H válido**, que es el más reciente.
3. En 15m, el precio **toca el 50% del OB** (`low <= 50%`) sin cerrar por debajo de su base. El setup queda **ARMADO**.
4. Antes de 48 velas (12 h) aparece un **CHoCH alcista en 15m**. Ahí está la **SEÑAL**, con entrada a mercado al cierre de esa vela. En el backtest la orden se llena en la apertura de la vela siguiente.
5. **SL:** la base del OB 4H menos 0,2 × ATR(14) de 15m.
6. **TP:** se elige según el modo.
   - *3R fijo:* entrada + 3 × riesgo.
   - *Siguiente liquidez:* el pool BSL sin tomar más cercano que dé al menos el R:B mínimo (2R). Si no hay ninguno, usa 3R.
   - *Más conservador* (por defecto): el **más cercano** entre 3R y esa liquidez. Es la traducción literal de *"buscar 3R o la siguiente liquidez, lo más seguro"*.
7. **Filtros:**
   - Se descarta la operación si el R:B no llega al mínimo.
   - Se descarta si el stop queda más allá del 80% de la distancia aproximada de liquidación (100 % / apalancamiento).
8. **Un solo trade por OB.** Después de operar un OB, no se vuelve a usar. Se puede cambiar con *Operaciones máximas por OB* (1–3).
9. **Cierre forzado** a las 48 h si no se tocó ni el SL ni el TP.

**Nota medida (backtest de 8 años, ver sección 8):** con los modos de TP actuales, el filtro de R:B mínimo nunca descarta nada, porque el TP siempre queda a ≥ 2R por construcción. El filtro de liquidación con x5 tampoco se activó ni una vez. No son errores, pero en la práctica no filtran.

### Opciones nuevas del modelo (por defecto = tus reglas originales)

| Opción | Valor por defecto | Alternativa |
|---|---|---|
| *Operaciones máximas por OB* | 1 | 2 o 3: si el OB sigue sin mitigar, se puede volver a operar. |
| *Nivel de toque para armar el setup* | 50% del OB | *Borde del OB*: basta con que el precio entre en el OB. El stop sigue detrás del OB. |

---

## 2b. Mejoras añadidas (todas opcionales y desactivables)

| Mejora | Qué hace exactamente | Valor por defecto |
|---|---|---|
| **Varios OB 4H activos** | Vigila hasta 3 OB válidos por dirección, del más reciente al más antiguo. El setup se arma con el más reciente cuyo 50% se toque y que aún no se haya operado. | 3 |
| **Premium / Discount** | Rango = máximo y mínimo del tramo actual de 4H (desde el último swing). Equilibrio = 50%. Con el filtro activo, el 50% de un OB alcista debe estar en *discount* (debajo del equilibrio) y el de uno bajista en *premium*. | Se dibuja; el filtro está apagado |
| **OTE (62–79%)** | Banda de retroceso de 0,62 a 0,79 del rango, del lado de la tendencia 4H. Con el filtro activo, el 50% del OB debe caer dentro de la banda. Es más estricto que premium/discount. | Se dibuja; el filtro está apagado |
| **Breaker Blocks (BRK)** | Cuando un OB del gráfico se mitiga por cierre, cambia de polaridad y pasa a borde discontinuo con la etiqueta *BRK*. Se invalida si vuelve a cerrar al otro lado. | Activado (visual) |
| **IFVG** | Lo mismo con los FVG: un FVG cerrado por el otro lado se convierte en *Inverse FVG* con su rango original. | Activado (visual) |
| **Killzones** | Sesiones en hora de Nueva York: Londres 02:00–05:00, Nueva York 07:00–10:00 y Asia 20:00–00:00 (apagada). Se pueden sombrear y usar como filtro de entrada. Los horarios son editables. | Se sombrean; el filtro está apagado |
| **Break-even** | Al llegar a 1R, el stop pasa a la entrada (con colchón opcional para comisiones). El indicador lo avisa con la etiqueta *SL → BE* y una alerta. | Apagado |

**El indicador ahora gestiona una "posición virtual"**: una operación a la vez, con TP, SL, BE y cierre a las 48 h. Así las señales que ves coinciden con las que opera la estrategia y además recibes alertas de gestión.

**Por qué los filtros vienen apagados:** cada filtro reduce el número de operaciones. Primero haz el backtest **sin** filtros como referencia. Después activa uno cada vez (P/D, OTE, killzones, BE) y quédate solo con los que mejoran el resultado **fuera de muestra**.

Breakers e IFVG son solo visuales y **no** generan entradas en esta versión.

---

## 3. Longitud de pivote (no la sabías, aquí va la explicación)

Es el número de velas a cada lado que necesita un swing para considerarse confirmado.

| Valor | En 15m | En 4H | Efecto |
|---|---|---|---|
| 3 | confirma en 45 min | confirma en 12 h | Más estructura, más señales y más ruido. |
| **5 (defecto)** | 75 min | 20 h | Equilibrio habitual como punto de partida. |
| 8–10 | 2–2,5 h | 32–40 h | Solo estructura mayor y menos señales. Con trades de 2 días como máximo puede quedarse corto. |

No hay un valor "correcto" universal. **Pruébalo en el backtest** (3, 5 y 8) por cada instrumento y quédate con el que mejor funcione **fuera de muestra**.

---

## 4. Gestión de riesgo y apalancamiento

- **Capital:** 200 $. **Riesgo por operación:** 1% del capital por defecto (2 $).
- **Tamaño:** `cantidad = (capital × riesgo%) / (entrada − SL)`, con un límite de `capital × apalancamiento / precio`.
- **El apalancamiento no cambia cuánto arriesgas** si el stop se respeta. Solo reduce el margen que bloqueas. Con x10, un movimiento de ~10% en contra liquida la posición. La cifra exacta depende del exchange y del margen de mantenimiento, por eso el filtro es **aproximado**.
- **Comisión por defecto:** 0,05% por lado y 2 ticks de slippage. **Ajusta las dos a tu broker o exchange**, porque en forex y acciones cambian mucho.
- **Acciones:** activa *"Cantidad en unidades enteras"*. Con 200 $ muchas acciones caras quedarán en 0 unidades y la operación no se ejecuta.

---

## 5. Cómo usarlo

1. En TradingView abre el **Editor de Pine**, pega `SMC_Pro_Indicador.pine`, guárdalo y añádelo al gráfico. Haz lo mismo con `SMC_Pro_Estrategia.pine`.
2. Pon el gráfico en **15m**. El panel avisa si la temporalidad del gráfico no es menor que la superior.
3. **Alertas:** crea una alerta con la condición *"SMC Pro → Cualquier llamada de alert()"*. Así recibes el mensaje con entrada, SL y TP. También están las alertas individuales de CHoCH, toque del 50% y barridos.
4. **Backtest:** abre el *Probador de estrategias*. Revisa el número de operaciones, el factor de beneficio, el drawdown máximo y la duración media.
5. **Panel de diagnóstico** (abajo a la izquierda, solo en la estrategia). Cuenta desde *Backtest desde*:
   - cuántos OB nuevos aparecieron en 4H;
   - cuántos setups se armaron, cuántos caducaron y cuántos se invalidaron;
   - cuántas confirmaciones hubo y **en qué filtro se descartó cada una** (sesgo, operación abierta, killzone, R:B o stop);
   - el **resultado medio por operación en R**, con su error estándar y su valor *t*.
   El resultado de cada operación es el beneficio que reporta TradingView dividido entre el riesgo en $ al abrirla. Con menos de 100 operaciones, el panel lo marca como muestra insuficiente.

### Cómo validar en serio
- Separa **en muestra** (por ejemplo 2024) y **fuera de muestra** (por ejemplo 2025). Optimiza solo con el primer periodo.
- Necesitas **muchas operaciones** (idealmente >100) antes de sacar conclusiones. Con pocas operaciones, el resultado es ruido.
- Prueba cada mercado por separado. BTC, forex y acciones se comportan distinto, y las acciones tienen huecos de apertura que pueden saltarse el stop.

---

## 6. Limitaciones conocidas (honestas)

- **SMC/ICT no tiene evidencia académica de ventaja estadística.** Este script define las reglas de forma objetiva para que **tú lo midas**. No garantiza resultados.
- De la temporalidad superior se vigilan como máximo **3 OB válidos** por dirección (los más recientes).
- El rango de premium/discount es el del tramo actual de 4H. Otras escuelas usan rangos distintos, como el día anterior o la semana.
- La posición virtual del indicador asume la entrada al cierre de la vela de señal. Si en una misma vela se tocan el SL y el TP, cuenta como **SL** (criterio conservador).
- Los swings se confirman con retraso (*N* velas). Es inevitable si no se quiere repintar.
- Los datos 4H se leen de la **vela 4H ya cerrada** (`[1]` + `lookahead_on`), así que **no repinta**. A cambio, el OB 4H aparece en 15m cuando cierra la vela 4H que lo confirma.
- La entrada del backtest se llena en la apertura de la vela siguiente a la señal, por lo que el R:B real puede diferir un poco del calculado.
- La cantidad de historial en 15m depende de tu plan de TradingView. Con el plan **Basic** son unas 5.000 velas (≈ 52 días de BTC). Con las reglas por defecto, la estrategia hace **unas 4 operaciones al año** (medido en la sección 8), así que en TradingView Basic **nunca** se llega a una muestra útil. Para validarla usa el backtest en Python.
- El código **no se ha compilado fuera de TradingView**. Si el editor marca algún error, copia el mensaje exacto y lo corrijo.

## 7. Cómo pegar el código desde un iPhone

La app de TradingView para iPhone **no** tiene editor de Pine. El código se pega desde la **web** (en Safari, en modo escritorio) o desde un ordenador. Una vez guardado, el script queda en tu cuenta y lo puedes usar en la app.

1. **Copia el código.** Usa la página con el botón "Copiar", o abre el archivo `.pine` en GitHub y pulsa el botón de copiar.
2. Abre **Safari** y entra en `tradingview.com/chart` con tu cuenta.
3. Pulsa **"aA"** en la barra de direcciones y elige **"Solicitar sitio web de escritorio"**.
4. En la parte inferior del gráfico abre la pestaña **"Pine Editor"** (Editor de Pine).
5. Borra el código de ejemplo: mantén pulsado dentro del editor, toca **"Seleccionar todo"** y borra.
6. Mantén pulsado y toca **"Pegar"**.
7. Pulsa **"Guardar"**, ponle nombre (por ejemplo *SMC Pro Indicador*) y luego **"Añadir al gráfico"**.
8. Repite los pasos 4 a 7 con la estrategia, en un script nuevo (menú del editor → *Nuevo* → *Estrategia*).
9. En la **app**: abre un gráfico, entra en **Indicadores**, busca la sección **Mis scripts** y añádelos. Pon el gráfico en **15m**.

Si el editor marca un error en rojo, toca la línea para ver el mensaje y mándamelo tal cual.

---

## 8. Backtest largo en Python y resultados medidos (2019-01 → 2026-10)

TradingView Basic no da historial suficiente. Por eso la carpeta [`../backtest/`](../backtest/) contiene una **réplica en Python de `SMC_Pro_Estrategia.pine`**, que se ejecuta con datos públicos de Binance (spot, 15m, 4H construido desde 15m). Reproduce:
- el motor de estructura, liquidez y OB;
- el uso de la vela 4H **cerrada**;
- el modelo de entrada;
- la ejecución del Probador: entrada en la apertura siguiente, recorrido intrabarra de stop/limit, comisión del 0,05% por lado, 2 ticks de slippage y cierre a las 48 h.

Es una **aproximación**. Los datos y algunos detalles internos de TradingView, como el desempate de `ta.pivothigh` con máximos iguales, pueden hacer que las operaciones no coincidan una a una.

Configuración común: 200 $, riesgo del 1%, apalancamiento máximo x5. "R" = beneficio neto / riesgo en $ de la operación. *t* = media de R dividida entre su error estándar. Con |t| < 2 no se puede distinguir el resultado del azar.

### Reglas por defecto (las tuyas)

| Mercado | Operaciones | Aciertos | PF | Neto | DD máx | Media por operación |
|---|---|---|---|---|---|---|
| BTCUSDT | 31 (≈ 4/año) | 41,9% | 0,62 | −5,7% | 8,8% | −0,19R ± 0,17 (t = −1,1) |
| ETHUSDT | 30 | 43,3% | 1,00 | +0,1% | 5,1% | +0,01R ± 0,22 (t = 0,0) |

Embudo en BTC: de **192 confirmaciones CHoCH dentro de un OB 4H, 160 (83%) se descartaron por el sesgo 4H**. 17 de las 31 operaciones se cerraron **por tiempo (48 h)** y solo 1 llegó al TP.

### Variantes (BTCUSDT, en muestra 2019–2022 / fuera de muestra 2023–2026)

| Variante | Ops IS | Media R IS | Ops OOS | Media R OOS |
|---|---|---|---|---|
| Por defecto | 15 | −0,03 | 16 | −0,33 |
| Sin filtro de sesgo 4H | 52 | −0,17 | 48 | −0,26 |
| Sin exigir barrido | 57 | −0,15 | 68 | +0,07 |
| Toque en el borde del OB | 30 | −0,04 | 29 | −0,24 |
| CHoCH o BOS + borde + 2 por OB | 41 | +0,06 | 40 | −0,12 |
| **"#14": CHoCH o BOS + borde + 2 por OB + sin barrido ni FVG** | **209** | **+0,07** (t = 0,8) | **214** | **+0,07** (t = 0,8) |
| #14 con killzones Londres/NY | 116 | −0,04 | 104 | −0,00 |
| #14 sin sesgo 4H | 355 | −0,04 | 345 | −0,04 |

La tabla completa está en `backtest/resultados_barrido.csv` (`python barrido.py`).

**Prueba de control en otro mercado (ETHUSDT, mismas reglas):** la variante #14 **pierde** (−0,12R en muestra, −0,05R fuera de muestra; −31% neto y 41% de DD en el periodo completo).

### Conclusión honesta

1. **Con tus reglas, la estrategia no tiene una ventaja demostrable.** Además opera tan poco (~4 veces al año) que reunir 100 operaciones llevaría unos 25 años.
2. La única forma de conseguir cientos de operaciones es relajar reglas, como en la variante #14. En BTC da +0,07R por operación, pero con t < 1 eso es indistinguible del azar, y **en ETH la misma variante pierde dinero**. No hay base para decir que sea rentable.
3. Lo único consistente en los dos mercados: **quitar el filtro de sesgo 4H empeora el resultado**. Mantenlo activado.
4. Las variantes se probaron después de ver los datos (unas 30 combinaciones entre BTC y ETH). Eso aumenta el riesgo de sobreajuste: cualquier mejora pequeña debe tomarse con mucha cautela.

### Cómo repetirlo

```
cd backtest
python descargar_datos.py BTCUSDT 15m 2019-01      # descarga los datos (una vez)
python smc_backtest.py --desde 2019-01-01          # reglas por defecto
python smc_backtest.py --desde 2023-01-01 --soloChoch 0 --toque Borde --maxUsos 2 --reqSweep 0 --reqFvg 0
python barrido.py                                  # todas las variantes, en muestra y fuera de muestra
```
Cualquier entrada de la estrategia se puede cambiar con `--nombre valor` (los nombres son los de `DEF` en `smc_backtest.py`). Con `--csv archivo.csv` se guarda la lista de operaciones.
