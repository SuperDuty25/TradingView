# Diario del agente — SMC Pro / «Bot de TradingView»

**Última revisión:** 2026-12-21 (America/Caracas) · **Sesión:** 23, DesDiBot 0.15.0: interfaz en español e inglés con ruta /en
**Estado:** **DesDiBot v0.15.0** sobre la base multiusuario 0.14.0 y los ajustes UI 0.14.1–0.14.4 (seis pestañas, OKX Demo/Real, Binance Testnet/Real, backtest, gráfico, temas y logos). El acceso pide **usuario + contraseña**; el primer usuario es administrador y puede crear más cuentas con clave temporal. Cada usuario adicional tiene un workspace SQLite y servicios aislados; el `admin` existente conserva la base principal, su contraseña y sus credenciales. Los tres logos de DesDiBot recargan la página conservando la vista, el lateral muestra la cuenta como tarjeta, el acceso móvil incluye wordmark/gráfico animado y en **Panel y cuentas** cada entorno tiñe su nombre, kicker, pill y hover. v0.14.4 corrige las actualizaciones SSE de las seis vistas, conserva el foco de las tarjetas del Resumen y mantiene el menú dentro del viewport en móviles estrechos/horizontales. v0.14.5 retira de la interfaz el paper clásico (hero, métricas, controles, reinicio de cuenta y selector de modo): backend conserva motor/rutas y Actividad queda como archivo paper de solo lectura. v0.14.6 hace que los logos de la app en escritorio y móvil vuelvan a Resumen (#dashboard) y refresquen el estado sin recargar; el logo del acceso mantiene la recarga. v0.14.7 evita el destello del login al abrir en móvil con una pantalla de arranque que comprueba la sesión antes de mostrar login o panel, y actualiza iconos de la barra inferior (marcas OKX/Binance, pulso en Actividad, reloj de historial en Backtest). v0.15.0 añade español (`/`) e inglés (`/en`, `/en/`), botón EN/ES junto al tema, detección por idioma del dispositivo sin preferencia y persistencia en localStorage/cookie; traduce interfaz, mensajes del cliente y esquema de parámetros. Suites: **86 passed**; navegador real y móvil verificados. **No se han enviado órdenes reales**; los ejecutores reales existentes siguen exigiendo confirmación explícita. Acceso remoto local por Tailscale sigue pendiente.

> **Léeme entero al empezar cada sesión.** El README describe la intención y las cifras publicadas; este diario registra lo comprobado, las decisiones del usuario, las trampas y lo que sigue abierto. Si código, README y diario discrepan, manda el código para saber **qué hace**, y la última respuesta explícita del usuario para saber **qué quiere**. Nunca presentes una hipótesis como resultado medido ni una variante como baseline.

## 0. Contrato de trabajo y decisiones del usuario

Respuestas recibidas el **2026-12-19**. Ante una respuesta posterior, prevalece la posterior y se anota aquí el cambio.

| Tema | Decisión confirmada | Qué implica |
|---|---|---|
| Objetivo | **App de control para el bot**, empezando por paper trading con datos reales en vivo. La investigación y validación siguen siendo la base y el dinero real es una fase posterior. | El MVP ya existe en `app/` (PWA de escritorio/móvil + backend local). No conectar credenciales ni enviar órdenes reales en la fase paper. |
| Nombre | **DesDiBot** | Identidad visible en login, panel, manifest/PWA, título, mensajes y documentación de la app. El paquete técnico interno sigue llamándose `smcdesk` y la carpeta `app/`; no renombrar esos paths sin necesidad. Nombre anterior «SMC Control» ya no debe mostrarse. |
| Reglas | Las reglas originales son la **base**; los experimentos van separados. | No modificar silenciosamente el baseline. Toda variante debe nombrarse, justificarse y compararse por separado. |
| Mercado | **Binance USDⓈ-M perpetuos**, margen en **USDT**, modo **cruzado**. | La respuesta inicial «spot» fue reemplazada. El backtest actual usa spot y **no modela un perpetuo real**. Empezar por BTC/ETH es coherente con los datos disponibles, no una decisión de ampliar a otros símbolos. |
| Capital planificado | **200 USDT en total**, como capital de la cuenta con **margen cruzado**. | Es el saldo total compartido, no 200 $ por posición ni un nocional de 200 $. El código actual usa 200 $ como capital inicial del baseline; el modelo de colateral cruzado de futuros aún no existe. |
| Apalancamiento pretendido | Probar por separado una **rejilla 10x, 20x, 30x, 40x y 50x**, configurada **por cada posición**, no como multiplicador global del saldo. | El baseline sigue con **x5**. Cada nivel de la rejilla es el **máximo permitido** para esa posición: el tamaño se sigue calculando por el riesgo planificado del 1 %, no se fuerza el nocional máximo. No está implementado ni validado. |
| Posiciones simultáneas | **Una sola posición abierta a la vez**, como el baseline. | Los 200 USDT son un único margen compartido, no una asignación de 200 $ a cada operación. No hay compensación entre posiciones porque no se abren varias a la vez. |
| Costes | Los defaults son **supuestos provisionales**. | 0,05 % por lado, 2 ticks de deslizamiento, riesgo planificado 1 % del capital por operación y apalancamiento máximo x5 en el baseline. No son costes reales confirmados de la cuenta de futuros. |
| Producto y formato | **PWA instalable DesDiBot**: una sola interfaz web para escritorio y móvil, conectada a su backend local; temas claro/oscuro y logos propios. | **Implementada v0.4.0** en `app/static/`: resumen con gráfico profesional de velas, parámetros, actividad, service worker, manifest e iconos. Tema persistente con botones sol/luna en acceso y topbar; cuatro logos del usuario, favicon y PWA icons. Diseño responsive verificado en escritorio y 390 px. |
| Dónde corre el motor | En **la computadora del usuario**; backend `127.0.0.1:8765`. | La PC debe permanecer encendida, despierta y con internet mientras se opera. **También se quiere acceso fuera de casa:** la vía elegida es Tailscale Serve privado (sin Funnel ni puertos públicos); la app está lista y guiada, pero falta instalar/iniciar sesión en PC y móvil. Ver §11 y `app/docs/ACCESO_REMOTO.md`. |
| Primera versión | **Demo · Paper con datos reales en vivo implementado**; órdenes y saldos simulados. | Feed público REST de Binance USDⓈ-M cada 2 s, motor sobre velas cerradas, paper broker, SQLite, SSE, auth. El usuario pidió un selector Demo/Cuenta real: **Demo activo**, **Real bloqueado** en UI y backend por faltar ejecutor, credenciales, modelo de riesgo y autorización. El live no existe. |
| Fondeo | **Depositar/retirar se hace únicamente en Binance, no en DesDiBot.** | El bot no debe custodiar ni tener permiso de retiro. USDT se mueve Spot/Funding ↔ billetera USDⓈ-M Futures dentro de Binance; API futura solo lectura/trading y retiros deshabilitados. Guía: `app/docs/CUENTA_REAL_Y_FONDOS.md`. |
| Conexión real | **Solo lectura primero**, elegida por el usuario; cuenta real supuestamente sin posiciones/órdenes abiertas; aún sin API key propia. | Sección Parámetros → Cuenta real implementada: guía 6 pasos, formulario local, cifrado Windows DPAPI, validación contra Binance, panel saldo/posiciones/órdenes, actualizar/desconectar. Backend solo tiene GET de cuenta; ninguna orden. Modo Real operativo sigue bloqueado. Próxima etapa acordada: **testnet y luego una orden real mínima con confirmación explícita**. El usuario necesita guía para crear API key; nunca pedirla en el chat. |
| Ajustes con posición abierta | La operación actual **conserva una instantánea de sus parámetros**; los cambios se aplican desde la siguiente operación. | Editar el panel no mueve por accidente SL/TP ni el tamaño de la posición viva. Hay que guardar versión/hash de configuración y parámetros efectivos de cada trade; el panel muestra qué cambios están pendientes para la próxima. |
| Acceso multiusuario (21-dic-2026) | **Usuario + contraseña**; el administrador crea y gestiona cuentas; el primer acceso de un usuario nuevo obliga a cambiar la clave temporal; **cada usuario tiene su propio espacio aislado**. | Implementado en v0.14.0 con roles `admin`/`user`, sesiones revocables, límites de intentos y `WorkspaceManager`. El `admin` migrado conserva datos. No hay auto-registro público, recuperación por email ni facturación: es base multiusuario single-instance, no SaaS terminado. Detalle en `app/docs/USUARIOS_Y_ACCESO.md`. |
| Logo e interfaz de cuenta (21-dic-2026) | El **logo de DesDiBot recarga la página** en escritorio y móvil; la cuenta del lateral debe verse como una **tarjeta de perfil profesional**, no como el texto «admin · Usuarios y mi cuenta». | Implementado en v0.14.1: logos de acceso, lateral y cabecera móvil recargan conservando el hash/vista; tarjeta lateral con avatar, usuario y subtítulo `Administración de usuarios` (admin) o `Mi cuenta`; menú móvil coherente. |
| Login móvil (21-dic-2026) | El login móvil debe tener la **marca DesDiBot**, parecerse más al de PC y sentirse con **vida**, no solo una tarjeta simple sin identidad. | Implementado en v0.14.2: cabecera móvil con wordmark y lema, gráfico de mercado decorativo animado (línea, pulso, barras, Multicuenta), rejilla/halos, tarjeta con borde luminoso y botón con brillo; ambos temas y reduced-motion; sin cambios en autenticación ni en el login de escritorio. |
| Colores del menú de cuentas (21-dic-2026) | Llevar el color de cada entorno también a la **etiqueta de la cuenta** en `Panel y cuentas`; la pill de OKX Demo debe decir **DEMO**, no «FICTICIO». | Implementado en v0.14.3: nombre, kicker, pill, flecha/hover de cada fila usan el acento del entorno (cian/rojo/oro) con contraste AA en oscuro y claro. Solo se cambió la pill; las explicaciones de dinero ficticio se mantienen por claridad de riesgo. |
| Auditoría integral (21-dic-2026) | Verificar todo el proyecto, optimizar solo mejoras comprobables y cuidar animaciones/detalles; no inventar funciones. | Sesión 19: auditoría de código, CSS/animaciones, accesibilidad, responsive, backend y navegador; corregidos errores SSE/títulos, foco de tarjetas, churn de DOM oculto y desbordes del menú móvil. Documentación ajustada a la interfaz real (el dashboard paper clásico sigue oculto desde v0.11). |
| Retiro del paper clásico (21-dic-2026) | «Retíralos como ya no se necesitan no son necesarios»: no recuperar los controles paper, retirarlos definitivamente de la interfaz. | Sesión 20, v0.14.5: eliminados DOM y JS del panel/controles paper y selector de modo; backend y rutas paper se conservan por compatibilidad; Actividad queda como archivo de solo lectura. |
| Logo vuelve al inicio (21-dic-2026) | Al pulsar el logo en móvil o PC no basta con recargar la vista actual: debe volver al inicio (Resumen). | Sesión 21, v0.14.6: los dos logos de la app navegan a #dashboard, hacen scroll al inicio y refrescan el estado sin recargar; el logo del acceso mantiene la recarga. |
| Arranque móvil e iconos (21-dic-2026) | Al abrir la app en móvil se veía el login 1–2 s antes de entrar; además, los iconos inferiores no representaban bien OKX/Binance ni todas las secciones. | Sesión 22, v0.14.7: splash con comprobación de sesión que oculta login y panel hasta resolverla; iconos OKX/Binance con sus marcas, pulso para Actividad y reloj de historial para Backtest. |
| Interfaz inglés y ruta /en (21-dic-2026) | El proyecto no debe limitarse al mercado hispanohablante: opción de inglés junto al tema, ruta /en al activarlo y español/inglés por defecto según idioma del dispositivo. | Sesión 23, v0.15.0: `/` español y `/en` inglés; botón EN/ES en acceso y topbar; si no hay preferencia, `navigator.language` decide (es-* español, resto inglés con redirección a /en); preferencia guardada en localStorage y cookie; diccionario i18n y esquema de parámetros traducidos. |
| Botón Detener | Deja de abrir operaciones, pero **la posición actual sigue protegida y gestionada por su SL/TP**. «Cerrar todo» es una acción separada. | En paper el proceso de seguimiento debe seguir vivo aunque no se busquen entradas; si se apaga todo, el SL/TP simulado no existe en un exchange. En live deberían residir también en órdenes protectoras del exchange. «Cerrar todo» requiere confirmación y se audita. |
| Prioridad | **Fiabilidad primero**: corregir diagnósticos, métricas y documentación; validar Pine frente a Python. | No optimizar parámetros ni prometer rentabilidad antes de arreglar la base. |

**Límites actuales:** el proyecto original de Pine/backtest sigue intacto y la app está en `app/`. **Ya hay** DesDiBot v0.4.0, PWA, backend local, SQLite, auth con ojo, paper broker, gráfico, selector de modo, conexión real **de solo lectura** con credenciales cifradas y temas claro/oscuro con identidad propia. **No hay** integración de órdenes reales, adaptación a testnet todavía, funding, margen cruzado real ni liquidación real. No pedir API keys en chat ni asumir que existe una conexión real del usuario (la base de producción estaba sin credenciales al cerrar la sesión; las pruebas de UI usaron cliente simulado y bases temporales). El acceso remoto no está activado hasta que el usuario complete Tailscale. Detalle en `app/README.md`, `app/docs/CUENTA_REAL_Y_FONDOS.md`, §11.5–§11.7.

## 1. Rutina obligatoria al iniciar una sesión nueva

1. **Leer este diario completo**, empezando por §0 (decisiones), §6 (hallazgos) y §8 (preguntas abiertas). Comprobar la fecha y si hay una entrada posterior en §9.
2. **Saludar con contexto:** recordar en una frase el objetivo confirmado y la prioridad. Si el pedido nuevo contradice una decisión de §0, preguntar antes de cambiar de rumbo.
3. **Comprobar el estado real:** no hay Git. Listar archivos y comparar fechas/tamaños/hashes con §7. Si algo cambió desde la auditoría, leer el cambio antes de suponer. No inicializar Git, no borrar ni reescribir datos.
4. **Releer lo necesario del proyecto** usando el mapa de §2. No hace falta memorizar las 1.802 líneas Pine si no se tocan, pero sí repasar las reglas de §4 antes de discutirlas.
5. **Separar cuatro planos:** reglas del baseline · implementación real · evidencia medida · deseos futuros (futuros USDT-M y 10x–50x). No mezclarlos en una recomendación.
6. **Para ejecutar pruebas:** usar `python -B` para no crear `__pycache__`. El backtest normal solo imprime; `--csv` y `barrido.py` escriben archivos. Para repetir el barrido, trabajar en una copia temporal: el script **sobrescribe** `resultados_barrido.csv`.
7. **Al terminar:** añadir una entrada breve en §9 con pedido, cambios, comandos/pruebas, resultados, archivos afectados y próximo paso. Actualizar §0/§8 si el usuario respondió; actualizar hashes si se modificó código. No borrar el historial.

### Qué leer según la tarea

| Si la sesión trata de… | Leer antes de actuar |
|---|---|
| Entender el producto, señales o paneles | Este diario §3–§4; [`smc/README.md`](smc/README.md) §0–§2b y §5–§6; `SMC_Pro_Indicador.pine` 425–609 y 800–966. |
| Cambiar una entrada o el motor | Reglas §4; comparar los bloques comunes `SMC_Pro_Estrategia.pine` 90–289 y `SMC_Pro_Indicador.pine` 123–322; después estrategia 392–641 y Python 326–557. |
| Ejecución, sizing, salidas o comisiones | `SMC_Pro_Estrategia.pine` 592–641; `SMC_Pro_Indicador.pine` 425–463; `backtest/smc_backtest.py` 287–557. |
| Backtest, métricas o barrido | Este diario §5–§6; Python 326–588 y 603–640; `barrido.py` completo; `resultados_barrido.csv`. |
| Dibujos, alertas o paneles | `SMC_Pro_Indicador.pine` 614–966. Los toggles visuales no son reglas de entrada. |
| Descargar o validar datos | `descargar_datos.py` completo; Python 25–81; huellas y cobertura en §5 y §7. |
| Futuros, funding o apalancamiento 10x–50x | §0 y §6; no asumir que el backtest spot actual sirve para decidir en un perpetuo. Plan mínimo en §8. |

## 2. Mapa del proyecto y arquitectura

Carpeta del proyecto: `TradingView-claude-happy-maxwell-96bppr/`. El directorio de trabajo de la sesión es su carpeta padre. Solo contiene este proyecto; no hay archivos ocultos ni instrucciones previas de agentes.

| Archivo | Estado real | Papel |
|---|---|---|
| [`README.md`](README.md) | 9 líneas, 410 bytes. | Entrada mínima: remite a `smc/` y `backtest/`; Python 3.10+, sin librerías externas. |
| [`smc/README.md`](smc/README.md) | 246 líneas, 18.705 bytes. | Explicación funcional, reglas, limitaciones, modo de uso y resultados. Útil, pero incluye afirmaciones que hay que leer con §6. |
| [`smc/SMC_Pro_Indicador.pine`](smc/SMC_Pro_Indicador.pine) | **966 líneas**, 50.108 bytes, Pine v6. | Motor, posición virtual, dibujos, alertas y dos paneles. No envía órdenes. |
| [`smc/SMC_Pro_Estrategia.pine`](smc/SMC_Pro_Estrategia.pine) | **836 líneas**, 40.130 bytes, Pine v6. | Mismo núcleo para señales; ejecuta `strategy.entry/exit/close_all`, tamaño, BE y diagnóstico en el Probador. |
| [`backtest/smc_backtest.py`](backtest/smc_backtest.py) | 640 líneas, 24.745 bytes. | Motor SMC en Python, config `DEF`, backtest, broker aproximado, estadísticas y CLI. |
| [`backtest/barrido.py`](backtest/barrido.py) | 89 líneas, 3.208 bytes. | 15 variantes × 2 periodos, **solo BTC por ruta fija**. Imprime tabla y sobrescribe el CSV. |
| [`backtest/descargar_datos.py`](backtest/descargar_datos.py) | 79 líneas, 2.649 bytes. | Descarga velas mensuales públicas spot de `data.binance.vision`, normaliza a ms y CSV. |
| [`backtest/resultados_barrido.csv`](backtest/resultados_barrido.csv) | 30 filas de datos + cabecera, 5.931 bytes. | Evidencia versionada del barrido BTC; sus columnas de diagnóstico tienen el defecto §6-A1. |
| [`backtest/data/BTCUSDT-15m.csv`](backtest/data/BTCUSDT-15m.csv) | 16.466.179 bytes. | OHLCV spot 15m, 2019-01-01 a 2026-10-31 UTC. |
| [`backtest/data/ETHUSDT-15m.csv`](backtest/data/ETHUSDT-15m.csv) | 15.257.465 bytes. | OHLCV spot 15m, mismo rango. |

No hay Git, historial de commits, pruebas automatizadas, CI, `requirements`, configuración de lint, licencia declarada ni metadatos de versión. El nombre de carpeta no identifica una versión fiable: usar las huellas de §7. Tampoco se encontraron secretos.

**Flujo de datos:**

- **TradingView:** velas del gráfico → `f_smc` interno y `request.security(..., f_htf(...), lookahead_on)` sobre la temporalidad superior → `f_htf` devuelve el estado con `[1]`, es decir, de la vela HTF ya cerrada. El OB de 4H solo se conoce al cerrar la vela 4H que lo confirma; no se usa el OB de la vela en formación.
- **Indicador:** mismas reglas → posición virtual y alertas. No hay conexión al Probador ni al bróker.
- **Estrategia Pine:** señales → órdenes al Probador → equity, posiciones y panel de diagnóstico. El gráfico debe ser menor que `htfTf`; el caso previsto es 15m con 4H.
- **Python:** CSV Binance 15m → `a_4h` agrupa por bloques UTC desde la época → `estado_htf` → `backtest` con un broker propio → lista de trades → `stats`.

## 3. Qué es y qué no es

- Es una implementación investigable de una idea SMC/ICT: estructura, liquidez, Order Blocks e ineficiencias. No hay evidencia de ventaja económica demostrada; el propio README lo reconoce.
- **«Bot» no es literal aquí:** no hay ejecución automática. Las alertas de TradingView son notificaciones; el Probador y Python son simulaciones.
- El baseline es intradía en gráfico de 15m con sesgo/OB en 4H. El código no fija el gráfico en 15m: solo exige `timeframe.in_seconds() < timeframe.in_seconds(htfTf)`. El mensaje del panel sí recomienda 15m.
- Los scripts soportan visualmente acciones/forex, pero el backtest incluido es exclusivamente de dos pares spot de Binance. No hay datos ni costes de acciones, forex o futuros.
- No es asesoramiento financiero ni una estrategia lista para producción. En particular, el modelo actual **no es un modelo de futuros**.

## 4. Reglas exactas del baseline implementado

Las siguientes reglas son las de **ambos Pine y Python por defecto**. Los nombres en cursiva son los del código.

### 4.1 Estructura y liquidez

- Gráfico 15m, `intLen=5`; temporalidad superior 240 min, `htfLen=5`; `nSlots=3`; `scanMax=100`; `eqTol=0.1`.
- Un pivote necesita ser extremo estricto frente a las velas de su izquierda y extremo no estricto frente a las de su derecha en Python (`pivotes`, 84–106). Se confirma `len` velas después. El empate exacto de `ta.pivothigh/pivotlow` en TradingView no está validado contra esa convención.
- Se recuerda el último swing alto y bajo confirmado y si sigue «encendido». Una ruptura solo usa **cierre**: `close > swHi` o `close < swLo`; las mechas no rompen estructura. Al romper se apaga ese swing; un pivote nuevo lo reemplaza. La tendencia es 1 tras ruptura alcista, −1 tras bajista, 0 al inicio.
- `evt=1` es BOS alcista si el tendencia no era bajista; `evt=2` es CHoCH alcista si antes era bajista. Simétrico: BOS −1, CHoCH −2. Con `soloChoch=true`, solo `evt=±2` confirma entrada.
- Cada pivote confirmado también crea un pool de liquidez: máximo (BSL) o mínimo (SSL). Se conservan hasta 40 por lado; un nivel se elimina en cuanto `high > nivel` o `low < nivel`, aunque solo sea mecha. El barrido visual estricto —mecha lo toma y el cierre vuelve al otro lado— es `bslSw/sslSw`; se dibuja y alerta, pero no es el booleano que exige el OB.
- EQH/EQL: comparación de un pivote nuevo con pools aún no tomados a `≤ eqTol × ATR(14)`; es **solo visual**, no alimenta la estrategia ni Python la replica.

### 4.2 Order Block y FVG

- Un OB del gráfico o HTF solo se crea al detectar una ruptura de estructura. Para el OB alcista se recorre hacia atrás `min(bar_index − swHiIdx, scanMax)` y entre las velas bajistas se elige **la de mínimo más bajo**; su rango es `low..high` completo, con mechas. No es necesariamente «la última vela bajista» en sentido cronológico. El bajista es simétrico: vela alcista de máximo más alto. El barrido incluye el swing roto como límite y excluye la vela actual de ruptura.
- Condiciones opcionales del OB: `reqSweep=true` exige que se haya tomado algún pool del lado contrario desde `swHiIdx`/`swLoIdx`; `reqFvg=true` exige un FVG a favor en el desplazamiento. FVG alcista: `low[j] > high[j+2]`; bajista: `high[j] < low[j+2]`. Solo se busca hasta la vela del OB.
- Matiz importante de implementación: `reqSweep` usa `sslIdx/bslIdx`, actualizados ante **cualquier toma** de liquidez desde el swing, aunque el cierre no retorne al lado original y aunque ocurra en la propia vela de ruptura. No equivale al `bslSw/sslSw` visual ni exige un barrido estricto. Es la semántica efectiva que hay que preservar si no se decide cambiar el baseline.
- Se mantienen hasta 10 OB por dirección dentro de `f_smc`; el wrapper HTF entrega los 3 más recientes. Los OB del gráfico se dibujan pero **las entradas usan exclusivamente los OB de la temporalidad superior**. La mitigación es únicamente por cierre al otro lado: alcista removido si `close < base`; bajista si `close > techo`.
- Los FVG dibujados aplican `fvgMinAtr=0.25×ATR14` y se recortan si se rellenan; al mitigarse pasan a IFVG; los OB mitigados pasan a Breaker. **Breakers e IFVG son solo visuales**, no generan entradas. El tamaño mínimo y los toggles de FVG/EQH/estructura son visuales: el FVG que valida un OB no exige ese ATR mínimo ni que el dibujo esté activado.

### 4.3 Setup, señal y objetivo

1. Hay tres slots por dirección ordenados del OB más reciente al más antiguo. Un OB operado se identifica por la hora de su vela (`tm`) y el contador de usos es por lado. `maxUsos=1` por defecto (rango 1–3). Se ignora en la selección el OB cuyo contador ya llegó al máximo.
2. Toque del nivel con cierre aún dentro del rango: alcista `low <= nivel and close >= base`; bajista `high >= nivel and close <= techo`. Por defecto `nivel = (techo+base)/2` (50 %). La alternativa `Borde` usa el techo del OB alcista o la base del bajista; el SL no cambia. El toque con `close < base` alcista no arma.
3. Si no había un setup armado en ese lado, se arma en esa vela guardando OB, base, techo y barra. El mismo setup se invalida si el cierre cruza la base/techo correspondiente. Caduca cuando `bar_index − armBar > maxEspera`; con 48, la diferencia exactamente 48 aún puede confirmar y se caduca al superarla. No es un temporizador de 48 velas desde la entrada.
4. Una confirmación en la vela de toque o en una posterior puede disparar la señal. `modoZona=Ninguno` por defecto; `Premium/Discount` exige el 50 % del OB alcista por debajo del equilibrio del rango HTF y el bajista por encima; `OTE (62–79%)` exige ese 50 % en la banda de retroceso correspondiente. El rango es `trTop/trBot`, extremos del tramo desde los últimos swings de la TF superior.
5. Filtros adicionales: `usarSesgo=true` exige tendencia HTF ±1 coherente; `usarKZ=false` por defecto (Londres 02–05 y NY 07–10 activas en la definición, Asia apagada; se evalúan en `America/New_York`); `modoTP`; `minRR=2`; `rr=3`.
6. Al confirmar, la referencia de entrada es el **cierre de la vela de señal**. `SL alcista = baseOB − slBuf×ATR14(15m)`; `SL bajista = techoOB + slBuf×ATR14`. `risk = close − SL` (largo) o `SL − close` (corto). `TP3R = close ± rr×risk`.
7. Liquidez objetivo: el pool no tomado más cercano más allá de `close ± minRR×risk`; si no hay, se usa TP3R. `3R fijo` usa TP3R; `Siguiente liquidez` usa el pool; `Más conservador` (defecto) usa el más cercano entre ambos: `min` en largo, `max` en corto. Con rr=3 y minRR=2 el TP resultante queda a ≥2R por construcción.
8. Se descarta si `risk <= 0`, si el R:B del TP es `< minRR`, o si `risk/close×100 >= (100/apal)×0.8` (el stop no puede quedar al 80 % o más de la distancia de liquidación aproximada). Con x5 el umbral es 16 % de movimiento hasta el stop. `senalL` exige `tfOk`, plano, armado, confirmación, sesgo, `okL` y killzone; `senalS` exige lo simétrico y `not senalL`: si ambos coinciden, gana el largo. `tfOk` es gráfico menor que HTF.
9. Cada señal marca el OB como usado y desarma ese lado, aunque luego la dirección elegida por `dirOp` impida colocar la orden. `usados` conserva hasta 100 timestamps de OB por lado en Pine. Python hace el conteo independientemente de `dirOp` antes del filtro de orden.

### 4.4 Ejecución, riesgo y métricas

- Estrategia/Python: la señal se calcula al cierre; la orden de mercado se llena en la **apertura siguiente**, con deslizamiento adverso de 2 ticks (`0.02 $` con `tick=0.01`). La entrada del backtest no es el cierre que muestra la señal. El indicador, en cambio, abre su posición virtual al cierre de la señal.
- Tamaño: `qty = min(equity×riesgoPct/100 / risk, equity×apal/close)`. `riesgoPct=1`, `capital=200`, `apal=5`, `riesgoUsd=qty×risk` con el riesgo planificado. `apal` es un tope de notional y además endurece el filtro de liquidación; no obliga a usar todo ese apalancamiento. En la estrategia Pine, `enteras=false` permite fracciones; `true` hace `floor(qty)` y puede dejar qty 0. Python no implementa `enteras` ni un modelo de margen/liquidación real.
- Comisiones: 0,05 % por lado; el PnL neto descuenta comisión de entrada y salida y el deslizamiento ya incorporado al precio. `R = PnL_neto / riesgoUsd_planificado`; si el slippage empeora la entrada, el resultado puede ser peor que −1R. Este R no es exactamente PnL dividido por pérdida efectiva ex post.
- Break-even: apagado por defecto. Si se activa, cuando el máximo alcanza `entrada + beR×risk` (largo; mínimo para corto) se mueve el stop a `entrada ± beOff×risk` para velas posteriores. `beOff=0` cubre precio, no comisiones ni huecos. En Python el cambio se aplica después de revisar el recorrido de la vela actual; en Pine se reenvía el `strategy.exit`.
- Salida por TP, SL/BE o tiempo. En Python se modela un recorrido OHLC aproximado: gap de apertura contra el stop se llena en apertura con deslizamiento; SL con deslizamiento adverso; TP límite sin deslizamiento. Si ambos extremos caben en la vela, se recorre primero el extremo más cercano a la apertura (`abs(extremo−open)`); empate va primero al mínimo. Si TP y SL se tocan, por tanto, no hay una regla universal: depende del recorrido asumido. El indicador, si ambos se tocan en una vela, da prioridad conservadora al SL.
- `maxHoras=48`: al cumplirse desde el llenado/entrada virtual, `strategy.close_all`/cierre pendiente se ejecuta en la apertura siguiente en Python. Si el fin de datos llega antes, Python no incluye esa posición abierta en `trades`.
- Python `stats` (563–588): aciertos = trades con PnL > 0; PF = suma ganancias / valor absoluto de pérdidas netas; `mediaR` = media de R netos; `eeR` = desviación muestral/√n; `tStat` = media/ee; TP/SL/BE/tiempo se cuentan por motivo. **`ddMax` es drawdown de la curva de PnL realizado, solo actualizada al cerrar trades; no incluye excursiones adversas de posiciones abiertas** y no es directamente el Max Drawdown marcado a mercado de TradingView (§6-A2).

### 4.5 Configuración por defecto para no confundirla

```text
Pine (entradas comunes): htfTf="240", htfLen=5, nSlots=3, intLen=5,
reqSweep=true, reqFvg=true, scanMax=100, eqTol=0.1, modoZona="Ninguno",
usarKZ=false, kzTz="America/New_York", kzLonOn=true (0200-0500), kzNyOn=true
(0700-1000), kzAsiaOn=false (2000-2359), usarSesgo=true, soloChoch=true,
maxEspera=48, maxUsos=1, toque="50% del OB", slBuf=0.2, rr=3.0, minRR=2.0,
modoTP="Más conservador", apal=5 (input 1..10), usarBE=false, beR=1.0,
beOff=0.0, maxHoras=48.
Estrategia además: dirOp="Ambas", riesgoPct=1.0, enteras=false, desde=2024-01-01,
initial_capital=200, commission=0.05 %, slippage=2 ticks, pyramiding=0,
margin_long/short=10 (permite hasta x10 en el Probador), process_orders_on_close=false.
Indicador además: modoSimple=true, paneles y dibujos activos; showOpp=true.
Python DEF (smc_backtest.py 287-297) replica los defaults; capital=200.0,
tick=0.01 y, en el CLI, --hasta solo impide señales nuevas después del corte.
```

- `modoSimple=true` oculta los dibujos técnicos y el panel técnico inferior, pero deja el panel de oportunidad, los OB HTF y las señales. Es solo presentación. Para ver todo, desactivarlo.
- El indicador virtual abre una sola posición, a cierre de señal, sin comisiones/slippage; sus alertas `alert()` son de entrada, BE y cierre por tiempo. Los `alertcondition` individuales son otra vía; no seleccionar ambas si no se quieren avisos duplicados. No hay alertas de salida por SL/TP, aunque las etiquetas sí se dibujan.
- El panel «¿Hay oportunidad?» es una ayuda textual. En estado de señal durante una vela abierta puede cambiar y añade «Espera al cierre…»; las llamadas `alert()` de entrada usan `freq_once_per_bar_close`. Un `POSIBLE LONG/SHORT` no es señal. «Sin riesgo» al estar en BE ignora comisiones, slippage y huecos.

## 5. Evidencia reproducible y salud de los datos

Auditoría ejecutada en Windows con **Python 3.12.10**, `python -B`, sin paquetes externos. `py_compile` pasó para los tres `.py`; la caché creada se eliminó. **Pine no se compiló en TradingView**: no hay compilador oficial local en este proyecto y no se debe afirmar que compile sin hacerlo allí.

Los bloques centrales de estrategia (90–289) e indicador (123–322) son idénticos tras normalizar espacios y quitar comentarios. Python reproduce la misma lógica conceptual, pero la equivalencia de ejecución no está demostrada (§6-A3).

### 5.1 Resultados reproducidos con los CSV actuales

Backtest completo por defecto, desde el inicio de los datos y capital inicial 200 $:

| Mercado | Ops | Aciertos | PF | Neto | DD realizado | Media R ± EE | t | TP / SL / tiempo |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| BTCUSDT spot | 31 (20L/11C) | 41,9 % | 0,62 | −5,7 % | 8,8 % | −0,186 ± 0,168 | −1,11 | 1 / 13 / 17 |
| ETHUSDT spot | 30 (18L/12C) | 43,3 % | 1,00 | +0,1 % | 5,1 % | +0,009 ± 0,218 | +0,04 | 5 / 12 / 13 |

- El README §8 coincide en estas cifras y en la variante #14. Repetí el barrido BTC completo en una copia temporal: sus **30 filas** (15 variantes × IS/OOS) coinciden registro a registro con el CSV del proyecto. El original no se tocó.
- Variante **#14** (también llamada «#12 + sin barrido ni FVG»): `soloChoch=false`, `toque="Borde"`, `maxUsos=2`, `reqSweep=false`, `reqFvg=false`, manteniendo el resto del baseline.
  - BTC, en muestra 2019–2022: 209 ops, media **+0,0676R ±0,0848**, t=+0,80, neto +13,4 %. Fuera de muestra 2023–2026: 214 ops, **+0,0654R ±0,0782**, t=+0,84, neto +13,4 %.
  - ETH, en muestra: 197 ops, −0,1235R; fuera: 206 ops, −0,0481R. En una ejecución completa ETH: 403 ops, PF 0,83, neto −31,0 %, DD realizado 41,3 %, media −0,085R ±0,060, t=−1,43. El README da −0,12R y −0,05R por periodos y −31 % neto/41 % DD completo: compatible.
  - Repetí también el barrido de 15 variantes sobre ETH solo en la copia temporal, para contrastar la conclusión: no está versionado. En ETH, quitar el sesgo 4H empeoró ambos periodos (por defecto −0,0107R IS/+0,0281R OOS; sin sesgo −0,0766R/−0,1469R). En BTC por defecto el OOS sin sesgo fue −0,2632R frente a −0,3287R con sesgo: la frase «quitarlo siempre empeora» no vale para **todos** los casos; sí empeora el IS de BTC y ambos periodos de ETH y de #14. No convertir una regularidad parcial en ley.
- En el barrido BTC, #14 es la única fila con cientos de operaciones y medias positivas en ambos periodos, pero t<1; el propio README advierte que se eligió después de mirar los datos (unas 30 combinaciones), por lo que el OOS ya no es un holdout limpio. `estadística no significativa` no significa «probado que no sirva»; significa que no hay evidencia suficiente de ventaja. No hay base para presentarlo como rentable ni para operar en real.
- Embudo BTC baseline completo: 104 confirmaciones largas + 88 cortas = 192; 83+77=160 descartadas por sesgo; 1 por posición abierta; 31 señales. `rechRR` y `rechKZ` quedaron en 0 con los defaults (rr=3/minRR=2 y filtro de KZ apagado). El filtro de liquidación tampoco rechazó nada en ese baseline; no se puede deducir cuál de los dos motivos de `rechRR` actuó en variantes donde sí hubo rechazos porque están agrupados.

### 5.2 Datos incluidos

- Ambos CSV tienen cabecera `time_ms,open,high,low,close,volume`, **274.387 velas** desde `2019-01-01 00:00 UTC` hasta la apertura `2026-10-31 23:45 UTC`; la última vela termina en `2026-11-01 00:00 UTC`. Están ordenados, sin duplicados, con OHLC coherente y volumen no negativo.
- El rango completo tendría 274.656 velas de 15m: faltan **269 (0,098 %)** repartidas en **21 huecos**, 2019–2021 y uno en 2023-03-24. Ambos activos tienen el mismo patrón. Esto deja **33 bloques de 4H incompletos** (entre 1 y 15 velas de 16). El código agrupa las velas presentes y continúa; no marca, imputa ni excluye esos bloques. La causa no está documentada en el repo; no afirmar que fue mantenimiento sin comprobarlo.
- Los archivos fueron modificados el 2026-11-16; la auditoría es del 2026-12-19. El snapshot termina en octubre de 2026 y no incluye noviembre, aunque a la fecha de auditoría ya sería un mes cerrado. Actualizar no es automático: el downloader rehace el CSV. No lo hice porque no se pidió y cambiaría la base de resultados.
- El descargador omite silenciosamente cualquier mes con error (`except Exception: print… continue`) y luego sobrescribe el archivo; no hace reintentos ni verificación de completitud. Un CSV aparentemente válido podría estar incompleto. Revisar cobertura después de cualquier descarga y no asumir que una fecha «no disponible» es normal sin investigar.

## 6. Hallazgos de auditoría y deudas (prioridad de fiabilidad)

### A1 — Confirmado: el embudo de Python no cuenta «desde Backtest desde»

- En [`smc_backtest.py`](backtest/smc_backtest.py) 364–493, los incrementos de `arm*`, `conf*`, rechazos, expirados e invalidados ocurren antes de `enRango`; solo `senalL/S` se incrementan dentro de `enRango`. `obBull4H/obBear4H` salen de `hm`, contador acumulado de toda la historia HTF.
- Prueba reproducible: con datos BTC y `desde_ms=2023-01-01`, siguen `armL=222, armS=237, confL=104, confS=88, rechSesgoL=83, rechSesgoS=77`, etc., idénticos a la ejecución completa; solo cambian `senalL` 20→10 y `senalS`11→6 y los trades/PnL. En el CSV, las filas IS y OOS tienen los mismos valores de embudo previo a señales. Por eso `diag_armL=221` en IS no es un conteo de 2019–2022.
- El panel Pine sí incrementa los diagnósticos solo `if enRango` (`SMC_Pro_Estrategia.pine` 395–430, 459–463, 491–577). Prometer «cuenta desde Backtest desde» es correcto para Pine, **no para Python/CSV**.
- El PnL y número de trades por periodo **no** están contaminados por este defecto: las órdenes sí exigen `enRango`. Lo afectado es la explicación del embudo OOS y la comparabilidad con el panel. Arreglo futuro: aplicar la misma condición a todos los contadores, o renombrar el CSV como acumulado histórico; mientras tanto no citar sus embudos como específicos del OOS.

### A2 — Confirmado: `ddMax` no es un drawdown marcado a mercado

`stats` (563–588) solo suma `pnl` realizado al cerrar cada trade y calcula el pico sobre esa serie. No valora la posición abierta ni la fluctuación adversa dentro de la vida del trade. El número del README es un drawdown de curva de operaciones cerradas, útil como medida descriptiva, pero puede infravalorar el drawdown real que mostraría el Probador. No compararlo directamente con el DD de TradingView. Próximo paso de fiabilidad: conservar `ddMax` actual con nombre explícito y añadir MDD sobre equity marcada a mercado.

### A3 — No demostrado: paridad Pine ↔ Python y compilación

- No existe ejecución registrada de Pine en TradingView ni lista de trades de TradingView para comparar. README §6 ya admite que el código no se compiló fuera de allí y que el backtest es aproximado.
- La lógica común coincide en fuente, pero quedan diferencias/modelados: desempate de pivotes, redondeos/tamaño de contrato de TradingView, ATR inicial, ejecución intrabarra (heurística del extremo más cercano), comisión/deslizamiento, `enteras` ausente en Python, cierres al final de datos y posición virtual a cierre sin fricción. Python retrasa el BE a la vela siguiente; el script Pine actualiza el `strategy.exit` al cierre. La gestión de órdenes pendientes y reintentos no está contrastada.
- Antes de decir «el backtest replica la estrategia»: compilar ambos Pine en TradingView; exportar/operar un periodo común; comparar trades, tiempos de entrada, precios, SL, TP, motivo y PnL; documentar las divergencias que sean inevitables por el simulador. Si el usuario ve un error de Pine, pedir mensaje literal, activo y temporalidad.

### A4 — Alcance nuevo: futuros USDT-M cross y rejilla 10x–50x no están implementados

- El baseline actual usa datos **spot** OHLCV de Binance, permite largos y cortos simulados, `apal=5`, y solo aproxima liquidación como distancia porcentual. No hay funding, mark/index price, margen de mantenimiento por tiers, margen cruzado a nivel de cuenta, modelo de liquidación, fee tiers reales, ni datos de contrato (tick/lot/precisión). Las comisiones porcentuales y 2 ticks son hipótesis.
- El input Pine `apal` está limitado a **1..10** y la declaración de la estrategia fija `margin_long=10`, `margin_short=10`; Python no impone maxval al CLI, pero tampoco modela el margen. Por tanto **no se puede probar hoy 20x, 30x, 40x ni 50x en Pine**, y pedir al Probador más de x10 chocaría con su margen. No basta con cambiar la etiqueta del input.
- `apal` en el modelo actual es a la vez tope de notional y filtro de liquidez: `riesgo/close < 0.8×100/apal %`. A x10/x20/x30/x40/x50 los umbrales son 8 %, 4 %, 2,667 %, 2 % y 1,6 % de distancia al stop. A mayor apalancamiento el filtro es más estricto, pero el tamaño sigue siendo el menor entre el de riesgo del 1 % y el tope de apalancamiento. Subir «apal» no significa multiplicar automáticamente el riesgo ni usar siempre ese nivel efectivo. El usuario confirmó que el nivel por posición funciona como **máximo** en el mismo sentido: con 200 USDT y riesgo 1 % (2 USDT), un stop a 1 % dimensiona unos 200 USDT de nocional (~1x efectivo) aunque el máximo configurado sea 20x; no se abren 4.000 USDT. Será la especificación de la variante de futuros, no un cambio del baseline actual.
- En un perpetuo real con margen cruzado, la liquidación depende del saldo total, posiciones, colateral y requisitos de mantenimiento del exchange, no de un 100/apal aislado. A x50 una excursión adversa cercana al 2 % puede liquidar y un hueco/fee puede causar pérdidas superiores al 1 % previsto. No presentar los resultados spot ni una extrapolación de `apal` como validación de futuros.
- Plan futuro coherente con las respuestas: **mantener x5 como baseline congelado**; crear una línea separada de investigación para Binance USDⓈ-M perpetuos USDT-M, cross, BTC/ETH, con niveles 10/20/30/40/50 evaluados por separado, una sola posición a la vez y el mismo riesgo planificado del 1 % sobre los 200 USDT totales. Cada nivel es un **tope máximo por posición**, no un apalancamiento efectivo forzado. Antes de interpretar resultados: obtener velas del contrato correcto + funding + reglas de margen del exchange, simular colateral cruzado y liquidación, costes/fees reales provisionales y slippage por liquidez. La prioridad inmediata sigue siendo A1–A3, no lanzar una optimización de leverage sobre un modelo spot incompleto.

### A5 — Huecos en los datos

Los 269 intervalos ausentes (0,098 %) son pequeños frente a 274.387 velas, pero pueden afectar un 4H o un stop. No hay test de robustez a huecos ni exclusiones de las fechas afectadas. Documentar como limitación; en futuros el problema es mayor (fin de semana no aplica a cripto 24/7, pero sí caídas, mantenimientos y funding).

### A6 — Reglas que suenan distintas a lo que ejecuta el código

No son necesariamente errores; el usuario dijo que el baseline son las reglas y no pidió cambiarlas. Deben aclararse antes de reescribir documentación o lógica:

1. README llama al OB «última vela opuesta»; el código elige la de menor mínimo (alcista) / mayor máximo (bajista) dentro de la ventana. Confirmar que esa es la intención.
2. «Exigir barrido/toma de liquidez» usa cualquier nivel tomado desde el swing, sin exigir cierre de vuelta. El barrido estricto solo es visual. Confirmar si se quería el filtro fuerte o el actual.
3. FVG mínimo 0,25 ATR es solo visual; no filtra los FVG que validan OB. Igual con EQH/EQL: solo dibujo.
4. «Antes de 48 velas»: el código permite confirmación con diferencia exactamente 48 y caduca al superarla. Semántica off-by-one de documentación, no de resultado.

### A7 — Operación y reproducibilidad

- No hay tests de regresión. Cualquier corrección debería fijar primero salidas esperadas (trades y estadísticas) para distinguir un cambio de presentación de uno de comportamiento.
- `barrido.py` fija BTC por ruta y escribe el resultado versionado; no acepta argumento de símbolo. Para ETH hay que replicar la medición fuera del repo o añadir soporte en una tarea posterior, sin pisar la evidencia BTC.
- `--hasta` en Python solo limita el inicio de señales nuevas; una operación abierta antes del corte puede cerrarse después y entra en las estadísticas de ese periodo. Así, una operación de finales de 2022 puede consumir horas de 2023 y contarse en IS. No es un backtest con embargo estricto. Para validación seria, separar por fecha de entrada y/o excluir una ventana de embargo alrededor del corte. En #14 también hay diferencias entre ejecutar todo seguido y correr IS/OOS por separado (424 trades completos frente a 209+214); el distinto estado de posiciones al cruzar el límite es una explicación plausible, no verificada. No sumar tablas como si fueran una única curva.
- Estadística: n pequeño por defecto, intervalos t aproximados, múltiples variantes examinadas, sin corrección por múltiples comparaciones, sin benchmark buy-and-hold, sin análisis de regímenes ni sensibilidad de costes. Todo resultado positivo debe tratarse como hipótesis. Para futuros, repetir con datos que el modelo realmente pueda operar.

## 7. Huellas de la base auditada

SHA-256 de los archivos originales al cerrar la auditoría (los archivos nuevos de memoria no figuran). Si un hash ya no coincide, hubo una edición: inspeccionarla antes de seguir. No usar hashes para sustituir pruebas.

```text
76f24b205fa0decc8ec4d8ca81db24f6182a2ca466fdcc61caa9074185e480b9  backtest/barrido.py
2594879cb671b36a8250744be9e4173ae08bb287d3a85329af7a0a306010225a  backtest/data/BTCUSDT-15m.csv
268bd3ea13ef975980201af4a4f62986d4ecd3d4092b0f36e04f84f9895a1163  backtest/data/ETHUSDT-15m.csv
8c9013331040b8166a0ef5d518c11b4dbdebbe0df6ef346aa76f7b4dca8d2f76  backtest/descargar_datos.py
c1e9fc5927a640636eeeb34c8c8ef5ebc9102d498ae85a6865f23c54ebd7aaaa  backtest/resultados_barrido.csv
5eef0ad04ad4a69b37cea84328b47ecccc3971d52026df67feb0d3355276fb7b  backtest/smc_backtest.py
b43b48165b97505afa80d0e9b5f83d7eabd1b98704882debea6b2ec1f3b2b2f5  README.md
69844402c843a494f30c33ebbc1922f5f75a00b46c16e6f58fccb931984dbd2e  smc/README.md
8b677dffb1fa8b4934b7d7249529d7b322f559a2fe4b85474fd4c31eeacbfcac  smc/SMC_Pro_Estrategia.pine
b530d2d2ec4b2212957e2d9fe10de58f1140546a40fba2e4f8b4539fd728d6f5  smc/SMC_Pro_Indicador.pine
```

Comandos de referencia, desde el directorio padre del proyecto:

```powershell
python -B .\TradingView-claude-happy-maxwell-96bppr\backtest\smc_backtest.py
python -B .\TradingView-claude-happy-maxwell-96bppr\backtest\smc_backtest.py --datos .\TradingView-claude-happy-maxwell-96bppr\backtest\data\ETHUSDT-15m.csv
python -B .\TradingView-claude-happy-maxwell-96bppr\backtest\smc_backtest.py --soloChoch 0 --toque Borde --maxUsos 2 --reqSweep 0 --reqFvg 0
```

Para el barrido: copiar script y datos a una carpeta temporal y ejecutar allí `python -B barrido.py`; comparar el CSV resultante por filas. No ejecutarlo directamente si no se quiere reemplazar la evidencia versionada. La salida por consola en Windows puede mostrar mal los acentos; los números son los mismos, y `PYTHONIOENCODING=utf-8` evita el problema.

## 8. Preguntas abiertas y próximos pasos acordados

### Ya respondido (no volver a preguntarlo)

Investigación/validación como base · baseline original separado de experimentos · Binance USDⓈ-M perpetuos con margen USDT cruzado · capital total planificado de **200 USDT** en la cuenta cruzada · rejilla por separado 10x/20x/30x/40x/50x, configurada **por posición** y no como multiplicador global · cada nivel es el **máximo permitido** y el tamaño sigue por riesgo del 1 % (no se fuerza el nivel efectivo) · **una sola posición abierta a la vez** · costes actuales provisionales · fiabilidad primero · **PWA para escritorio y móvil con backend en la PC del usuario** · **primero paper trading con datos reales en vivo** · cambios de parámetros con snapshot por operación, efecto desde el siguiente trade · **Detener = no abrir más y seguir gestionando la posición actual**, con «Cerrar todo» separado.

### Pendiente de decisión para construir la app

1. **Acceso remoto:** el usuario respondió que **también quiere usarlo fuera de casa**. Se implementó y documentó la vía Tailscale Serve privado; falta instalar Tailscale en PC/móvil e iniciar sesión para activarlo. No usar Funnel ni abrir puertos. Ver `app/docs/ACCESO_REMOTO.md`.
2. **Notificaciones:** ¿quieres avisos en móvil/escritorio de señal, apertura, cierre, error o desconexión? No se preguntó aún; el MVP no tiene push.
3. **Inicio automático:** ¿la app de escritorio debe arrancar el backend con Windows, quedar en segundo plano y recuperarse tras reinicio? El backend ya recupera estado al reiniciar, pero el arranque automático de Windows no está configurado ni decidido.
4. **Alcance del panel:** el MVP expone 40 parámetros que afectan al motor en siete grupos, con validación y versión. Los colores/paneles/dibujos visuales de Pine quedan fuera; `eqTol` se conserva por compatibilidad sin efecto en señales. Revisar con el usuario si falta algún control al hablar de “todos”.

### Pendiente de definir antes de implementar futuros

1. **Fee tier y colateral:** ¿VIP0 estándar, descuento BNB, u otro? ¿El colateral cruzado será solo USDT o incluye otros activos? El capital total previsto ya está confirmado: 200 USDT; no volver a preguntarlo.
2. **Funding y precios:** ¿incluimos financiación histórica recibida/pagada en cada posición, y usamos mark price para liquidación y last price para ejecución? ¿Qué fuente de datos de perpetuos y de funding se usará? Aún no se ha elegido; no inventarla.
3. **Ventana temporal y alcance:** ¿mantener BTC/ETH 2019–2026 y añadir noviembre 2026 ya cerrado? ¿Se incluyen otros pares USDT-M? No descargar ni borrar datos sin pedirlo; no usar resultados actuales como si ya fueran de futuros.

### Aclaraciones de reglas que conviene confirmar con el usuario (no bloquean la memoria)

- ¿«Última vela opuesta» significa la de mínimo/máximo extremo que implementa el código o literalmente la última vela bajista/alcista anterior a la ruptura?
- ¿«Exigir liquidez previa» quería decir cualquier pool tomado desde el swing (implementación actual) o un barrido estricto con mecha y cierre de vuelta?
- ¿El filtro visual de 0,25 ATR para FVG debe seguir siendo solo de dibujo o debería afectar también a la validación del OB? Cambiarlo sería una nueva variante, no una corrección silenciosa.

### Orden propuesto para las próximas sesiones (no ejecutado aún)

1. **Preservar evidencia:** backup/hashes y una salida golden del baseline antes de editar; sin Git, no reemplazar archivos originales sin copia.
2. **Fiabilidad A1:** corregir alcance de contadores de diagnóstico (o etiquetarlos honestamente) y regenerar informe; **A2:** separar DD realizado de MDD marcado a mercado; aclarar limitaciones de `--hasta` y pruebas de regresión.
3. **Validar TradingView:** compilar ambos Pine con el usuario, ejecutar un periodo y contrastar operaciones con Python. Documentar diferencias; no prometer paridad exacta.
4. **Construir el MVP de producto (paper local):** esquema de configuración versionado y motor de paper trading con datos en vivo; persistencia de estado/trades/config; API de control; luego PWA instalable con panel de parámetros, estado, botones y registro. Detalle en §10.
5. **Ampliar a futuros como experimento separado:** primero especificación y datos reales de Binance USDT-M perpetual cross; funding, tiers de margen, liquidación, tick/lot, fees. Después habilitar la rejilla 10x–50x, reportando cada nivel con n, media R, intervalos, liquidaciones, exposición y DD marcado a mercado. No promover ninguno a recomendación ni a dinero real.
6. **Fase live posterior:** solo tras validar el motor y la app paper, con autorización explícita del usuario, credenciales limitadas en el backend, protecciones del exchange y pruebas de fallos. No está autorizada ahora.
7. **Si el usuario lo pide:** más validación out-of-sample con embargo, sensibilidad a costes/funding, benchmark y nuevas reglas, sin tocar el baseline.

## 9. Registro de sesiones (añadir al final, no sobrescribir)

### 2026-12-19 — Sesión 1, auditoría inicial

- **Pedido:** analizar el proyecto por completo, crear un diario persistente para futuras sesiones y hacer preguntas para ampliar el conocimiento.
- **Hecho:** inventario completo de 11 archivos (2 CSV grandes, 2 Pine, 3 Python, 2 README, 1 CSV de resultados); lectura íntegra de documentación, Pine y Python; comprobación de consenso textual de bloques comunes; prueba de cobertura/calidad de datos; ejecución de baseline BTC/ETH, #14 BTC/ETH, barrido BTC completo en copia temporal y barrido exploratorio ETH en copia temporal; reproducción del defecto A1 con distinto `desde`.
- **Resultados:** cifras del README confirmadas; baseline sin ventaja demostrable; #14 no significativa y pierde en ETH; A1 confirmado; A2–A7 documentados; sin cambios al código/datos/resultados existentes.
- **Preguntas y respuestas:** investigación/validación; reglas originales base y experimentos separados; Binance USDⓈ-M perpetuos, USDT, cross; rejilla separada 10x–50x; defaults provisionales; fiabilidad primero. La primera respuesta «spot» fue sustituida por «futuros» y se dejó constancia.
- **Artefactos nuevos:** este diario y el puntero de carga para agentes. No se modificó ningún archivo preexistente.
- **Próximo paso:** esperar nueva instrucción; si es continuar, seguir el orden de §8 y resolver primero las aclaraciones de alcance que impidan implementar con seguridad.

### 2026-12-19 — Sesión 2, aclaraciones de capital y apalancamiento

- **Respuesta del usuario:** su capital serían **200 $ en total dentro del margen cruzado**; el apalancamiento es **por cada posición**, no global.
- **Incorporado:** §0 distingue capital total compartido de asignación por posición; la rejilla 10x–50x se configura por posición. El baseline y el código no se modificaron.
- **Aclaración posterior:** cada nivel de la rejilla será el **máximo permitido por posición**; el tamaño sigue calculándose por riesgo del 1 % del capital y puede usar menos apalancamiento efectivo. Se mantiene **una sola posición abierta a la vez**. El ejemplo de 200 USDT, stop al 1 % y nivel 20x se documenta en §6-A4 para no confundir margen con riesgo.
- **Sigue abierto:** tarifa/colateral/funding, ventana y aclaraciones semánticas de §8. No se modificó código, baseline ni datos.

### 2026-12-19 — Sesión 3, visión de producto: app de control

- **Pedido del usuario:** una interfaz como app de escritorio y móvil para configurar allí todos los parámetros del bot, ponerlo a correr o detenerlo y ajustar la estrategia desde un panel.
- **Respuestas:** PWA para ambos con backend central · el motor se ejecuta en la computadora del usuario · primero paper trading con datos reales en vivo y dinero real después · la operación abierta conserva sus parámetros y los cambios rigen desde la siguiente · Detener deja de abrir y mantiene la posición actual protegida, con «Cerrar todo» como acción aparte.
- **Incorporado:** §0 y §8; nueva especificación de producto y arquitectura propuesta en §10. Punteros `AGENTS.md` actualizados con la dirección.
- **Límite:** solo levantamiento de requisitos. No se creó backend, base de datos, PWA, motor en vivo ni conexión a exchange; los archivos originales del proyecto siguen intactos.
- **Próximo paso:** si el usuario pide avanzar, concretar decisiones abiertas de §8 y comenzar por el MVP local paper de §10 respetando fiabilidad primero. No saltar a dinero real.

## 10. Visión de producto confirmada: app de control (implementada en MVP v0.2.0)

### 10.1 Experiencia que quiere el usuario

Una **PWA instalable** —se abre como app en escritorio y móvil y ambos ven el mismo estado— con un panel donde pueda:

- editar los parámetros de la estrategia y riesgo de forma comprensible, no tocando código;
- poner el bot a correr y detenerlo desde la interfaz;
- ver estado real (¿corriendo?, ¿buscando entrada?, ¿posición abierta?, modo paper/live), precio/velas o al menos última actualización, posición, PnL, trades y errores;
- cambiar ajustes sin alterar la operación ya abierta: cada trade guardará la instantánea de configuración con la que nació y los cambios quedarán como pendientes para la siguiente;
- usar «Detener» para dejar de abrir y «Cerrar todo» como acción separada, explícita y confirmada;
- en la primera versión todo será **paper trading con datos reales en vivo**, no órdenes reales.

No confundir esta visión con lo existente: Pine no permite a una app externa cambiar sus inputs, arrancar o detener una estrategia. El motor del bot tendría que vivir en el backend propio; los Pine pueden quedar como laboratorio, dibujo y referencia de reglas, no como motor controlado por la PWA.

### 10.2 Arquitectura objetivo propuesta (sujeta a diseño técnico)

```text
[PWA instalada en PC]  [PWA instalada en móvil]
             \             /
      misma interfaz, estado compartido
                     |
          conexión local segura (HTTPS/WSS)
                     |
[Backend en la computadora del usuario]
  API de configuración y control · auth de usuario
  motor SMC en tiempo real · paper broker
  estado persistente (SQLite u equivalente)
  configuración versionada · trades con snapshot · logs/auditoría
  reloj/eventos/reconexión/recovery
                     |
      datos públicos de mercado en vivo
         (fase paper: sin claves ni órdenes)

[Fase live posterior y separada]
  adaptador de órdenes Binance USDⓈ-M · claves solo en backend
  protección SL/TP en exchange · conciliación con posiciones reales
```

**Stack efectivamente implementado:** backend Python con FastAPI/Uvicorn, SQLite local, SSE para estado y sondeo REST público de Binance USDⓈ-M cada 2 s. La PWA se construyó en HTML/CSS/JavaScript sin framework ni build, para reducir dependencias; no se usó TypeScript. Hay servidor local, no nube: la PC debe estar encendida/despierta y el móvil acceder por la red privada Tailscale Serve con HTTPS. El detalle real, comandos, pruebas y limitaciones está en `app/README.md` y §11. El sondeo WebSocket se probó y conectaba pero no entregaba mensajes en esta red; se eligió REST como mecanismo fiable.

### 10.3 Reglas de dominio que debe respetar el MVP

- Una sola posición abierta a la vez; 200 USDT de capital paper total; baseline original separado de experimentos. Los defaults actuales del baseline siguen siendo la referencia; las variantes de futuros/leverage se habilitan solo cuando su modelo esté validado.
- El botón que arranca debe distinguir **motor activo buscando entradas** de **detenido con posición aún gestionada**. En paper, Detener no termina el proceso que vigila el SL/TP; si el backend cae completamente, al volver debe reconciliar/recuperar el estado y no duplicar posiciones ni trades.
- Los cambios de configuración son versionados y validados (rangos, tipos, combinaciones incoherentes). Una operación abierta usa siempre su snapshot original; la siguiente usa la última configuración guardada. La UI indica valores activos, cambios pendientes y versión.
- Las acciones de control deben ser idempotentes y auditables (quién/cuándo/qué), con estados de carga/error visibles. «Cerrar todo» no se confunde con «Detener».
- Datos en vivo: usar datos públicos de Binance coherentes con el mercado acordado; no presentar velas spot como si fueran perpetuos. Los precios/velas deben indicar fuente, temporalidad y última actualización. El motor en vivo necesita su propia validación contra el backtest antes de considerarse fiel.
- Fase paper: sin API keys, sin órdenes reales, sin promesas de rentabilidad. PWA y backend deben etiquetar claramente PAPER; la interfaz no puede parecer que opera dinero real.

### 10.4 Primer corte de producto propuesto

1. **Hecho:** esquema de parámetros, persistencia SQLite, motor paper, feed REST en vivo y recuperación al reinicio.
2. **Hecho:** API de control y estado, SSE, iniciar, detener entradas, cerrar todo, snapshot, historial y logs.
3. **Hecho y probado en local:** PWA responsive/instalable en escritorio y móvil con auth local. Remoto fuera de casa: preparado con Tailscale Serve; pendiente la instalación/login del usuario.
4. **No hecho, fase posterior:** live con Binance USDT-M real, funding, margen cruzado real y liquidación; no autorizado. Tampoco hay aún notificaciones push ni inicio automático de Windows.

### 2026-12-19 — Sesión 4, construcción del MVP paper y preparación del acceso remoto

- **Pedido:** empezar a construir la app y permitir también acceso fuera de casa.
- **Implementado:** proyecto nuevo `app/` con paquete `smcdesk` y PWA estática; backend local FastAPI/Uvicorn en `127.0.0.1:8765`, base SQLite `app/var/smc_control.sqlite3`, autenticación local scrypt, cookie HttpOnly/SameSite Strict, CSRF, límite de intentos, CSP; configuración versionada de 40 campos; paper broker con snapshots por trade; SQLite para cuenta/posición/trades/logs/usuarios/sesiones; SSE más polling; feed REST público de futuros USDⓈ-M cada 2 s; recovery de posición/config al reiniciar.
- **PWA:** interfaz oscura responsive en español con acceso, resumen, parámetros y actividad; instalar como app, service worker solo para shell estático. Capturas en `app/docs/screenshots/`; probada con Edge 159 y Playwright en 1440 px y 390 px, sin errores de consola ni overflow horizontal.
- **Controles comprobados en navegador:** crear acceso, precio público en vivo, Iniciar/Detener, editar `apal` 5→20 y guardar versión nueva, rechazo cliente de 99, descartar/restaurar baseline, diálogo de reset; con posición paper sembrada: Detener conserva posición y «Cerrar todo» pide confirmación, cierra y registra trade. Todo en instancias temporales; no se operó dinero real.
- **Pruebas backend:** `21 passed` (config, cálculos de qty/comisiones, SL/TP/BE/tiempo, snapshot, recovery, reset protegido, auth/CSRF y bloqueo de mercado). Se revirtió la lectura de resultado realizado para excluir la comisión de entrada de una posición aún abierta: el resultado realizado es de trades cerrados; la comisión pagada se muestra aparte.
- **Acceso remoto:** el usuario quiere fuera de casa. Se eligió Tailscale Serve privado (no Funnel, no puertos públicos). Está listo el mecanismo de cookies Secure detrás de proxy HTTPS y la guía `app/docs/ACCESO_REMOTO.md` + `scripts/tailscale_serve.ps1`. **No está activado**: falta instalar Tailscale en PC/móvil e iniciar sesión. No afirmar que el móvil ya entra desde fuera.
- **Privacidad/seguridad:** la primera contraseña local aún no se ha creado en la base destinada al usuario; no hay API keys ni live. No usar ni exponer `app/.venv`, `app/var` o logs de pruebas como secretos.
- **Archivos originales:** Pine, Python de backtest, CSV y resultados siguen con los hashes de §7. La app es aditiva.
- **Próximo paso:** abrir/entregar el panel local, usuario crea su contraseña; si quiere remoto, instalar Tailscale y ejecutar la guía. Después: notificaciones/inicio automático si se piden y, antes de live, cerrar las brechas de modelo de futuros de §6-A4. No presentar este MVP como paridad TradingView ni rentabilidad.

### 2026-12-19 — Sesión 5, DesDiBot 0.2.0: identidad, gráfico y selector Demo/Real

- **Pedido:** llamar al bot **DesDiBot**; mostrar/ocultar contraseña con «ojito»; añadir al dashboard gráfico de velas con herramientas e indicadores; opción para cambiar de Demo/paper a cuenta real; explicar depósito/retiro.
- **Hecho:** renombrada toda la identidad visible a DesDiBot y versión 0.2.0; ojo en contraseña y confirmación (cambia type password/text, aria-pressed, se restablece a oculto al mostrar login); gráfico Lightweight Charts v5.4.0 local con velas, precio, zoom/arrastre, lectura OHLCV y cambio de símbolo/intervalo; persistencia de preferencias, indicadores y dibujos; selector de modo con Real bloqueado; guía de cuenta real y fondos.
- **Gráfico:** datos públicos reales de futuros BTCUSDT/ETHUSDT vía `GET /api/chart/candles` autenticado, independiente de la configuración del bot. Indicadores: Volumen, EMA20, EMA50, SMA200, Bollinger(20,2), VWAP diario, RSI14 y MACD(12,26,9). Dibujos: tendencia, horizontal, rectángulo, Fibonacci y medición; deshacer/limpiar. Se probó cambio a 1h/ETHUSDT y persistencia de indicadores/dibujos tras recargar. Corregido error API del gráfico (`getVisibleLogicalRange`, no `visibleLogicalRange`) durante pruebas.
- **Modo:** default Demo (`trading_mode=demo`). `GET /api/mode` lista ambos modos y cuatro bloqueos Real; `POST /api/mode` con `real` responde 409 `real_not_ready`; demo es idempotente. No hay adaptador, formulario ni claves reales. El usuario pidió la opción, no se simuló que la cuenta real estuviera conectada.
- **Fondos:** documentado que DesDiBot nunca deposita/retira: USDT se consigue y mueve en Binance (Spot/Funding ↔ billetera USDⓈ-M Futures); retiro con posiciones cerradas y desde Binance. Guía `app/docs/CUENTA_REAL_Y_FONDOS.md`; claves futuras sin permiso de retiro, almacenadas solo en backend.
- **Pruebas:** 23 pruebas backend verdes; Edge 159/Playwright: ojo mostró/ocultó, 7 canvas del gráfico, indicadores con valores RSI/MACD, cinco herramientas guardaron cinco tipos, undo a 4, Borrar todo con confirmación a 0, preferencias ETH 1h persisten, modal Real con 4 bloqueos, 1440px y 390px sin overflow ni errores de consola.
- **Capturas actuales:** `app/docs/screenshots/09..16-desdibot-*.png`; se retiraron las capturas del nombre anterior. `app/README.md` actualizado. **Estado preservado:** al relanzar el backend definitivo se comprobó que el usuario ya había usado el panel: `users=1`, `bot_enabled=1`, configuración v1, 200 USDT, sin trades. Se reinició con v0.2.0 sin tocar la base; se conservaron su acceso y su decisión de tener el bot activo en Demo. No restablecer la cuenta, no pedir ni mostrar su contraseña. El backend definitivo queda en `http://127.0.0.1:8765` con las pruebas hechas en bases temporales separadas.

### 2026-12-19 — Sesión 6, DesDiBot 0.3.0: cuenta real en solo lectura

- **Pedido:** cómo implementar la cuenta real y crear una sección en Parámetros para conectarla.
- **Decisiones del usuario:** esta primera fase será **solo lectura** (sin órdenes reales); cuenta real sin posiciones ni órdenes abiertas; no sabe crear la API key y necesita guía paso a paso; acepta **testnet primero y luego una orden real mínima con confirmación explícita** antes de automatizar dinero real.
- **Implementado:** `v0.3.0`; sección destacada «Conectar cuenta real · SOLO LECTURA» al inicio de Parámetros con guía de 6 pasos, formulario local API Key/Secret (ojos), casilla de confirmación, estados conectado/error, saldo/margen/disponible/PnL, posiciones, órdenes abiertas, actualizar lectura y desconectar con confirmación. API `/api/real-account` GET, `/connect` POST, `/refresh` POST, DELETE; todas autenticadas y mutaciones CSRF.
- **Seguridad:** `vault.py` cifra/descifra con Windows DPAPI del usuario actual; SQLite guarda solo ciphertext. API nunca devuelve Key/Secret, inputs se limpian, no localStorage, logs no contienen secretos. Cliente Binance HMAC usa exclusivamente GET: `/fapi/v1/time`, `/fapi/v2/account`, `/fapi/v1/openOrders`; no hay método de órdenes. Errores de permisos de Binance no son sesión local expirada y no guardan nada. Corregido bug detectado: 401 upstream de Binance cerraba sesión del panel; ahora solo `unauthorized` local y Binance se mapea a 400 con código `binance_permissions`.
- **Pruebas:** **26 passed** (incluye DPAPI roundtrip/tamper, conexión simulada, refresh, delete, cifrado en DB, no fuga de secretos, modo Real sigue bloqueado). Prueba real con clave ficticia: Binance respondió -2014 y el cliente lo mostró como rechazo de permisos/clave sin guardar. Playwright: guía 6 pasos, rechazo primero, conexión simulada con saldo/posición, inputs vacíos, sin secreto en DOM/localStorage, modal Real sigue bloqueado, desconexión; 1440px y 390px sin overflow. Capturas 17–19 usan datos simulados, no cuenta real.
- **Estado producción:** base del usuario conserva su acceso/config y estado del bot; no se introdujo ninguna API key real. Las pruebas usaron bases temporales. Reiniciar backend definitivo con v0.3.0 al terminar; se preserva todo.
- **Siguiente paso:** usuario crea su API key siguiendo guía y la introduce únicamente en la sección local; verificar conexión real. Después, si lo pide, construir adaptador de **testnet** para órdenes y protecciones; no habilitar ejecución real hasta pruebas y confirmación. Cuenta real de solo lectura no vuelve `ready=true` el bloqueo de trading.

### 2026-12-19 — Sesión 7, DesDiBot 0.4.0: tema claro/oscuro y logos propios

- **Pedido:** agregar modo claro y oscuro al proyecto con botón de luna/sol para alternar; usar los cuatro logos aportados por el usuario para claro/oscuro y favicon; organizar esas imágenes en la carpeta correspondiente.
- **Imágenes recibidas:** cuatro PNG en la carpeta exterior de trabajo, movidos sin modificar a `app/assets/brand/originals/`: horizontal claro (texto azul oscuro/turquesa), horizontal oscuro (blanco/turquesa), monograma DB claro y monograma DB oscuro. Hash SHA-256 verificados antes/después del traslado y fijados en prueba. Nombres nuevos: `desdibot-wordmark-{light,dark}.png`, `desdibot-monogram-{light,dark}.png`; `light` = para fondo claro (texto oscuro), `dark` = para fondo oscuro (texto blanco).
- **Derivados:** `scripts/prepare_brand_assets.py` (Pillow) recorta transparencia y reduce a wordmarks741×128 RGBA y monogramas512×512 en `app/static/brand/`; genera favicons PNG64×64 theme-specific, `app/static/favicon.ico` multi-size, y reemplaza iconos PWA 180/192/512 por monograma oscuro sobre fondo de marca opaco. Retirado antiguo `icons/favicon.svg`. Vista de control en `app/docs/brand-preview.png`.
- **Tema:** `static/theme-init.js` síncrono antes de CSS aplica `data-theme` desde `localStorage('desdibot_theme')` (default dark) y actualiza favicon/theme-color antes de pintar. `static/theme.css` contiene marca, botón sol/luna y paleta clara; `styles.css` añade variables `html[data-theme="light"]`. Botones con iconos sol y luna en acceso (`btn-theme-auth`) y topbar (`btn-theme`). Preferencia local, sobrevive recarga; no sincroniza entre dispositivos ni modifica backend/estrategia/modo. `chart.js` tiene paletas dark/light y `refreshTheme()` actualiza velas, ejes, grid, crosshair, volumen, overlays, mini RSI/MACD, etiquetas y dibujos sin perder datos.
- **Pruebas:** **28 passed** (nuevas pruebas de shell/theme/assets y hashes de originales). Edge/Playwright: tema oscuro inicial y claro al alternar; `data-theme`, `theme-color`, favicon, logo correcto, aria-label y localStorage comprobados; recarga conserva; en acceso, dashboard, parámetros, actividad, modos, cuenta real conectada simulada y confirmación claro se ven bien; móvil390 px claro/oscuro sin overflow. Con8 indicadores activos y3 dibujos, alternar claro→oscuro conserva21 canvas y7 nodos SVG sin errores. Capturas finales20–27 en `app/docs/screenshots/`;09–19 son historial de identidad anterior.
- **Producción:** reiniciar backend definitivo con0.4.0 conservando `users=1`, configuración, cuenta y credenciales (no había credenciales reales ni se tocaron). No modificar originales Pine/backtest/datos.

### 2026-12-19 — Sesión 8, DesDiBot 0.4.1: contraseña se borraba al escribir despacio

- **Reporte del usuario:** al escribir la contraseña, si tardaba unos 2 segundos se borraba.
- **Reproducción real en Edge:** entrar al dashboard, cerrar sesión y escribir la clave con retrasos. El intervalo del gráfico (`DB.timer` cada3s en `chart.js`) seguía activo aunque `#app-shell` estuviera oculto: `refresh()` solo miraba `#view-dashboard.hidden`, no el contenedor oculto. La consulta `/api/chart/candles` daba401, `api()` llamaba `showAuth()` y este limpiaba ambos inputs. Se observaron llamadas a +0.94s y +3.95s después del logout; el campo quedó solo con el último carácter. Varias respuestas401 tardías también sobrescribían el mensaje «Sesión cerrada» por «Tu sesión expiró».
- **Corrección:** `showAuth()` ahora solo limpia/resetea los campos si la pantalla de acceso no estaba ya activa (`state.authReady` + `alreadyAsking`). `api()` ante401 solo llama `showAuth` en la primera expiración; respuestas tardías no tocan el formulario. `showAuth` y401 llaman `DesDiChart.pause()`; `refresh()` retorna si auth-screen visible; `enterApp` pone authReady=false y `DesDiChart.init()` reanuda el intervalo al reingresar. Export `{init,refresh,refreshTheme,pause,resume}`. `sw.js` caché v5; versión app0.4.1.
- **Verificación:** escritura lenta de clave temporal con delay220ms y seis muestras de1s: antes se borraba, ahora todas las muestras completas. Tras logout no hubo ninguna llamada API del gráfico y el mensaje de cierre permaneció; al reingresar las consultas de velas reanudaron (~0.17s y ~3.17s). Prueba de expiración real con cookies eliminadas:401 única, auth aparece, la clave se mantiene en seis muestras y no hay401 posteriores. `node --check` correcto; pytest se actualiza a v0.4.1.
- **Estado:** sin cambios en backend productivo salvo número de versión/caché. Reiniciar job definitivo con0.4.1 y conservar usuario/config/cuenta.

### 2026-12-19 — Sesión 9, inicio de la fase Binance Futures Testnet

- **Autorización del usuario:** «si comencemos con esa fase» tras acordar: construir adaptador → probar con exchange simulado → credenciales Testnet → prueba controlada → solo mucho después orden real mínima con confirmación explícita. No usar ni modificar la API real de solo lectura ni enviar dinero real.
- **Hecho:** `smcdesk/testnet.py` aislado con `BinanceTestnetClient` (solo host `testnet.binancefuture.com`, HMAC REST, time sync, exchangeInfo/klines, cuenta/posiciones/órdenes, leverage/marginType, MARKET/STOP_MARKET/TAKE_PROFIT_MARKET/query/allOpenOrders) y `TestnetExecutionAdapter` (`prepare_entry`, `execute_entry`, `close_position`, `recover`, `_flatten`). No importado aún por API/servicio/frontend; no hay persistencia de credenciales Testnet ni botón para operar.
- **Seguridad implementada:** tamaño con Decimal según filtros reales; entrada solo con cuenta unilateral limpia y sin posiciones/órdenes; leverage/margen cruzado; `newClientOrderId` idempotente; STOP_MARKET y TAKE_PROFIT_MARKET contrarios closePosition workingType MARK_PRICE; si falla protección, cancela y cierra reduceOnly con confirmación; si no confirma, `emergency_unconfirmed` incierto; timeout de entrada no se reenvía, consulta misma orden; recuperación clasifica sin enviar órdenes.
- **Pruebas:** `tests/test_testnet_execution.py` 12 nuevas con `SimulatedTestnetExchange`; suite total **40 passed**. Smoke real solo endpoints públicos y clave ficticia rechazada `-2014`→`testnet_permissions`. Reglas reales leídas: BTCUSDT tick0.10 step0.0001 minNotional50 maxMarket120; ETHUSDT tick0.01 step0.001 minNotional20 maxMarket10000.
- **Pendiente inmediato:** persistencia DPAPI separada, API/UI Testnet, loop de velas Testnet, señal→orden, persistencia/recovery, risk limits/kill switch, prueba con credenciales Testnet reales. Documento `app/docs/TESTNET.md`; README actualizado. La base de producción y la API real de lectura no se tocaron; backend0.4.1 sigue corriendo sin cambios runtime.

### 2026-12-19 — Sesión 10, DesDiBot 0.5.0: Testnet integrado en backend y panel

- **Pedido:** «okey haz las implementaciones restante(s)» tras el primer hito del adaptador. Se implementó la fase Testnet utilizable desde el panel, siempre con dinero ficticio; no se usó ni tocó la API real de lectura.
- **Backend:** `smcdesk/testnet_service.py` (`TestnetTradingService`) con credenciales Testnet DPAPI separadas (`testnet_credentials`), posición/historial propios (`testnet_position`, `testnet_trades`), meta Testnet y logs `testnet.*`. `market.fetch_klines/fetch_recent` aceptan `base_url`; Testnet consulta velas públicas de `TESTNET_BASE`, nunca las de producción para disparar órdenes. Al armar descarga historial y **omite señales históricas**; solo procesa velas cerradas nuevas. Motor SMC + snapshot de config, sizing/riesgo, entrada protegida, cierre manual/tiempo máximo, detección SL/TP del exchange, recuperación, bloqueo por estado incierto.
- **Controles y seguridad:** `/api/testnet` GET, connect, refresh, DELETE, settings PATCH, start, stop, close-all con confirmación, reconcile; auth+CSRF. Testnet y Demo no se arman simultáneamente; no se inicia Testnet con posición Demo abierta; no cambia symbol/chartTf Testnet armado o en posición. Límites diarios por defecto 5 USDT ficticios/3 ops editables. BE automático no soportado y start se rechaza hasta desactivar `usarBE` en Parámetros. PnL/R local = bruto − comisión configurada estimada, sin funding; saldo/posiciones de exchange son autoritativos.
- **UI:** vista/nav `Testnet`, conectada al tema claro/oscuro y móvil; guía 6 pasos para credenciales de testnet.binancefuture.com; formulario local con confirmación; saldo/posiciones reales Testnet, controles, estado bloqueado, riesgo editable, posición local con SL/TP, trades y logs; chips top/sidebar cambian a TESTNET solo armado/con posición; cierre/desconexión confirmados; polling status cada3s (corregido timer que `startLive→closeLive` borraba). `static/testnet.css`; service worker v6. Versión 0.5.0.
- **Pruebas:** `tests/test_testnet_execution.py` 12 + `tests/test_testnet_service.py` 8 =20 nuevas; suite **48 passed**. Edge/Playwright: conectar simulado → wallet200/tag DETENIDO → guardar límites3/2 → armar TESTNET → inyectar señal patched → UI EN POSICIÓN LARGO 47.000 SL46.500 TP48.500; cambiar a claro sin errores; Cerrar todo con confirmación → sin posición,1 trade, PnL local estimado−0,19; detener/desconectar → DEMO; móvil390 sin overflow. No se enviaron órdenes reales; todo exchange simulado.
- **Pendiente / próxima acción:** usuario obtiene API key/secret de Testnet (sitio oficial, no la real) y las conecta en la vista Testnet. Luego observar primera prueba real con saldo ficticio. Posibles fallos de formato de órdenes Testnet reales se diagnostican con logs; no desactivar protecciones. BE dinámico y comisiones/funding finos quedan fuera de 0.5.0 explícitamente documentados. Backend definitivo debe reiniciarse con0.5.0 conservando estado; la cuenta real sigue solo lectura y su saldo futuros0.

### 2026-12-19 — Sesión 12, evaluación inicial de la propuesta «Cierre de ciclos»

- **Pedido:** analizar la estrategia «Cierre de ciclos» y entregar un resumen breve. La propuesta es independiente del baseline SMC Pro: sesgo H4/H1, cierre de ciclo y línea de tendencia en H4 (A) o H1 (B), confirmaciones y entrada en M5, SL técnico con buffer, TP a 3R y gestión sobre 200 USD.
- **Hecho:** evaluación cualitativa de coherencia y especificación; sin implementación, cambios de código/datos ni backtest. Los resultados históricos de SMC Pro no son evidencia de esta variante.
- **Valoración:** secuencia de filtros y disciplina de riesgo razonables; el R:B 1:3 no demuestra ventaja (aprox. 25 % de aciertos para cubrir costes brutos). Complejidad y filtros secuenciales elevan el riesgo de sobrerrespuesta y de muestra escasa.
- **Huecos antes de programar:** posible contradicción entre «no mezclar H4/H1» y usar ambos para el sesgo; definiciones objetivas de swing confirmado, tendencia clara, línea con dos toques, rechazo y rango 2–5; SL de la Variante A no especificado; timer/ambigüedad secuencial de la Variante B; referencia temporal y precios ejecutables para el corte de 0.30R; base y periodo de cómputo de límites de pérdida y pausas; apalancamiento, margen, liquidación, funding y fees. En backtest, solo información confirmada y cerrada, embargo temporal, walk-forward real y DD marcado a mercado.
- **Próximo paso:** si se pide desarrollar, convertir primero las reglas en especificación determinista y backtest separado para A/B y sus variantes. El baseline y la app no se tocaron.

### 2026-12-19 — Sesión 13, backtest separado de «Cierre de ciclos»

- **Pedido:** ejecutar un backtesting de la propuesta para ver si es rentable. Se dejó aislado en `../backtest_cierre_ciclos/`; no se tocaron código, datos ni cuentas de `smc/`, `backtest/` ni `app/`.
- **Datos:** 332 zip mensuales públicos de Binance Vision (M1 y FundingRate de BTCUSDT/ETHUSDT) verificados contra `.CHECKSUM`; 3.637.440 velas M1 por símbolo, 2020-01-01→2026-11-30 UTC, cero minutos faltantes. M5/H1/H4 agregados desde M1; señales solo con velas cerradas y pivotes confirmados a `p+2`. Contrato e hipótesis en `../backtest_cierre_ciclos/SPEC.md`; informe en `REPORT.md`.
- **Motor:** `signals.py` (sesgo H4/H1, ciclos, líneas, microestructura M5, A/B), `portfolio.py` (cantidad por riesgo, lote, brackets SL/TP a 3R, ejecución M1, comisión 0,05% por lado, spread 1 tick, deslizamiento 2 ticks, Funding real, límites de riesgo), `run_backtest.py` (primario y sensibilidades), `tests/test_engine.py` (14 pruebas, verdes). Python con `-B`.
- **Resultado primario:** Config A (H4) cero disparos en ambos símbolos/variantes: el requisito literal H4 de dos últimos lows descendentes choca con confirmar un low más alto en el tramo derecho. Config B (H1) cuatros corridas activas: BTC Entrada A 79 ops, −29,07 USD, PF 0,587; BTC Entrada B 66 ops, −30,06, PF 0,499; ETH Entrada A 177 ops, −11,98, PF 0,919; ETH Entrada B 100 ops, −16,60, PF 0,809. Tres de cuatro tocaron el límite de DD 15%; ninguna cumple PF>1,3 ni expectancy positiva. Detalle por IS/OOS/WF en `REPORT.md`.
- **Costes y sensibilidades:** sobre las cuatro cuentas activas, bruto de precio −16,25 USD, comisiones −70,09, Funding −1,38 y neto agregado −87,71 (suma descriptiva, no una cartera). Apalancamiento efectivo máximo 4,56x: topes 5x/10x/20x/50x idénticos. Costes x2, N=2/4/5 y filtro de retroceso no rescatan el primario. En 56 corridas exploratorias de sesgo, solo 6 dieron PnL positivo y ninguna PF≥1,3 (máximo 1,110); las celdas positivas no son estables entre BTC/ETH o periodos. No se optimizó el primario ni se cambió tras ver resultados.
- **Artefactos:** `results/runs.csv` (308 corridas), `trades.csv`, `signal_diagnostics.csv`, `rejections.csv`, `risk_events.csv`, `README.md`, `SPEC.md`, `REPORT.md`. La conclusión es «no hay evidencia de rentabilidad»; no usar en real. Un rediseño de la definición de tendencia H4 sería una hipótesis nueva y requeriría validación independiente.

## 11. MVP implementado en `app/` (DesDiBot, paper local + Testnet, actualizado a v0.5.0)

### 11.1 Arranque y entrega

- Desde `app/`: `.\.venv\Scripts\python.exe -B run.py` o doble clic en `iniciar.bat`; abre `http://127.0.0.1:8765`. Primera vez: crear contraseña local (≥10 caracteres, letras+números). No hay contraseña por defecto.
- [`app/README.md`](app/README.md) es la guía operativa: comandos, arquitectura, campos, modelo paper, seguridad, pruebas y límites. [`app/docs/ACCESO_REMOTO.md`](app/docs/ACCESO_REMOTO.md) explica Tailscale paso a paso.
- Estado comprobado en Sesión 4: backend temporal con datos reales respondió y la PWA mostró precio BTCUSDT de futuros en vivo; 1 service worker registrado. Al inicio la base destinada al usuario estaba limpia; entre sesiones el usuario creó su acceso y activó el bot Demo (Sesión 5 encontró `users=1`, `bot_enabled=1`). Las pruebas automatizadas siempre usan bases temporales. Al finalizar la Sesión 5 queda relanzado el backend definitivo v0.2.0 en `http://127.0.0.1:8765`, preservando usuario/config/cuenta; si se detiene, relanzar `iniciar.bat` o `run.py`.

### 11.2 Archivos y responsabilidades

- `app/smcdesk/config.py`: 40 campos tipados en siete grupos, validación cruzada, defaults baseline, hash SHA-256 canónico y esquema para UI. `apal` ahora admite 1..50 como tope; baseline sigue 5. `capital` solo cambia al reiniciar cuenta.
- `app/smcdesk/strategy.py`: adaptación del replay SMC original (`SMC`, `estado_htf`, `scan_signals`). Señales solo sobre velas cerradas; motor recalculado con la configuración guardada. Se conserva el comportamiento de `reqSweep`/`reqFvg`/OB del Python original, incluidas sus rarezas semánticas de §6-A6.
- `app/smcdesk/service.py`: máquina de estados paper, apertura/gestión/cierre, equity/PnL, snapshot y logs, SSE, controles, sincronización REST. Snapshot de cada posición incluye config_json, versión/hash, riesgo, stops, comisión de entrada.
- `app/smcdesk/storage.py`: SQLite WAL con tablas `config_versions`, `paper_account`, `position`, `trades`, `logs`, `users`, `sessions` y `meta`.
- `app/smcdesk/market.py`: descarga pública del perpetuo (`fapi.binance.com/fapi/v1/klines`) y recientes. WebSocket se probó pero no entregó mensajes en esta red; feed efectivo REST cada 2 s.
- `app/smcdesk/api.py`, `auth.py`, `main.py`: FastAPI, auth scrypt, sesiones hash, CSRF, respuestas de error, cabeceras CSP, estáticos, SSE en `/api/stream`.
- `app/static/`: PWA HTML/CSS/JS vanilla, `chart.js`, `vendor/lightweight-charts.js`, manifest, service worker, iconos; `app/scripts/make_icons.py`, `tailscale_serve.ps1`; `app/run.py`, `iniciar.bat`, requirements y documentación. `app/package.json` + `frontend/chart-entry.mjs` reconstruyen el bundle local del gráfico con esbuild.
- `app/tests/`: suite pytest (config, paper, API, modos, gráfico). Evidencia visual actual en `app/docs/screenshots/09..16-desdibot-*.png`.

### 11.3 Semántica implementada y aproximaciones que no deben ocultarse

- Arrancar deja `bot.enabled=true`; solo la próxima vela cerrada puede originar señal. Detener cambia solo esa bandera: si hay posición, estado `stopped_in_position`, sigue vigilada por SL/TP/tiempo. Cerrar todo llena a mercado con deslizamiento adverso y **no** detiene por sí solo las entradas si el bot estaba activo. Reiniciar cuenta exige detenido y plano.
- El feed REST actualiza último precio; un cierre nuevo agrega vela al histórico y ejecuta replay. Al reiniciar/reconectar se sincroniza el histórico hasta la última vela cerrada y no se persiguen señales atrasadas. `last_processed_bar` en SQLite evita procesar dos veces una vela en la misma sesión.
- El paper abre inmediatamente al detectar la señal usando cierre de referencia ± ticks adversos. Es una aproximación al llenado en apertura siguiente del backtest, no idéntica. Monitorea SL/TP con el último precio de cada sondeo (~2 s); una mecha entre sondeos puede perderse. TP límite sin deslizamiento; SL/BE/tiempo/manual con deslizamiento adverso. No hay libro de órdenes.
- Break-even solo se evalúa al cierre de una vela con el snapshot de la posición. Un cambio de configuración durante una posición abierta no toca su snapshot; `config.pending_for_next_trade` y UI lo exponen. La siguiente apertura usa la última versión guardada.
- Tamaño: riesgo 1 % (2 USDT con capital 200), `qty=min(riesgo/stop, capital×apal/precio)`; `apal` es tope y filtro, no apalancamiento efectivo. Comisiones configuradas por lado y deslizamiento ticks. Resultado realizado es de trades cerrados; la comisión de entrada de una posición abierta figura en comisiones pagadas.
- **No hay:** funding, mark price, margen cruzado real, tiers de mantenimiento, liquidación real, spread/order book, API de órdenes, live, push, autostart de Windows ni recuperación de contraseña. El “modo live” no está implementado en ninguna ruta.
- El replay asume cuenta plana para marcar OB usados; una señal cruda ignorada por posición abierta o bot detenido no se recupera después. La paridad exacta con TradingView sigue sin validar.

### 11.4 Seguridad y acceso remoto

- Escucha solo en loopback; no CORS abierto, CSP de mismo origen, sin CDN/fuentes externas; servicio web cachea solo shell, jamás `/api/`.
- Contraseña ≥10 con letra+número, scrypt con sal aleatoria; sesión cookie HttpOnly SameSite=Strict Secure si HTTPS; token CSRF en mutaciones; 5 intentos fallidos/minuto por IP. El primer setup solo se acepta desde loopback/testclient. El frontend nunca recibe hash/contraseña.
- **Fuera de casa:** Tailscale en PC + móvil con la misma cuenta; mantener PC encendida/despierta; backend sigue en 127.0.0.1; ejecutar `scripts/tailscale_serve.ps1` o `tailscale serve --bg http://127.0.0.1:8765`; abrir HTTPS `*.ts.net`, instalar PWA. Retirar con `tailscale serve reset`. No usar Funnel ni router. Pendiente de credenciales humanas, no afirmar activado.
- Guía oficial consultada: https://tailscale.com/docs/features/tailscale-serve y https://tailscale.com/docs/reference/tailscale-cli/serve (validación documental; el comando no se probó localmente porque `tailscale` no está instalado).

### 11.5 Iteración DesDiBot 0.2.0: gráfico, ojo y modo

- **Identidad:** `APP_NAME=DesDiBot`, versión `0.2.0`; UI/manifest/título/mensajes/docs visibles. Paquete `smcdesk`, carpeta `app/`, nombre de base y claves internas se mantienen por compatibilidad. El service worker usa caché `desdibot-shell-v2` e incluye `chart.js` y bundle vendored. La app original de Pine no se renombró porque es el baseline histórico; el producto nuevo sí es DesDiBot.
- **Contraseña:** `.password-eye` en ambos campos; alterna tipo texto/contraseña y `aria-pressed`; no cambia hash ni sesión. Se probó con `OjoSeguro2026` solo en base temporal; nunca se guarda en frontend.
- **Gráfico:** `GET /api/chart/candles?symbol=BTCUSDT&interval=15m&limit=420` autenticado; `market.fetch_chart` consulta `/fapi/v1/klines` público de futuros y devuelve time segundos, OHLCV, closed. El frontend refresca ~3s y guarda preferencias/indicadores/dibujos en localStorage con claves `desdibot_chart_*`. El gráfico es análisis visual: sus indicadores no alimentan al bot y cambiar su símbolo/intervalo no altera la configuración de la estrategia. Lightweight Charts v5.4.0 se empaquetó localmente con esbuild; sin CDN. RSI/MACD se dibujan en paneles mini sincronizados al rango visible.
- **Dibujos:** se almacenan como lógicos/precio por símbolo+temporalidad, se redibujan al zoom/pan; herramientas de dos clics y horizontal de uno. «Limpiar» usa confirmación. Son herramientas de análisis, no órdenes.
- **Modo:** estado persistido en `meta.trading_mode` default demo. Cada snapshot incluye `app.account_mode`; `GET /api/mode` es la fuente de bloqueos y `POST /api/mode` exige CSRF. `real` → 409; `demo` no toca cuenta ni historial. No existe ruta de órdenes reales. Cualquier trabajo futuro live requiere resolver los cuatro bloqueos y autorización explícita; jamás depositar/retirar desde el bot.
- **Cuenta real y fondeo:** el bot solo podría solicitar órdenes de trading; depósitos/retiros son operaciones separadas en Binance con 2FA. No pedir ni almacenar seeds/2FA/API keys en esta fase. Documento operativo `app/docs/CUENTA_REAL_Y_FONDOS.md`.
- **Cobertura:** 23 passed. Navegador Edge sin errores: cambio de timeframe/símbolo, valores indicadores, persistencia tras recarga, 5 herramientas, undo/clear, modos, móvil 390px. Capturas finales 09–16; versiones anteriores retiradas. Build reproducible chart con `npm install && npm run build:chart` (requiere Node solo para desarrollarlo; ya hay bundle).

### 11.6 Conexión real solo lectura (v0.3.0)

- **Backend:** `smcdesk/real_account.py` (`BinanceReadOnlyClient`, `RealAccountService`, `ExchangeError`) + `smcdesk/vault.py` (DPAPI) + tabla SQLite `exchange_credentials`. `GET /api/real-account` devuelve estado saneado; `POST /connect` valida y cifra tras consulta exitosa; `POST /refresh` descifra en memoria y actualiza; `DELETE` borra. Rutas bajo auth y CSRF.
- **Solo lectura real:** el cliente usa `GET /fapi/v1/time` (sin firma), `GET /fapi/v2/account` y `GET /fapi/v1/openOrders` firmados HMAC-SHA256. No existe código para POST de órdenes. Un API key con permisos de trading podría técnicamente operar si se usara en otro sitio; DesDiBot no lo hace. Desactivar el permiso de retiros y usar mínimo privilegio. Binance puede exigir habilitar Futuros para consultar; explicarlo así al usuario.
- **Interfaz:** panel dentro de `#view-config` (Parámetros): guía abierta, formulario, estado, banner solo lectura, resumen 4 cifras, meta de API hint/verificación/última lectura/mantenimiento, posiciones/órdenes ajenas, acciones. El modal de modo sigue con Cuenta real bloqueada y su blocker de credenciales cambia a «Cuenta de solo lectura conectada… no autoriza órdenes» cuando corresponde. El bloqueo de ejecución permanece.
- **Pruebas y límite:** 26 tests; cliente real solo probado con key dummy rechazada -2014 y endpoint público de reloj. No hay validación con credenciales reales porque el usuario aún no las tiene. Capturas 17–19 son UI con cliente simulado, congeladas como evidencia; no confundir saldo de ejemplo con cuenta real. No hay aún adaptador testnet, órdenes reales, funding, margin/liquidation real.

### 11.7 Tema claro/oscuro e identidad de marca (v0.4.0)

- **Archivos núcleo:** `app/static/theme.css`, `theme-init.js`, cambios en `styles.css`, `app.js` (`activeTheme`, `applyTheme`, `toggleTheme`, `initTheme`), `chart.js` (`CHART_PALETTES`, `refreshTheme`), `index.html` (dos botones sol/luna y tres bloques de marca con imagen dual), `sw.js` caché `desdibot-shell-v4` con nuevos assets. `manifest.webmanifest` sirve iconos PWA propios bajo mismas rutas `/icons/icon-*.png`.
- **Logos:** originales intactos en `app/assets/brand/originals/`; derivados web en `app/static/brand/`; `desdibot-wordmark-dark.png` se muestra con `[data-theme=dark]`, `desdibot-wordmark-light.png` en claro. Mismo criterio para favicons. Los iconos de app usan monograma dark sobre tile opaco #0a1b17. Los originales están fuera de `static`, no se descargan al cliente.
- **Detalles de theming:** tema por defecto dark; el script temprano lee `localStorage.desdibot_theme`. `applyTheme()` actualiza `data-theme`, meta `theme-color` (#f2f8f5/#08110f), href de favicon, aria-label/title de ambos botones, y llama `DesDiChart.refreshTheme` si está inicializado. No hay llamada backend para el tema. Tema claro tiene variables propias y sobrescrituras para todas las vistas, sidebar/topbar, auth, hero/métricas, gráfico, real-panel, modales, toasts, diálogo confirm y tablas; dibujos usan paletas oscuras/claras.
- **Prueba visual:** las capturas20–27 son de base temporal con usuario de prueba; no son cuenta real. Pruebas automatizadas estáticas en `tests/test_theme_brand.py` (hashes originales, dimensiones PNG, contenido HTML/CSS, favicon/manifest, service worker). No usar capturas09–19 como estado actual de branding; conservadas como historial.
- **Límites:** preferencia por navegador/perfil, no por cuenta DesDiBot; no sincronización entre PC/móvil. El modo de color del sistema no sustituye el valor guardado; un contexto nuevo inicia dark. El favicon del navegador cambia por JS; algunos navegadores pueden cachearlo hasta recargar. No se añadió ninguna dependencia runtime nueva: Pillow solo se usó para generar artefactos.

### 11.8 Corrección de acceso v0.4.1

- **Causa raíz:** `refresh()` del gráfico seguía ejecutándose cada3s con la UI de acceso visible porque solo comprobaba el `hidden` de `#view-dashboard` (hijo) y no el de `#auth-screen`/contenedor. El401 resultante llamaba `showAuth()` que borraba `#auth-password` y `#auth-confirmation`; el usuario lo percibía como pérdida de lo escrito. No era un fallo del input, del cifrado ni del backend.
- **Archivos:** `static/app.js` (estado `authReady`, `api()` solo muestra login si `!state.authReady`, `showAuth()` preserva input si `alreadyAsking`, `enterApp()` reinicia authReady, llamadas pause), `static/chart.js` (`pause`, `resume`, guard en refresh, export), `static/sw.js` v5, versión0.4.1 en `__init__.py`, package/lock, HTML y tests. Regresión estática en `tests/test_theme_brand.py`.
- **Pruebas pedidas al futuro:** cualquier temporizador que consulte API debe detenerse/pausarse al cerrar sesión y no sobrescribir formularios activos. Si aparece otro «se borra el campo», probar logout y expiración real con escritura lenta; no pedir la contraseña al usuario ni registrarla.

### 11.9 Núcleo Testnet (fase en curso, sin versión pública nueva)

- **Módulo aislado:** `smcdesk/testnet.py`; pruebas `tests/test_testnet_execution.py`; guía `app/docs/TESTNET.md`. No se cambió `__version__` (sigue0.4.1) ni el proceso productivo; no hay migraciones nuevas ni nueva UI todavía.
- **`BinanceTestnetClient`:** constructor verifica host exactamente `testnet.binancefuture.com` HTTPS; `_time_offset` con `/fapi/v1/time`; `instrument_rules` usa `MARKET_LOT_SIZE`, `PRICE_FILTER`, `MIN_NOTIONAL`; solo métodos REST de consulta/órdenes Testnet. Errores mapeados; un 5xx en POST sin código se marca incierto. No usa dependencias externas nuevas (urllib/hmac/decimal).
- **`TestnetExecutionAdapter`:** `prepare_entry` devuelve `TestOrderPlan`; comprueba riesgo, dirección, tick, step, minQty/maxQty y mínimo notional. `execute_entry` valida modo unilateral/cuenta limpia, fija leverage+cross, ejecuta MARKET y protege con closePosition. Si fill real queda fuera de SL/TP o falla protección, `_flatten` cancela órdenes, consulta posición real y reduceOnly MARKET; confirma cero o lanza error incierto. `recover` no envía órdenes. `close_position` manual idempotente. No hay aún gestión de BE/tiempo máximo, comisiones, PnL ni persistencia; eso pertenece al siguiente hito de servicio.
- **Resultados:** 40 passed. Comprobaciones públicas reales sin autenticación; clave ficticia no se almacena. No se ha probado aún una orden con credenciales Testnet válidas porque todavía no existen en la app.
- **Siguiente sesión:** implementar storage DPAPI separado y servicio Testnet con ejecución de señales sobre datos Testnet; luego UI y guía para que el usuario obtenga credenciales del sitio oficial Testnet. Solo entonces una prueba manual controlada. Real-money sigue fuera de alcance.

### 11.10 Testnet integrado v0.5.0

- **Archivos:** `smcdesk/testnet_service.py`, métodos Testnet en `storage.py`, rutas/inyección en `api.py`, `market.py` con `base_url` opcional. Frontend `static/testnet.css`, vista en `index.html`, estado/render/acciones/polling en `app.js`; `sw.js` v6 con testnet.css. `docs/TESTNET.md` actualizado de diseño a operativo con limitaciones. No se añadieron dependencias.
- **API/estructura:** las credenciales Testnet viven en otra tabla y no se mezclan con real. `TestnetTradingService` usa `_lock` RLock; el loop automático en producción ejecuta `step_once` en thread separado. Start de Testnet llama stop del paper si estaba habilitado; start Demo se rechaza si Testnet armado/posición; posición Demo abierta bloquea armar Testnet. Historial local se limpia al desconectar junto con credenciales.
- **Limitaciones honestas:** no BE automático, no funding/comisiones exactas en PnL local, no SSE específico; Testnet real no probado aún. El adapter y servicio están diseñados fail-closed ante incertidumbre, pero la primera prueba con exchange real debe observarse.
- **Archivos temporales/pruebas:** nada de credenciales reales se utilizó en tests; base productiva solo se migrará tablas nuevas al reiniciar0.5.0. Capturas Testnet en `docs/screenshots` para evidencia de UI simulada.

## 12. Glosario operativo mínimo

- **BOS:** continuación de estructura por cierre más allá del último swing en el sentido de la tendencia. **CHoCH:** primera ruptura por cierre contra la tendencia previa; el evento que exige el baseline.
- **BSL/SSL:** pools de liquidez por encima de máximos / debajo de mínimos confirmados. **EQH/EQL:** máximos/mínimos casi iguales; aquí solo etiquetas visuales.
- **OB:** vela opuesta de origen del impulso, con rango completo; solo los OB HTF alimentan las señales. **FVG:** hueco entre velas consecutivas; **IFVG/BRK:** inversiones visuales de FVG/OB.
- **R:** PnL neto del trade / riesgo monetario planificado al abrir. **PF:** ganancias netas / pérdidas netas absolutas. **t:** media R / error estándar; aquí solo orientativo, no prueba de causalidad ni de rentabilidad futura.
- **IS / OOS:** en muestra / fuera de muestra. **DD:** caída desde el pico; en este proyecto el publicado es solo de trades cerrados. **BE:** break-even, stop movido a la entrada más colchón opcional.
- **USDT-M:** futuros de Binance denominados/margenados en USDT. **Perpetuo:** contrato sin vencimiento con funding periódico entre largos y cortos. **Cross:** margen compartido a nivel de cuenta; el riesgo de liquidación no se limita al margen de una posición. **Funding:** pago periódico según el precio del perpetuo frente al índice; no está en el backtest actual.

## 13. Ejecución real, interfaz multicuenta y Binance Real (21-dic-2026)

- **v0.10.0 · OKX Cuenta Real:** `smcdesk/okx_live_service.py` y `OkxLiveClient` real (sin cabecera simulada). Tablas `okx_live_*`, confirmación explícita, desarme al reiniciar, OCO y captura SVG propia. UI `OKX Real`; guía `app/docs/OKX_REAL.md`. No se han enviado órdenes reales.
- **v0.11.x · interfaz consolidada:** 6 pestañas (Resumen, Parámetros, Actividad, Backtest, OKX, Binance). OKX incluye Demo/Real; Binance BT testnet y Cuenta Real. Resumen multicuenta animado, logos SVG locales en `app/static/brand/exchanges`, acceso rápido a Parámetros. Hero ilustrativo con velas SVG dentro de `viewBox`, etiquetado «ILUSTRATIVO · NO ES COTIZACIÓN». Cache-busting con query `?v=` en CSS/JS y SW v28 al escribir esta entrada.
- **v0.12.0 · operación abierta en gráfico:** `static/chart.js` superpone entrada, SL, TP, zonas de riesgo/beneficio y banner con exchange. Al detectar posición nueva hace zoom una vez; `fetch_chart(..., provider=okx|binance)` alinea velas con la cuenta. Solo dibuja posiciones abiertas, no historial. Probado con estado simulado en Playwright.
- **v0.12.1–0.12.2:** botón PANEL abre menú a Resumen y cuatro cuentas; lateral de mercado público neutral («Mercado público activo · Solo precios · no opera»), sin sugerir cuenta Binance.
- **v0.13.0 · Binance USDⓈ-M Cuenta Real:** `smcdesk/binance_live_service.py` con `BinanceLiveClient` (host `fapi.binance.com`), `BinanceLiveStoreView` (tablas `binance_live_credentials/position/trades`), `BinanceLiveTradingService`; rutas `/api/binance-live/*` y UI dentro de Binance → Cuenta Real. Valida permisos SAPI (`enableFutures`, rechaza `enableWithdrawals`) y `canTrade`; exige modo unilateral, margen cruzado, cuenta limpia y confirmación `confirm_real`. Reutiliza `TestnetExecutionAdapter` generalizado con `venue_label="Binance real"` y `self._error`. Límites 5 USDT/3 ops por defecto; desarme al reiniciar; read-only anterior queda como desplegable opcional. Guía `app/docs/BINANCE_REAL.md`. **No probado con una orden real; solo exchange simulado.**
- **Pruebas:** 74 passed al publicar 0.13.0 (incluye `tests/test_binance_live.py`). Commit `ca91037`, Railway y backend local 0.13.0. Las credenciales reales de OKX/Binance no se usaron ni se guardaron en pruebas. No hay ejecución real automática sin que el usuario conecte API y pulse armar/confirme.
- **v0.13.1 · pestañas reales:** OKX Real y Binance Real usan nombre corto y cápsula DINERO REAL separada; la clase enue-real también se aplicó a la pestaña Binance Real. Probado sin solapamientos en 390px.

- **v0.13.2 · nomenclatura:** etiquetas visibles unificadas como OKX - Demo, OKX - Cuenta Real, Binance - Testnet y Binance - Cuenta Real en pestañas, tarjetas, menú, encabezados, avisos y estados backend. Mantener insignias DINERO REAL separadas. En móvil las pestañas usan ancho intrínseco (no 50/50) y caben ambas; 74 passed.

- **v0.13.3 · visual animado:** 38 velas y 38 volúmenes SVG con animaciones desfasadas, línea de último precio en movimiento, doble anillo de pulso en último precio y scanline restaurado. Todo confinado al viewBox; prefers-reduced-motion deja 0 animaciones. Verificado en Playwright que los transforms cambian entre instantes. 74 passed.

- **v0.13.4 · móvil iOS y feed:** barra inferior con height:auto; min-height:65px y padding calc(7px + env(safe-area-inset-bottom)) evita recorte con home indicator; contenido y toasts suman safe-area. Feed paper ahora usa fetch_paper_klines/recent: proveedor configurado (SMC_CHART_PROVIDER=okx en Railway) directo o fallback automático Binance→OKX con enfriamiento de 300s. market.error se registra una vez por incidente y no cada 60s; market.connected indica la fuente real. Probado fallback y simulación safe-area34px; 78 passed.

- **v0.13.5 · chip superior contextual:** el botón desplegable de arriba mostraba «PANEL» al entrar a Binance u otras pestañas porque el mismo rótulo se reutilizaba para estado del bot y los refrescos lo pisaban. Ahora `syncTopMenuLabel()` lo actualiza solo desde `setView()` y muestra la sección actual: RESUMEN, PARÁMETROS, ACTIVIDAD, BACKTEST, OKX o BINANCE; title/aria-label indican «Estás en <sección>. Abrir menú de panel y cuentas». El estado del bot sigue en los indicadores propios y el menú conserva sus cuatro accesos. Verificado con Playwright sobre backend temporal: inicio, las cuatro cuentas desde el menú, las seis pestañas, SSE/sondeo sin sobrescritura, recarga en #testnet, móvil390 sin overflow ni errores JS. `node --check` y suite **78 passed**. Versión0.13.5, SW v34, assets `?v=0.13.5`.

### 2026-12-21 — Sesión 14, DesDiBot 0.14.0: acceso multiusuario con usuario + contraseña y espacios aislados

- **Pedido:** «arreglar este login» y poder crear varios usuarios pensando en comercializar el proyecto; actualmente solo pedía contraseña. Se interpretó como acceso con usuario + contraseña y cuentas reales separadas, no solo varios nombres compartiendo datos.
- **Decisión de diseño:** el administrador crea y gestiona cuentas; el primer acceso de un usuario nuevo exige cambiar la contraseña temporal; cada usuario tiene su propio espacio aislado de DesDiBot. El `admin` migrado conserva la base principal, contraseña, configuración, credenciales e historial. No se añadió auto-registro público, recuperación por email ni facturación: es base multiusuario single-instance, no SaaS terminado.
- **Backend:** `auth.py` normaliza/valida usuario y contraseña, conserva scrypt y añade hash dummy para no revelar existencia; `storage.py` migra aditivamente `users` con `role`, `is_active`, `must_change_password`, `last_login_at`; promueve al usuario existente a `admin`; añade listado sin hashes, revocación por usuario, cambio de clave, roles y sesiones con rol fresco. `api.py` añade login con usuario, `/api/auth/change-password`, `/api/users` (GET/POST/PATCH), `/api/users/{id}/reset-password`; `require_user` bloquea todo con `403 password_change_required` mientras la clave sea temporal; CSRF y rol admin en cada mutación. Límites: 5 fallos/usuario y 20/IP por minuto; errores genéricos. El bootstrap de Railway sigue siendo autoritativo para `admin`.
- **Workspaces:** nuevo `smcdesk/workspaces.py` (`Workspace`, `WorkspaceManager`). Cada usuario adicional tiene `app/var/workspaces/u-XXXXXXXX.sqlite3` y su propio conjunto completo de servicios (paper, OKX Demo/Real, Binance Testnet/Real, solo lectura, snapshots, logs, credenciales cifradas). Las rutas autenticadas usan `require_workspace` y el espacio se resuelve por la sesión, nunca por un id del cliente. Al arrancar se inician todos los espacios existentes aunque el dueño no tenga sesión. Desactivar revoca sesiones pero no detiene bots ni cierra posiciones para no abandonar protecciones. El id 1 es la base principal; los nuevos reciben id≥2.
- **Frontend:** login con campo Usuario, recuerda solo el último nombre en `localStorage`, normaliza a minúsculas, conserva el ojo. Nuevo `account.css` y diálogo `#access-dialog`: portada **Mi cuenta** para todos y sección **Usuarios** solo para admin; crear usuario/rol con clave temporal, restablecer clave, desactivar/reactivar con confirmación, cambiar rol con confirmación al quitar admin. Enlace en lateral y en menú superior; en móvil admin la vista se lleva a la sección de usuarios. Tras login/logout se recarga para limpiar DOM/memoria; expiración sigue usando `showAuth` sin borrar lo escrito. Gráfico: `chart.js::setUser` separa indicadores/preferencias/dibujos por usuario en localStorage y migra las claves antiguas al `admin`. SW v35 incluye `account.css`; assets con `?v=0.14.0`; chip/versión al día.
- **Pruebas:** suite completa **86 passed** (8 nuevas en `tests/test_multiuser.py`: login usuario, migración de esquema antiguo, clave temporal obligatoria, aislamiento y logs, restablecimiento/revocación, cambio de clave propia, roles, desactivación, rate limit y persistencia/reinicio de workspace secundario). `node --check` OK. Navegador Edge headless con backend temporal: admin creado, `ana.trader` creada desde UI, restablecer clave, desactivar/reactivar, promover/quitar admin, logout y login con usuario recordado, cambio obligatorio con rechazo de clave actual incorrecta, `/api/state` 403 antes de cambiarla, cuenta normal sin acceso admin, 1440 px y 390 px en oscuro/claro sin overflow horizontal ni errores JS; las únicas consolas de error son los HTTP 400/403 provocados deliberadamente. Las esperas Playwright usan `bypass_csp` solo en la prueba, no en la app. Capturas 40–47.
- **Producción local:** se respaldó la base viva en `app/var/backups/pre-v0.14.0-20261221-115320.sqlite3` (sqlite backup API, integrity ok, 1 usuario) y se probó primero la migración sobre una copia: 1 usuario, 7 versiones de config, 191 logs, 1 credencial de cada tabla existente, mismo hash de contraseña; solo se añadieron las 4 columnas a `users`. Luego se reinició el backend local en `http://127.0.0.1:8765` con 0.14.0; `/api/health` y `/api/auth/status` correctos (`setup_required=false`), DB `integrity ok`, usuario `admin` ahora `role=admin`, config/credenciales conservadas. No se conoce ni se tocó la contraseña del usuario.
- **Railway:** commit `6ae1924` enviado a `origin/main`; el despliegue automático `30c15307-3aed-4c2f-8d2e-3350e2e5c355` del servicio `desdibot` terminó **SUCCESS**. `/api/health` público responde versión **0.14.0**, `vault=fernet_env`, `persistent_volume=true`, `cloud_ready=true`; `/api/auth/status` da `setup_required=false` (admin conservado) y el HTML/JS servidos incluyen usuario + contraseña, `account.css`, `renderUsers`, sin errores de página al cargar en Edge. El volume persistente conserva la base principal migrada y `/data/workspaces/` se usa al crear cuentas. `DESDIBOT_ADMIN_PASSWORD` sigue sincronizando la clave de `admin` en cada arranque; para cambio permanente en nube debe cambiarse la variable.
- **Límites y siguiente paso:** la operación local/cloud es single replica. Cada workspace activo consume su feed y servicios; no hay cuotas, facturación, auto-registro, recuperación email ni aislamiento de procesos. Si se comercializa, siguiente línea: alta pública controlada, verificación/recuperación de cuenta, planes/límites y orquestación multi-instancia. No se enviaron órdenes reales; los ejecutores reales existentes siguen exigiendo confirmación explícita.

### 2026-12-21 — Sesión 15, DesDiBot 0.14.1: logos que recargan y tarjeta de cuenta profesional

- **Pedido:** al pulsar el logo de DesDiBot debe actualizarse la página, también en móvil; y el texto del lateral «admin · Usuarios y mi cuenta» se veía raro, había que darle un aspecto más profesional.
- **Logos:** los tres logotipos del shell (acceso `.auth-story`, lateral `.sidebar` y cabecera móvil `.mobile-brand`) pasaron de `div` a `<a class="… brand-reload" href="/" data-reload-app aria-label="Recargar la página de DesDiBot" title="Recargar página">`. `bindEvents()` captura el clic, hace `preventDefault()` y `window.location.reload()`, conservando URL actual, hash y vista; `href="/"` queda como fallback sin JS. Estilos en `account.css`: sin subrayado, cursor, hover en subtítulo, foco visible. Funciona también con teclado (enlace real).
- **Tarjeta de cuenta:** el botón del lateral dejó de ser una línea `admin · Usuarios y mi cuenta`; ahora es una tarjeta con avatar de inicial (`#sidebar-avatar`), nombre (`#sidebar-username`), subtítulo (`#btn-account-label`) y chevron SVG. Admin muestra `Administración de usuarios`; usuario normal `Mi cuenta`. `title` y `aria-label` dinámicos describen la acción; `aria-haspopup="dialog"` y `aria-controls="access-dialog"`. El menú superior/móvil usa `ADMINISTRACIÓN · Administración de usuarios` para admin y `MI CUENTA · Seguridad de mi cuenta` para usuario. El texto de portada del diálogo se actualizó a «Protege tu acceso y administra las cuentas con permiso en este DesDiBot.» / «Protege tu acceso y actualiza tu contraseña.». Sin cambios en la lógica de auth, roles o workspaces.
- **Versión/caché:** 0.14.1 en `__init__.py`, package/lock, HTML y `#sidebar-version`; SW `desdibot-shell-v36`; CSS/JS con `?v=0.14.1` para invalidar la PWA. `account.css` es el único CSS adicional tocado; `app.js`, `index.html`, `sw.js` y tests actualizados. Se actualizaron README, guía de usuarios, Railway y AGENTS. Capturas nuevas: 48 (tarjeta lateral oscuro), 49 (claro) y 50 (menú móvil).
- **Pruebas:** `node --check` app/chart/sw OK; suite backend completa **86 passed**; nuevos asserts estáticos en `test_theme_brand.py` para los 3 `data-reload-app`, la tarjeta y la ausencia del texto antiguo. Edge headless con base temporal: el logo del acceso recarga (marcador JS desaparece), el del lateral de escritorio recarga desde `#config` y vuelve a Parámetros con el hash intacto, el logo móvil a 390 px hace lo mismo, la tarjeta muestra avatar/admin/Administración de usuarios, el diálogo abre con el texto nuevo, el menú móvil muestra Administración de usuarios; 1366×768 con sidebar `scrollHeight=768=clientHeight` (sin desbordar), sin overflow horizontal a 390 px y sin errores de página/consola. No se enviaron órdenes ni se tocaron credenciales.
- **Local y Railway:** backend local reiniciado (nuevo proceso escuchando 127.0.0.1:8765) y verificado en `/api/health` con 0.14.1, HTML con 3 logos recargables y tarjeta nueva; DB y `admin` intactos. Commit `5110619` enviado a `main`; despliegue automático `34a9bf08-3678-4876-ac1b-e91c06982d4d` del servicio `desdibot` **SUCCESS**. `/api/health` público: 0.14.1, `cloud_ready=true`, `setup_required=false`; HTML/JS servidos con `app.js?v=0.14.1`, 3 logos, tarjeta nueva y sin texto antiguo. Edge sobre el login público: el logo del acceso recarga y la pantalla se asienta en «Hola de nuevo» con campo Usuario, sin errores de página.
- **Archivos afectados:** `app/static/index.html`, `app/static/app.js`, `app/static/account.css`, `app/static/sw.js`, versión/package/tests, README/guías, AGENTS y este diario; capturas 48–50. Próximo paso: esperar instrucciones del usuario; no quedó deuda técnica nueva conocida de esta entrega.

### 2026-12-21 — Sesión 16, DesDiBot 0.14.2: login móvil con marca DesDiBot, gráfico animado y ambos temas

- **Pedido:** el login móvil no mostraba nada de DesDiBot, era muy distinto al de PC y se veía demasiado simple; había que añadirle identidad y vida.
- **Causa:** la regla móvil de `styles.css` (`@media max-width:900px`) ocultaba por completo `.auth-story`; en el teléfono solo quedaba la tarjeta, centrada y sin logotipo.
- **Solución móvil (≤900 px, en `account.css`):** el `.auth-story` reaparece compacto con el wordmark DesDiBot (el logo sigue siendo enlace recargable), subtítulo, lema «Decisiones claras. Riesgo primero.», línea/kicker y se ocultan las features largas y el disclaimer. Se añadió `.auth-motion` solo móvil: SVG decorativo con área degradada, línea base + segmento luminoso viajando (`stroke-dashoffset`), barras de volumen con oleada de opacidad, punto final con doble pulso y leyenda `Multicuenta` / `Paper · Demo · Testnet · Real`. La pantalla usa rejilla técnica sutil con máscara, halos que derivan lentamente, entrada escalonada de historia/tarjeta, borde superior luminoso y un brillo diagonal que recorre el botón. El pill «Acceso multiusuario» se oculta en móvil para compactar; la marca ya está en la cabecera. `auth-motion` está oculto en escritorio: ese login quedó intacto (captura 1440×950 idéntica en hash a la de v0.14.1 y H1 de 70 px).
- **Tema y accesibilidad:** colores con variables (`--mint`, texto, líneas) y overrides claros para rejilla, línea, degradado y foco; contraste revisado en capturas oscuro/claro. `prefers-reduced-motion: reduce` desactiva TODAS las animaciones `auth*`, deja la línea sólida (`stroke-dasharray:none`) y elimina el brillo del botón; el gráfico y la marca siguen visibles. `aria-hidden="true"` en todo el adorno; el SVG no interfiere con el formulario.
- **Ajuste de encaje:** en 390×844 el login diario entra completo (botón hasta y=744, card bottom 821, documento 845 px) y no hay overflow horizontal (390). El primer acceso con confirmación es más alto (~985) y requiere un pequeño scroll vertical, como es normal por el campo adicional. En 360×780 no hay overflow horizontal y se mantiene la cabecera.
- **Versión/caché:** 0.14.2 en `__init__.py`, package/lock, HTML y `#sidebar-version`; SW `desdibot-shell-v37`; CSS/JS `?v=0.14.2`. Sin cambios backend/auth más allá del número de versión. README, guía de usuarios y AGENTS actualizados. Capturas nuevas: 51 (login móvil oscuro), 52 (login móvil claro), 53 (primer acceso móvil).
- **Pruebas:** `node --check` OK; suite backend **86 passed**; asserts estáticos nuevos en `test_theme_brand.py` sobre `auth-motion`, gradiente, keyframes, reduced-motion y CSS móvil. E2E Edge real móvil (390×844, DSF2, touch, `bypass_csp` solo para evaluar esperas): 22 animaciones activas al entrar, nombres `authGlowDriftA/B`, `authStoryIn`, `authCardIn`, `authBarPulse`, `authAreaBreath`, `authLineFlow`, `authRingPulse`, `authDotPulse`, `authLivePulse`, `authButtonSheen`; `strokeDashoffset` de la línea y opacidad de barras cambian entre dos muestras; wordmark cargado; logo del login y logo móvil de la app siguen recargando (hash `#config` conservado); tema claro/oscuro; `reduced-motion` deja 0 animaciones `auth*`; 360×780 y escritorio 1440×950 regresivos; sin errores de página ni consola.
- **Local y Railway:** backend local reiniciado con 0.14.2 (listener 21220; `setup_required=false`, `admin` y datos intactos), HTML con `auth-motion`/`authSparkFill`, SW v37. Commit `3807b13` enviado a main; deploy `4f048aa0-39ee-4985-96a6-4036e6f6d094` **SUCCESS**; `/api/health` público 0.14.2, `cloud_ready=true`, `setup_required=false`; HTML/CSS públicos con marca, animaciones y reduced-motion. Edge móvil contra Railway: marca visible, `auth-motion` visible, 22 animaciones corriendo, `scrollWidth=390`, sin errores de página.
- **Próximo paso:** esperar nuevas instrucciones. Deuda conocida de esta entrega: ninguna funcional; el primer acceso móvil puede requerir scroll vertical por los tres campos. No se enviaron órdenes reales.

### 2026-12-21 — Sesión 17, DesDiBot 0.14.3: etiquetas de cuenta con su color de entorno y pill DEMO

- **Pedido:** llevar el color de cada cuenta también a la etiqueta/nombre en el menú **Panel y cuentas** (el usuario dio como ejemplo Binance - Cuenta Real en rojo); además cambiar la pill «FICTICIO» por **DEMO** porque la palabra sonaba rara.
- **Diagnóstico:** el menú ya usaba pills con color por entorno (`pm-demo` cian, `pm-real` rosa, `pm-bt` oro), pero los nombres `strong` y kickers `small` seguían en blanco/gris; la pill de OKX Demo decía FICTICIO. Solo esa pill usaba la palabra en mayúsculas; las explicaciones de «dinero ficticio» en avisos y consentimientos se conservaron por claridad de riesgo.
- **Implementación:** en `app/static/index.html` la pill `pm-demo` ahora dice `DEMO`. En `app/static/testnet.css` cada `.pm-item[data-venue]` define `--acc`: OKX Demo `#7ee6ff` (cian), OKX Real y Binance Real `#ff9bab` (rosa-rojo), Binance Testnet `#f4d078` (oro). En tema claro se usan tintas más oscuras legibles: `#076f8f`, `#b02f48`, `#765507`, `#b02f48`. El `strong`, el kicker (mezcla con `--faint`), la pill (texto con `--acc` y fondo/borde con `color-mix`) y el hover de fila/flecha/borde del icono usan el acento del entorno. No cambió la lógica de navegación, cuentas ni backend.
- **Versión/caché:** 0.14.3 en `__init__.py`, package/lock, HTML y `#sidebar-version`; SW `desdibot-shell-v38`; assets `?v=0.14.3`. README, AGENTS y diary actualizados; capturas nuevas 54 (menú oscuro, con hover sobre Binance Real), 55 (menú claro), 56 (menú completo móvil 390 px).
- **Pruebas:** `node --check` OK; suite backend **86 passed**; asserts nuevos en `test_theme_brand.py` para pill DEMO, ausencia de FICTICIO en la pill y tokens CSS oscuros/claros. E2E Edge sobre backend temporal 0.14.3: escritorio 1440×950 oscuro/claro y móvil 390×844; las 4 filas muestran `strong` y pill con el mismo RGB esperado, kickers teñidos, hover de Binance Real en rojo, etiquetas/pills sin recorte, menú móvil dentro del viewport y `scrollWidth=390`; sin errores de página ni consola. Contraste WCAG de etiqueta sobre fondo de panel: oscuro 12,66 (Demo), 9,10 (Real), 12,22 (Testnet); claro 5,71 / 6,28 / 6,83, todos ≥ 4,5.
- **Local y Railway:** backend local reiniciado en 0.14.3 (listener 25168; `setup_required=false`, datos intactos), HTML sirve pill DEMO sin FICTICIO, CSS con acentos y SW v38. Commit `d12287e` a main; deploy `d41b43f7-1145-4f8c-be75-67b797843ba7` **SUCCESS**; `/api/health` público 0.14.3, `cloud_ready=true`, `setup_required=false`; HTML/CSS públicos con pill DEMO y acentos. No se tocaron credenciales ni se enviaron órdenes.
- **Próximo paso:** esperar instrucciones. Sin deuda técnica nueva; el alcance de color se limitó al menú de cuentas (no se cambió la paleta general de tarjetas, pestañas ni badges de estado).

### 2026-12-21 — Sesión 18: recuperación del acceso del administrador

- **Pedido:** el usuario olvidó la contraseña de `admin`. La base solo guarda hash scrypt, no la clave en claro; no se puede “leer” la contraseña anterior.
- **Hallazgo:** Railway conserva `DESDIBOT_ADMIN_PASSWORD` como variable del servicio y el login cloud con `admin` se verificó correctamente vía `/api/auth/login` + `/api/auth/status` (rol admin). Esa misma clave no coincidía con el hash local.
- **Acción local:** se respaldó la base con sqlite backup API (`app/var/backups/pre-password-reset-*.sqlite3`, integrity ok) y se restableció el hash local de `admin` a la misma clave verificada de Railway mediante `Storage.set_user_password`; se registró `auth.password_reset_support` en logs. Se confirmó login local correcto por HTTP y se cerraron las sesiones de prueba creadas para la verificación. La clave no se escribe en este diario ni en el repositorio.
- **Recomendación al usuario:** funciona `admin` en local y Railway. Conviene cambiar la clave provisional; en Railway el cambio permanente debe hacerse actualizando `DESDIBOT_ADMIN_PASSWORD` (la variable es autoritativa al reiniciar), en local desde la cuenta. No se tocaron datos, configuraciones ni credenciales de exchanges.

### 2026-12-21 — Sesión 19, DesDiBot 0.14.4: auditoría integral, correcciones SSE/foco/menú

- **Pedido:** revisar todo el proyecto, optimizar solo mejoras comprobables, verificar que las animaciones/detalles funcionen y no inventar funciones. Se releyó el diario completo y se auditó código, CSS/JS, HTML, principales rutas de auth/storage/workspaces, tests y navegador real con bases temporales aisladas (puerto 8792); no se tocó la base viva durante las pruebas.
- **Hallazgo 1 (error real):** `renderChrome()` usaba un mapa `titles` con solo dashboard/config/activity; en Backtest/OKX/Binance cada evento SSE lanzaba `TypeError` en consola, cortaba `applyState` tras el estado y dejaba sin refrescar overview/posición del gráfico. Se unificó `VIEW_TITLES` (seis vistas) como fuente única usada por `setView()` y `renderChrome()`. Verificado con 2,9 s de espera SSE por vista: consola vacía y títulos correctos.
- **Hallazgo 2 (interacción):** `renderOverview()` reemplazaba `ov-accounts.innerHTML` en cada SSE (~2 s), recreando las cuatro tarjetas y perdiendo foco/hover. Ahora se recrean solo si cambia la firma estructural y el texto se actualiza en sus nodos. Medido: 0 mutaciones hijas en 5,5 s, foco y marcador JS conservados en la tarjeta Demo (antes foco pasaba a BODY).
- **Optimización 3:** tras la consolidación v0.11, `applyState` seguía recalculando los ~59 nodos del hero/métricas/dashboard-grid paper ocultos en cada SSE. Se dejó de invocar `renderDashboard()` desde `applyState` (las acciones heredadas mantienen su render propio); mutaciones del DOM oculto bajaron de 245 a 5 en 5,5 s. El precio superior y el gráfico visible siguen actualizándose.
- **Hallazgo 4 (responsive):** **Panel y cuentas** se salía por el borde izquierdo a 360 px (left -13/-22) y por abajo en móvil horizontal 844×390 (bottom 523>390). Se corrigió CSS/JS: a ≤700 px el menú es fixed con margen 12 px, top calculado bajo el botón y altura limitada con scroll interno; regla `max-height:600px` para cualquier pantalla baja. Verificado en 360×780 (38..348), 390×844, 414×896, 700×900 y 844×390 (top59 bottom353, clientH292 con scrollHeight463, última fila accesible). Sin overflow horizontal.
- **Auditoría adicional:** 86 pruebas backend verdes; `node --check` OK; 32 keyframes CSS definidos y todos usados; 601 IDs HTML sin duplicados; sin botones/campos visibles sin etiqueta accesible en las seis vistas; 1440/1024/768/390/360 sin overflow horizontal; `prefers-reduced-motion` deja 0 animaciones en las seis vistas; el Resumen conserva 38 volúmenes, 38 velas, barrido, pulso, línea y escaneo en marcha. Semilla temporal: crear `auditor.usuario` desde la UI, primer acceso con cambio obligatorio, diálogo de usuario normal sin sección administración y sin errores. No se hallaron más fallos que ameritaran cambios de producto.
- **Documentación:** README presentaba artefactos literales de escape (`` `n`n `` y `\n\n`) y afirmaba que los controles paper clásicos, el selector de modo y la conexión de solo lectura seguían visibles; la UI consolidada v0.11 oculta esos bloques (CSS `display:none`) y la PWA actual opera desde OKX Demo/Real y Binance Testnet/Real. Se corrigió la redacción para describir la realidad sin borrar las rutas backend heredadas ni reintroducir el dashboard antiguo. Queda como decisión de producto si se recupera o retira definitivamente ese panel clásico.
- **Versión/entrega:** 0.14.4 en `__init__.py`, package/lock, HTML, sidebar y tests; SW `desdibot-shell-v39`; assets `?v=0.14.4`. Capturas nuevas 57 (menú a 360 px) y 58 (móvil horizontal con scroll interno). README/AGENTS/diario actualizados.
- **Local y Railway:** commit `ed2c68e` enviado a main; deploy `f95c01c3-696a-4af3-878c-ab858f17a2d4` **SUCCESS**; `/api/health` público 0.14.4, `cloud_ready=true`, `setup_required=false`, HTML/JS/CSS/SW verificados. Backend local reiniciado en 0.14.4 (listener 15676, datos/hashes conservados; login comprobado). Smoke local en Edge: seis vistas, consola sin errores. No se enviaron órdenes ni se modificaron credenciales de exchange.

### 2026-12-21 — Sesión 20, DesDiBot 0.14.5: retiro del paper clásico de la interfaz

- **Decisión del usuario:** ante la pregunta de producto de la Sesión 19, respondió «retíralos como ya no se necesitan no son necesarios». Se interpretó como retirar de la interfaz los controles/panel del paper clásico, no borrar el motor ni el historial del backend.
- **Estado previo comprobado:** antes de editar, tanto local como Railway reportaron `bot_enabled=false`, `stopped_flat`, sin posición paper ni trades recientes. No había operación que cerrar. No se borraron tablas, trades, logs, configuraciones ni credenciales.
- **HTML retirado:** hero-card y metrics-grid paper, los tres dashboard-grid (mercado paper, posición paper, última señal, historial, actividad reciente), tarjeta `CUENTA PAPER`/`Reiniciar cuenta paper` en Parámetros, campos de capital del modal, diálogo #mode-dialog, `aria-haspopup` obsoleto del indicador lateral. Los textos de portada y la leyenda móvil ya no anuncian «Paper» como opción; el Resumen queda con `ov-hero`, cuentas, ADN, gráfico y radar. `Actividad` permanece como archivo de solo lectura (`Historial paper (archivo)`) y eventos del sistema.
- **JS retirado:** `renderDashboard`, `renderSparkline`, `recentTradeRow`, `toggleBot`, `closeAll`, `resetAccount`, `showModePanel`, `openModeDialog`, `loadActivitySoon`, `state.controlBusy`, listeners de los botones/diálogo retirados y referencias a `market-feed-chip`/`market-feed-label`/`market-tf`. `askConfirm`/`settleConfirm` quedaron simplificados para las confirmaciones actuales; `renderLogs` y el resto de ejecutores se conservan. `chart.js` dejó de leer el antiguo nodo `market-tf`; mantiene su temporalidad por preferencia (15m por defecto).
- **Backend conservado:** `smcdesk/service.py`, `/api/control/*`, tablas paper y pruebas del motor siguen disponibles por compatibilidad; no se tocaron rutas reales ni demo de OKX/Binance. Documentación actualizada para distinguir interfaz retirada, API heredada y archivo de Actividad.
- **Pruebas:** `node --check` OK para app/chart/sw; suite **86 passed**; 524 IDs HTML sin duplicados; ninguna referencia `$()` a IDs eliminados (solo `params-empty-search`, creado dinámicamente); asertos nuevos en `test_theme_brand.py` verifican la ausencia de nodos, funciones y listeners retirados. E2E Edge con backend temporal 0.14.5: seis vistas sin errores de página/HTTP, 0 nodos antiguos en DOM, sin `Iniciar bot`/`Cerrar todo`/`Reiniciar cuenta paper`/`CUENTA PAPER`, confirmación devuelve `{confirmed:true}`, 92 animaciones vivas del Resumen intactas, móvil 360 sin overflow. Smoke posterior sobre local real: consola limpia en las seis vistas.
- **Versión/entrega:** 0.14.5 en `__init__.py`, package/lock, HTML/sidebar/tests; SW `desdibot-shell-v40`; assets `?v=0.14.5`. Commit `0058a31` a main; deploy `b141cef9-afdf-40b0-abd6-11e8f5aaa761` **SUCCESS**; `/api/health` público 0.14.5, `cloud_ready=true`, `setup_required=false`, HTML/JS/SW verificados sin controles antiguos. Backend local reiniciado en 0.14.5 (listener 6200), datos/hashes conservados. No se enviaron órdenes reales.

### 2026-12-21 — Sesión 21, DesDiBot 0.14.6: logos de la app vuelven al inicio

- **Aclaración del usuario:** no quería simplemente que el logo refrescara la vista actual; al pulsarlo en móvil o PC debe volver al inicio (Resumen).
- **Implementación:** los dos logos de la app (lateral de escritorio y cabecera móvil) ahora son `data-home-link`, `href="/#dashboard"`, con etiqueta «Volver al inicio de DesDiBot». Al pulsarlos: `event.preventDefault()`, cierra el menú de panel si está abierto, `setView('dashboard')` (actualiza hash a `#dashboard`, vista Resumen y scroll arriba) y `pollState()` para refrescar el estado. No recargan la página ni pierden la sesión. El logo grande de la pantalla de acceso conserva `data-reload-auth` y recarga el login. Clase CSS `.brand-reload` renombrada a `.brand-link`.
- **Pruebas:** `node --check` OK; suite **86 passed**; asserts actualizados en `test_theme_brand.py` (dos home-link, un reload-auth, sin restos `brand-reload`/`data-reload-app`). E2E Edge con backend temporal 0.14.6: desde `#config` (escritorio 1440×950) el logo lateral deja `#dashboard`, `Resumen` visible, scrollY=0, marcador JS intacto y una petición `/api/state`; en móvil 390×844 desde `#testnet` con scrollY=1051 hace lo mismo y conserva marcador; el logo del acceso sí recarga (marcador eliminado). Sin errores de página/HTTP.
- **Versión/entrega:** 0.14.6 en `__init__.py`, package/lock, HTML/sidebar/tests; SW `desdibot-shell-v41`; assets `?v=0.14.6`. README, guía de usuarios y AGENTS actualizados. Commit `43bcdfd` a main; deploy `5fa08a88-9baa-4fa8-be7d-13f71e08c1e6` **SUCCESS**; `/api/health` público 0.14.6, `cloud_ready=true`, `setup_required=false`, HTML/JS/SW verificados. Backend local reiniciado en 0.14.6 (listener 3416), datos/hashes conservados. No se enviaron órdenes reales.

### 2026-12-21 — Sesión 22, DesDiBot 0.14.7: arranque sin destello del login e iconos de navegación

- **Reportes del usuario:** al abrir/cerrar la PWA en móvil se veía la página de login 1–2 s antes de entrar a la sesión; además los iconos inferiores no correspondían a su sección (Binance con matraz, OKX con un plus).
- **Causa del destello:** `#auth-screen` era visible por defecto en el HTML y quedaba pintada mientras `app.js` esperaba `/api/auth/status`; en móvil/cloud la espera es perceptible. La sesión era válida y luego `enterApp()` ocultaba el login.
- **Solución:** se añadió `#boot-screen` con wordmark DesDiBot, barra de progreso y texto «Comprobando sesión…». `#auth-screen` arranca con `hidden`; `init()` oculta el boot en `finally` tras resolver la sesión y llamar a `showAuth`/`enterApp`. Si hay sesión entra al panel sin mostrar login; si no hay, aparece login; si hay cambio obligatorio, queda el diálogo forzado. `bootSlide` es la única animación nueva y `prefers-reduced-motion` deja la barra estática. Sin cambios en backend/auth.
- **Iconos:** OKX y Binance usan ahora sus marcas oficiales en la barra inferior mediante las máscaras SVG locales existentes (`/brand/exchanges/*.svg`); se retiró el plus genérico y el matraz del testnet. Actividad usa un pulso y Backtest un reloj de historial (distinto del gráfico de Actividad). Tamaño 18 px en escritorio, 15 px en móvil; el logo activo OKX toma `--mint`.
- **Pruebas:** `node --check` OK; suite **86 passed** (aserciones actualizadas: cuatro wordmarks por boot, `auth-screen` con `hidden`, iconos de nav y ausencia de los antiguos solo dentro del `<nav>`). E2E Edge móvil 390×844 con `/api/auth/status` retrasado 1,4 s: a 180 ms solo boot visible, login y app ocultos; con sesión tras resolver boot oculto + app visible, login oculto; sin sesión boot oculto + login visible, app oculto. Escritorio: 19 px para SVGs de las cuatro secciones y 18 px para OKX/Binance; móvil 15 px, máscaras cargadas, OKX activo rgb(102,239,209). Reduced-motion: barra boot `animation:none`. Sin errores de página/HTTP.
- **Versión/entrega:** 0.14.7 en `__init__.py`, package/lock, HTML/sidebar/tests; SW `desdibot-shell-v42`; assets `?v=0.14.7`. Capturas nuevas 59 (arranque móvil) y 60 (barra inferior con iconos). README, guía de usuarios y AGENTS actualizados. Commit `c24348e` a main; deploy `4c809fdf-5511-4ff3-b717-34ed9c2ad9dd` **SUCCESS**; `/api/health` público 0.14.7, `cloud_ready=true`, `setup_required=false`, HTML/JS/CSS/SW verificados. Backend local reiniciado en 0.14.7 (listener 24960), datos/hashes conservados. No se enviaron órdenes reales.
