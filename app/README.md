# DesDiBot · MVP de trading y análisis local

**Versión 0.16.1 · un solo resaltado activo en el menú · estudio de gráfico ampliado, historial de entradas sobre las velas, visor táctil de capturas y menú superior con selección activa · corrección de posiciones cortas, bloqueos duplicados y precio real de cierre en OKX · pestañas OKX/Binance separadas en móvil y grupos de Parámetros cerrados al entrar · interfaz en español e inglés con ruta `/en`, botón de idioma junto al tema y detección del idioma del dispositivo · arranque sin destello del login e iconos de navegación acordes · logo de la app vuelve al inicio y refresca el estado · retirado de la interfaz el paper clásico y su selector de modo · correcciones de actualización SSE, foco de tarjetas y menú móvil en pantallas estrechas · menú de cuentas con etiquetas del color de su entorno y pill DEMO · acceso móvil con marca DesDiBot, gráfico animado y tema claro/oscuro · tarjeta de cuenta profesional · acceso multiusuario con usuario y contraseña, espacios aislados por cuenta y gestión de usuarios · interfaz de 6 pestañas, safe-area iPhone, overlay de posición, feed público OKX con fallback, nomenclatura coherente y ejecutores reales OKX/Binance con confirmación**

DesDiBot es una PWA instalable para configurar, iniciar, detener y observar el bot desde escritorio o móvil, con un gráfico de velas profesional, indicadores y herramientas de dibujo. El backend puede vivir en tu computadora o en Railway; los precios públicos llegan de proveedores de mercado (Binance USDⓈ-M y/u OKX, según la vista). **OKX - Demo** y **Binance - Testnet** usan dinero ficticio; **OKX - Cuenta Real** y **Binance - Cuenta Real** son ejecutores separados de dinero real que solo se arman tras confirmación explícita y con credenciales cifradas.

![Dashboard de DesDiBot en modo claro con su logotipo y gráfico de velas](docs/screenshots/23-desdibot-dashboard-claro.png)

## Empezar ahora en esta PC

El entorno ya está instalado en `app/.venv`. Desde esta carpeta:

```powershell
.\.venv\Scripts\python.exe -B run.py
```

También puedes hacer doble clic en [`iniciar.bat`](iniciar.bat). Se abrirá `http://127.0.0.1:8765` en el navegador. La primera vez te pedirá **crear la cuenta administradora** con un nombre de usuario y una contraseña local de al menos 10 caracteres con letras y números; no existe una contraseña por defecto. Después se entra con usuario y contraseña. El acceso de un solo usuario de versiones anteriores se conserva como el administrador `admin`.

Guía completa para otra PC: [`docs/INSTALACION_OTRA_PC.md`](docs/INSTALACION_OTRA_PC.md).

Resumen en PowerShell (Windows con Python 3.12+):

```powershell
git clone https://github.com/SuperDuty25/TradingView.git
cd TradingView\app
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -B run.py
```

La primera vez abre `http://127.0.0.1:8765` y pide crear la cuenta administradora (usuario y contraseña). Para la nube, consulta la [guía de Railway](docs/RAILWAY.md). Las credenciales y `app/var/` no se clonan: vuelve a conectar tus API en la PC nueva. La guía detalla requisitos, actualización, pruebas y datasets incluidos.
Para las pruebas de desarrollo: instala `requirements-dev.txt`. No descargues navegadores de Playwright si ya tienes Microsoft Edge; se usó el Edge instalado.

- **Captura automática de entradas OKX (v0.9.3):** al confirmar una entrada y su OCO se genera en el servidor una imagen SVG con las últimas 96 velas cerradas, volumen, entrada, SL, TP, zonas de riesgo/beneficio y vela de señal. Queda guardada en SQLite y se puede abrir desde la posición y el historial de operaciones cerradas; no depende del móvil y nunca bloquea la orden.

- **OKX Real · ejecución con dinero real (v0.10.0):** pestaña separada **OKX Real**, credenciales propias cifradas, API key real con permiso trade sin retiros, cliente sin cabecera simulada, entrada a mercado + OCO TP/SL confirmado, reconciliación al reiniciar, límites de pérdida diaria/máximo diario, capturas propias y doble confirmación explícita antes de armar. Las entradas reales se desarman al reiniciar; una posición real abierta se sigue gestionando si existe. Requiere que el usuario fondee su cuenta y pulse Armar con dinero real. Guía: [docs/OKX_REAL.md](docs/OKX_REAL.md).

- **Interfaz consolidada (v0.11.0):** navegación en 6 pestañas: **Resumen, Parámetros, Actividad, Backtest, OKX y Binance**. OKX agrupa **Demo · BT** y **Cuenta Real** en submódulos; Binance agrupa **Testnet** y **Cuenta Real (ejecución real con confirmación explícita)**. El Resumen es un dashboard multicuenta animado con estado de las cuatro cuentas, ADN de la estrategia y gráfico de mercado. Se retiró el modal antiguo de modo paper y los avisos de «bot detenido» que no reflejaban OKX BT.

## Qué ya funciona

- **Acceso multiusuario (v0.14.0):** primer uso creando la cuenta administradora con usuario + contraseña; después, inicio de sesión con ambos datos. Botones de ojo para mostrar/ocultar contraseña; hash `scrypt` con sal; sesión en cookie `HttpOnly`, `SameSite=Strict`, CSRF y límite de intentos por IP y por usuario. No hay usuario/contraseña embebidos ni registro público. El administrador crea cuentas desde **Mi cuenta → Usuarios**, asigna rol y contraseña temporal; la persona debe cambiarla en su primer acceso. Ver [usuarios y acceso](docs/USUARIOS_Y_ACCESO.md).
- **Un espacio aislado por usuario (v0.14.0):** cada cuenta tiene su propia base SQLite con configuración versionada, paper, posiciones, historial, logs y credenciales cifradas; sus bots se inician y recuperan por separado aunque el dueño no tenga sesión abierta. El `admin` existente conserva la base principal y sus datos. Desactivar una cuenta revoca sus sesiones pero no abandona sus posiciones abiertas. Es una base multiusuario local/single-instance, no un SaaS público con facturación ni auto-registro.
- **Logo y tarjeta de cuenta (v0.14.1; navegación del logo actualizada en v0.14.6):** pulsar el logotipo de DesDiBot en el lateral de escritorio o en la cabecera móvil lleva al inicio (**Resumen**, `#dashboard`) sin recargar la página y refresca el estado del panel. En la pantalla de acceso, el logo mantiene la recarga del login. En el lateral, la cuenta ya no es una línea de texto: es una tarjeta con avatar, nombre de usuario y subtítulo **Administración de usuarios** para el administrador o **Mi cuenta** para un usuario normal. El menú móvil usa **Administración de usuarios** / **Seguridad de mi cuenta**.
- **Arranque sin destello y barra inferior coherente (v0.14.7):** al abrir la PWA, mientras se consulta la sesión se muestra una pantalla de arranque con la marca y «Comprobando sesión…»; ni el login ni el panel se pintan antes de resolver la sesión. En la barra inferior, OKX y Binance usan sus marcas de exchange, Actividad un pulso y Backtest un reloj de historial (18 px en escritorio, 15 px en móvil). Con `prefers-reduced-motion` la barra de progreso del arranque queda estática.
- **Interfaz en español e inglés (v0.15.0):** botón de idioma **EN/ES** junto al selector claro/oscuro, en el acceso y en la barra superior. El español vive en `/` y el inglés en `/en` (también `/en/`), con la misma PWA y service worker; se puede abrir o recargar directo `/en`. La elección se guarda en `localStorage` y cookie `desdibot_lang`; sin preferencia, `navigator.language` decide: `es-*` abre español y inglés u otro idioma abre `/en`. Al cambiar de idioma se conservan hash/vista, tema y sesión. La traducción cubre la interfaz, navegación, formularios, mensajes dinámicos del cliente y el esquema de parámetros; algunos registros o mensajes de error generados por el backend pueden permanecer en español.
- **Pestañas y parámetros en móvil (v0.15.1):** en pantallas de hasta 700 px, las dos cuentas de OKX y las dos de Binance se muestran como **botones independientes** con borde, fondo y separación propios, en vez de una única ventana segmentada; siguen siendo dos opciones por exchange y conservan su estado activo. Los **siete grupos de Parámetros** empiezan cerrados al entrar, también tras recargar; solo se abren al pulsar su cabecera, al buscar (para mostrar coincidencias) o al enfocar un campo con error. No cambia el comportamiento de escritorio.
- **Cortos de OKX y cierre real (v0.15.2):** OKX expresa los contratos firmados en modo neto; un corto de 77 contratos llega como `pos=-77` mientras el registro local guarda `contracts=77` y `side=-1`. El monitor ahora compara magnitudes y valida la dirección aparte, sin bloquear falsamente los cortos; un desajuste real sigue bloqueando y cada estado se registra una sola vez. Al ejecutarse el OCO, lee el precio medio y la hora reales de `positions-history` de OKX y vincula la orden de cierre; si no puede leerlos, estima y lo advierte. Detalle del incidente real de OKX Demo y de la diferencia entre el PnL local antiguo y el realizado: [informe del incidente](docs/INCIDENTE_OKX_DEMO_2026-12-22.md).
- **Un solo resaltado en el menú (v0.16.1):** «Resumen» conservaba un fondo y borde destacados por su estilo `.pm-home` aunque no tuviera `.active`. Se retiró ese adorno permanente; ahora solo la sección realmente activa recibe fondo, borde, acento y ✓. En pantallas táctiles también se neutraliza el `:hover` pegajoso de filas inactivas. En OKX Demo se resalta solo OKX - Demo; al volver a Resumen se resalta solo Resumen.
- **Visor táctil y menú activo (v0.16.0):** las capturas de OKX se amplían dentro de la app en un diálogo a pantalla completa sobre móvil, con botón de cierre grande siempre visible, Escape, toque en el fondo para cerrar, zoom −/＋, ajuste a pantalla y desplazamiento táctil. Ya no abren una pestaña externa sin navegación propia. En móvil arrancan al 175 % para leer el detalle; al acercar se puede recorrer la imagen en ambos ejes. Al cerrar se libera el bloqueo de scroll de la página. El menú superior marca con color, `aria-current` y ✓ la cuenta activa: Resumen en el panel o el entorno exacto (OKX Demo/Real, Binance Testnet/Real) al estar en esa sección.
- **Estudio de gráfico (v0.16.0):** el editor suma Canal paralelo (3 clics), Rayo, línea Vertical, Rehacer y Riesgo/Beneficio con relación R:B configurable (1:1 a 1:4) y zonas de riesgo/objetivo. Conserva Cursor, Tendencia, Horizontal, Zona, Fibonacci y Medir; `Ctrl+Z`/`Ctrl+Y` deshacen y rehacen. Las herramientas y dibujos se guardan por usuario, símbolo y temporalidad. Se añadieron EMA 200, Keltner (20, 2 · ATR), ATR 14 y Estocástico (14, 3, 3), además de Volumen, EMA 20/50, SMA 200, Bollinger, VWAP, RSI y MACD: 12 indicadores técnicos, con paneles inferiores sincronizados y paletas claro/oscuro. Recentrar, Pantalla completa y el botón **Historial** mejoran la navegación; el estado del gráfico sigue siendo análisis visual y no altera el motor.
- **Operación actual e historial en las velas (v0.16.0):** una posición abierta sigue mostrando su banner, zonas de riesgo/beneficio, entrada, SL y TP; el overlay se probó sin cambios en móvil. Como capa independiente, **Entradas históricas** marca con una flecha cada vela de entrada de las operaciones cerradas de OKX Demo/Real y Binance Testnet/Real para el símbolo actual, con el entorno, lado y resultado R (por ejemplo `OKX DEMO · CORTO · −0,83R`). Es un indicador visual del navegador, activado por defecto y con preferencia local por usuario; no crea órdenes ni modifica el PnL del historial. Solo pueden marcarse operaciones cuya vela esté dentro del rango cargado (OKX público entrega hasta 300 velas; por eso en 1m una operación antigua puede quedar fuera). Si falta alguna, el gráfico lo avisa y sugiere una temporalidad mayor; «Historial» centra la última entrada disponible.
- **Acceso móvil con identidad y movimiento (v0.14.2):** en pantallas de hasta 900 px el login deja de mostrar solo la tarjeta: recupera el wordmark DesDiBot (recargable), el lema «Decisiones claras. Riesgo primero.», una rejilla técnica sutil, halos animados y un gráfico de mercado decorativo con línea luminosa, pulso, barras y chip Multicuenta. La tarjeta tiene borde superior luminoso y un brillo suave que recorre el botón; el login diario cabe en 390×844 con el botón visible. Todo el movimiento se desactiva con `prefers-reduced-motion`; el login de escritorio conserva su composición. Capturas 51–53.
- **Menú de cuentas con color propio (v0.14.3):** en **Panel y cuentas** el nombre, el kicker y la pill de cada cuenta usan el mismo acento de su entorno: OKX Demo en cian, OKX/Binance Cuenta Real en rosa-rojo, Binance Testnet en oro. El hover y la flecha de cada fila también adoptan su acento, con variantes oscuras legibles para tema claro. La pill de OKX Demo ahora dice **DEMO** en lugar de «FICTICIO»; las advertencias que explican que el dinero es ficticio se conservan.
- **Estabilidad de actualizaciones y menú móvil (v0.14.4):** las vistas Backtest, OKX y Binance reciben los estados SSE sin errores de JavaScript; las tarjetas de cuentas del Resumen se actualizan en su sitio y ya no pierden el foco ni el hover cada ~2 s; el antiguo DOM paper oculto no se recalcula en cada evento. En móvil, **Panel y cuentas** queda dentro del viewport desde 360 px y desplaza sus filas en pantallas bajas/horizontales.
- **Acceso sin borrado inesperado (v0.4.1):** al cerrar sesión o expirar, se pausa el refresco del gráfico y las respuestas `401` tardías ya no reinician la pantalla de acceso ni borran el campo de contraseña. El mensaje de cierre de sesión se conserva. Al reingresar, el gráfico reanuda sus actualizaciones. Verificado escribiendo la contraseña con pausas de un segundo durante más de seis segundos tras cerrar sesión y tras expirar la sesión.
- **Tema claro / oscuro (v0.4.0):** botón con sol y luna en el acceso y en la barra superior. Empieza en oscuro; al pulsar cambia toda la interfaz —panel, parámetros, cuenta real, actividad, modales, avisos, gráfico, indicadores y dibujos— y recuerda la elección en `localStorage` (`desdibot_theme`). Un script mínimo aplica el tema antes de pintar para evitar parpadeos. Actualiza `theme-color`, favicon y el logotipo correspondiente. Es una preferencia de presentación: no cambia ni la estrategia ni el modo Demo/Real.
- **Identidad propia:** logotipo horizontal y monograma DB aportados por el usuario, cada uno en variante para fondo claro (azul oscuro/turquesa) y fondo oscuro (blanco/turquesa). La barra lateral, el acceso y la cabecera móvil usan el logotipo; los iconos PWA y favicons usan el monograma. Ver [organización de marca](#marca-e-iconos).
- **Testnet · ejecución con dinero ficticio (v0.5.0):** nueva vista **Testnet** en la navegación, separada de Demo y de la cuenta real. Conecta API key/secret de Binance Futures Testnet cifradas con DPAPI en tablas propias; muestra saldo, posiciones y órdenes reales de prueba; permite configurar límite de pérdida diaria y máximo de operaciones, armar/detener, reconciliar y «Cerrar todo Testnet» con confirmación. Usa velas y saldo de Testnet, no el feed de producción. Cada entrada se protege obligatoriamente con STOP_MARKET y TAKE_PROFIT_MARKET closePosition y hay cierre de emergencia/estado incierto seguro. La primera versión no admite break-even automático (`usarBE` debe estar desactivado para armar). Guía y límites en [docs/TESTNET.md](docs/TESTNET.md). Probado con exchange simulado; **aún no se ha enviado una orden con credenciales Testnet reales**.
- **Selector de modo heredado:** su diálogo se retiró de la interfaz en v0.14.5. Las rutas `/api/mode` siguen en el backend por compatibilidad; el antiguo valor `real_not_ready` no describe a los ejecutores reales separados de OKX y Binance. Ver [cuenta real y fondos](docs/CUENTA_REAL_Y_FONDOS.md).
- **Conexión real heredada de solo lectura (v0.3.0):** su panel quedó oculto en la interfaz consolidada v0.11. El código histórico de esa conexión usa únicamente `GET` firmados de Binance (`/fapi/v1/time`, `/fapi/v2/account`, `/fapi/v1/openOrders`) y no crea órdenes; ambos secretos se cifran con **Windows DPAPI** y nunca se devuelven al frontend. La ejecución real actual vive en **OKX - Cuenta Real** y **Binance - Cuenta Real**, con credenciales propias cifradas, confirmación explícita, límites, reconciliación y protección obligatoria. Ver [OKX Real](docs/OKX_REAL.md), [Binance Real](docs/BINANCE_REAL.md) y capturas históricas 17–19.
- **Gráfico de velas:** gráfico local con TradingView Lightweight Charts 5.4.0 (Apache-2.0, empaquetado en el backend, sin CDN). Incluye BTCUSDT/ETHUSDT, intervalos 1m/5m/15m/1h/4h/1d, zoom/arrastre, cruce de precios, lectura OHLC/volumen y tarjeta de último precio. El par y la temporalidad del gráfico son independientes de los del bot; se recuerdan en el navegador.
- **Indicadores:** volumen, EMA 20, EMA 50, SMA 200, Bandas de Bollinger (20, 2), VWAP diario, RSI 14 y MACD (12, 26, 9) en paneles inferiores. Se encienden/apagan desde «Indicadores»; la selección persiste en el navegador. Son cálculos estándar de análisis técnico y **no** cambian las reglas del bot.
- **Herramientas de dibujo:** línea de tendencia, línea horizontal, zona rectangular, retroceso de Fibonacci (0; 0,236; 0,382; 0,5; 0,618; 0,786; 1) y medición porcentual con número de velas. Se guardan por símbolo/temporalidad en `localStorage`, con deshacer y limpiar previa confirmación. No son órdenes ni niveles automáticos del motor.
- **PWA instalable en español:** seis pestañas (Resumen, Parámetros, Actividad, Backtest, OKX y Binance). Diseño responsive verificado a 1440 px, 390 px, 360 px y móvil horizontal. Manifest, iconos y service worker que cachea solo el shell estático; nunca cachea `/api/*`. El botón «Instalar como app» aparece cuando el navegador ofrece el prompt.
- **Panel de parámetros:** 40 campos validados organizados en siete grupos. Edición, búsqueda, detección de cambios, descartar, cargar valores baseline, guardado versionado y hash de cada versión.
- **Retiro del paper clásico de la interfaz (v0.14.5):** se eliminaron del frontend el antiguo hero/métricas, posición paper, últimos trades, controles Iniciar/Detener/Cerrar todo, tarjeta Reiniciar cuenta paper, selector de modo y el JavaScript asociado. El backend conserva el motor y las rutas `/api/control/*` por compatibilidad y pruebas. La pestaña **Actividad** queda como archivo de solo lectura del historial paper y los eventos del sistema. Las operaciones de prueba visibles se gestionan en **OKX - Demo** y **Binance - Testnet**.
- **Estado en vivo:** cabecera con precio y estado del feed, Resumen multicuenta con estado de las cuatro cuentas, ADN de la estrategia y gráfico de mercado; cada cuenta muestra su saldo, posición, riesgo y controles cuando aplica. La interfaz se actualiza por SSE y tiene polling de respaldo.
- **Historial y trazabilidad:** cada espacio SQLite guarda su configuración versionada, cuenta, posición, operaciones y eventos; la base principal guarda además las cuentas, roles y sesiones. Cada trade conserva la instantánea JSON completa de la configuración con la que nació.
- **Cambios mientras opera:** modificar riesgo u otro parámetro guarda una versión nueva para la **siguiente operación**; la posición viva conserva su snapshot y su SL/TP. Cambiar el símbolo o la temporalidad de señal exige detener el bot y estar sin posición.
- **Persistencia:** al reiniciar el backend se recuperan la cuenta, la posición, el bot habilitado y la última vela procesada. El historial de mercado se vuelve a sincronizar y no se abren operaciones por señales atrasadas.

La especificación completa de producto está en el [diario persistente](../DIARIO_AGENTE.md) §10.

## Multiusuario y acceso (v0.14.0)

- **Entrar:** la pantalla de acceso pide **Usuario** y **Contraseña**. El usuario se guarda y compara en minúsculas (3–32 caracteres: letras, números, punto, guion o guion bajo); el navegador recuerda solo el último nombre usado, nunca la contraseña. Los errores de credenciales no distinguen si falló el usuario o la contraseña.
- **Administrador:** el primer usuario creado (o el `admin` migrado de v0.13.x) tiene rol `admin`. Desde la tarjeta de cuenta del lateral (**Administración de usuarios**) o el menú superior **Panel y cuentas → Administración de usuarios** puede crear usuarios, designar administradores, restablecer contraseñas y activar/desactivar cuentas. No se pueden eliminar cuentas desde el panel y siempre queda al menos un administrador activo.
- **Primer acceso de un usuario nuevo:** el administrador le asigna una contraseña temporal. Al entrar, el backend bloquea el resto de rutas (`403 password_change_required`) hasta que la cambie; ese cambio exige la temporal actual y una nueva de al menos 10 caracteres con letras y números. Después se recarga la sesión y entra a su propio espacio.
- **Cambios de contraseña:** cada persona puede cambiar la suya desde **Mi cuenta**. Se revocan las demás sesiones de esa cuenta y se conserva la sesión actual. Restablecer la clave de otro usuario revoca todas sus sesiones y le obliga a cambiarla al entrar. Desactivar revoca las sesiones y bloquea nuevos inicios.
- **Aislamiento:** la base principal `app/var/smc_control.sqlite3` conserva las cuentas/sesiones y el espacio del administrador original. Cada usuario adicional tiene su archivo `app/var/workspaces/u-00000002.sqlite3`, etc., con su configuración, bots, paper, credenciales OKX/Binance/Testnet, posiciones, trades, logs y capturas. El servidor resuelve el espacio desde la sesión; un usuario normal no puede listar ni administrar cuentas ajenas. Los indicadores/dibujos del gráfico en `localStorage` se separan por usuario en el navegador.
- **Operación y desactivación:** al arrancar se recuperan todos los espacios existentes. Desactivar una cuenta no detiene sus bots ni cierra posiciones: se conserva la gestión para no dejar protecciones abandonadas. Para retirar a alguien con operaciones abiertas, primero hay que detener/cerrar desde su cuenta o coordinar la gestión; desactivar solo corta el acceso.
- **Límites de comercialización:** esta entrega permite varias cuentas reales en una sola instancia con SQLite. No incluye auto-registro público, verificación de correo, recuperación por email, facturación, límites de plan, cuotas por usuario, aislamiento de procesos ni alta disponibilidad. Cada workspace activo mantiene su propio feed y servicios; para muchos clientes habría que separar instancias/orquestación y revisar consumo. El administrador de la instalación controla el servidor y los archivos aunque la API no le muestre los datos ajenos.
- **Respaldo:** detén el backend y copia la carpeta `app/var` completa (incluye `workspaces/`). En Railway el mismo árbol vive bajo `/data`. No compartas ni subas esa carpeta a Git: contiene hashes y credenciales cifradas.
- **Railway:** `DESDIBOT_ADMIN_PASSWORD` sigue siendo la fuente autoritativa de la clave de `admin` al arrancar; cámbiala en las variables de Railway para que el cambio de admin sea permanente en la nube. Las demás cuentas cambian su clave desde el panel con normalidad.

## Recorrido de la interfaz

| Pantalla | Qué permite |
|---|---|
| Acceso | Elegir usuario y contraseña; crear la cuenta administradora en el primer arranque. |
| Mi cuenta y usuarios | Cambiar la propia contraseña; si eres administrador, crear/editar cuentas, roles, claves temporales y activación. |
| Resumen | Estado del motor, controles, métricas, precio de futuros, posición, snapshot, última señal, operaciones y eventos. |
| Parámetros | Editar los 40 campos, buscar, ver ayuda y qué cambió. El aside muestra versión, cambios pendientes y acciones. |
| Actividad | Historial de trades cerrados y registro de eventos. |

Capturas vigentes **v0.4.0**: [acceso oscuro](docs/screenshots/20-desdibot-acceso-oscuro.png) · [acceso claro](docs/screenshots/21-desdibot-acceso-claro.png) · [dashboard oscuro](docs/screenshots/22-desdibot-dashboard-oscuro.png) · [dashboard claro](docs/screenshots/23-desdibot-dashboard-claro.png) · [dashboard claro con todos los indicadores y dibujos](docs/screenshots/24-desdibot-dashboard-claro-indicadores.png) · [parámetros en claro con Cuenta real](docs/screenshots/25-desdibot-parametros-claro.png) · [móvil claro](docs/screenshots/26-desdibot-movil-claro.png) · [móvil oscuro](docs/screenshots/27-desdibot-movil-oscuro.png).

**Testnet v0.5.0 (datos ficticios con exchange simulado):** [conectar Testnet](docs/screenshots/28-desdibot-testnet-conectar-oscuro.png) · [posición protegida en oscuro](docs/screenshots/29-desdibot-testnet-posicion-oscuro.png) · [posición protegida en claro](docs/screenshots/30-desdibot-testnet-posicion-claro.png) · [vista móvil](docs/screenshots/31-desdibot-testnet-movil-claro.png). Ninguna captura corresponde a una cuenta real ni a una orden real ejecutada.

**Acceso multiusuario v0.14.0 (base temporal de prueba, usuarios `admin` y `ana.trader`):** [login con usuario en oscuro](docs/screenshots/40-desdibot-login-usuario-oscuro.png) · [login en claro](docs/screenshots/41-desdibot-login-usuario-claro.png) · [gestión de usuarios del administrador](docs/screenshots/42-desdibot-usuarios-admin.png) · [cambio obligatorio de contraseña temporal](docs/screenshots/43-desdibot-cambio-obligatorio.png) · [usuarios en móvil 390 px](docs/screenshots/44-desdibot-usuarios-movil.png) · [login móvil](docs/screenshots/45-desdibot-login-movil.png) · [crear usuario en móvil](docs/screenshots/46-desdibot-crear-usuario-movil.png) · [usuarios en móvil, tema claro](docs/screenshots/47-desdibot-usuarios-movil-claro.png). Son cuentas y contraseñas de prueba, no credenciales reales.

**Tarjeta de cuenta y logo recargable v0.14.1:** [tarjeta lateral en oscuro](docs/screenshots/48-desdibot-cuenta-lateral-oscuro.png) · [tarjeta lateral en claro](docs/screenshots/49-desdibot-cuenta-lateral-claro.png) · [menú móvil con Administración de usuarios](docs/screenshots/50-desdibot-menu-cuenta-movil.png).

**Acceso móvil v0.14.2:** [login móvil oscuro](docs/screenshots/51-desdibot-login-movil-oscuro.png) · [login móvil claro](docs/screenshots/52-desdibot-login-movil-claro.png) · [primer acceso móvil](docs/screenshots/53-desdibot-acceso-movil-primer-uso.png).

**Menú de cuentas v0.14.3:** [etiquetas con acento en oscuro](docs/screenshots/54-desdibot-menu-cuentas-colores-oscuro.png) · [en claro](docs/screenshots/55-desdibot-menu-cuentas-colores-claro.png) · [menú completo en móvil](docs/screenshots/56-desdibot-menu-cuentas-colores-movil.png).

**Menú móvil v0.14.4:** [pantalla de 360 px](docs/screenshots/57-desdibot-menu-cuentas-pantalla-360.png) · [móvil horizontal con desplazamiento interno](docs/screenshots/58-desdibot-menu-cuentas-movil-horizontal.png).

**Arranque e iconos v0.14.7:** [pantalla de arranque en móvil](docs/screenshots/59-desdibot-arranque-comprobando-sesion.png) · [barra inferior con iconos nuevos](docs/screenshots/60-desdibot-barra-inferior-iconos.png).

**Interfaz en inglés v0.15.0:** [acceso móvil en inglés](docs/screenshots/61-desdibot-acceso-ingles-movil.png) · [panel móvil en inglés](docs/screenshots/62-desdibot-panel-ingles-movil.png).

**Pestañas y parámetros móviles v0.15.1:** [OKX con dos botones separados](docs/screenshots/63-desdibot-okx-opciones-separadas-movil.png) · [Binance con dos botones separados](docs/screenshots/64-desdibot-binance-opciones-separadas-movil.png) · [siete grupos de Parámetros cerrados](docs/screenshots/65-desdibot-parametros-grupos-cerrados-movil.png).

**Visor, menú y estudio de gráfico v0.16.0 (capturas móviles con datos de prueba locales):** [visor de captura con cierre y zoom](docs/screenshots/66-desdibot-visor-captura-movil.png) · [OKX Demo seleccionado en el menú](docs/screenshots/67-desdibot-menu-okx-activo-movil.png) · [gráfico con indicadores, herramientas e historial](docs/screenshots/68-desdibot-grafico-estudio-movil.png).

Historial de versiones anteriores (conservan la identidad previa a los logos aportados): **v0.2.0** [acceso con ojo](docs/screenshots/09-desdibot-acceso-visible.png) · [dashboard](docs/screenshots/10-desdibot-dashboard-grafico.png) · [indicadores](docs/screenshots/11-desdibot-grafico-indicadores.png) · [dibujos](docs/screenshots/12-desdibot-grafico-herramientas.png) · [modos](docs/screenshots/13-desdibot-modo-demo-real.png) · [móvil](docs/screenshots/14-desdibot-movil-grafico.png); **v0.3.0** [cuenta real sin conectar](docs/screenshots/17-desdibot-cuenta-real-desconectada.png) · [conexión de solo lectura con datos de prueba simulados](docs/screenshots/18-desdibot-cuenta-real-conectada.png). Las capturas no muestran una cuenta real del usuario ni claves reales.

### Marca e iconos

![Logotipos de DesDiBot para tema claro y oscuro y favicons](docs/brand-preview.png)

- **Originales sin modificar:** [`assets/brand/originals/`](assets/brand/originals/) conserva los cuatro PNG entregados. `desdibot-wordmark-light.png` y `desdibot-wordmark-dark.png` son los horizontales con texto para tema claro y oscuro; `desdibot-monogram-light.png` y `desdibot-monogram-dark.png` son los monogramas DB.
- **Recursos web optimizados:** [`static/brand/`](static/brand/) contiene los logotipos recortados y reducidos con transparencia (wordmarks 741×128; monogramas 512×512) y los favicons `favicon-light.png` / `favicon-dark.png`.
- **Favicon e iconos PWA:** `static/favicon.ico` multirresolución y `static/icons/icon-180.png`, `icon-192.png`, `icon-512.png` generados desde el monograma oscuro sobre fondo de marca opaco. El `<link rel="icon">` cambia entre `favicon-light.png` y `favicon-dark.png` al alternar el tema; `manifest.webmanifest` apunta a los iconos PWA propios. El favicon SVG antiguo fue retirado.
- **Reproducible:** `python scripts/prepare_brand_assets.py` (Pillow) regenera los derivados desde los originales; no requiere Node ni servicios externos en ejecución. La aplicación sirve los recursos desde su propio backend, sin CDN.

## Configuración expuesta

Los nombres y defaults son los del motor Python original; `apal` admite hasta **50x como máximo configurable**, pero el valor baseline sigue siendo **5x**. La lista efectiva está en [`smcdesk/config.py`](smcdesk/config.py) y se sirve como esquema al frontend:

1. **Mercado y temporalidad:** `symbol` (BTCUSDT/ETHUSDT), `chartTf`, `htfTf`.
2. **Estructura:** `htfLen`, `intLen`, `nSlots`, `scanMax`.
3. **Order Blocks e ineficiencias:** `reqSweep`, `reqFvg`, `eqTol`.
4. **Zona y sesiones:** `modoZona`, `usarKZ`, `kzTz`, horarios y activación de Londres/NY/Asia.
5. **Sesgo y confirmación:** `usarSesgo`, `soloChoch`, `maxEspera`, `maxUsos`, `toque`.
6. **Objetivo y protección:** `slBuf`, `rr`, `minRR`, `modoTP`, `usarBE`, `beR`, `beOff`, `maxHoras`.
7. **Riesgo y ejecución:** `dirOp`, `riesgoPct`, `apal`, `comision`, `slipTicks`, `tick`, `enteras`, `capital`.

`capital` no se cambia en caliente: para modificarlo se usa **Reiniciar cuenta paper**, que vacía el historial y restablece el saldo. `eqTol` se conserva por compatibilidad; EQH/EQL son visuales en Pine y no afectan las señales de este MVP. Tampoco se exponen colores, paneles ni toggles de dibujo de Pine porque no cambian el motor.

## Arquitectura

```text
Navegador de escritorio / móvil
PWA: static/index.html + styles.css + theme.css + theme-init.js + account.css + app.js + chart.js + sw.js + manifest
           │ HTTPS local, cookie de sesión, CSRF, SSE /api/stream
           ▼
FastAPI local (smcdesk/api.py) ── autenticación scrypt/sesiones + roles
           │  WorkspaceManager (smcdesk/workspaces.py) elige el espacio por sesión
           ├── admin → app/var/smc_control.sqlite3 (cuentas + datos del admin original)
           └── usuarios adicionales → app/var/workspaces/u-00000002.sqlite3, …
           │
TradingService (smcdesk/service.py)
  controles · snapshot de config · paper broker · logs · recovery
           │                           │
SQLite (smcdesk/storage.py)        motor SMC (smcdesk/strategy.py)
  config_versions, account,          replay sobre velas cerradas
  position, trades, logs, users      mismas reglas del baseline Python
           │
smcdesk/market.py · REST público de Binance USDⓈ-M cada 2 s
  historial inicial de 1.500 velas, velas recientes y último precio

Gráfico (navegador): static/chart.js + static/vendor/lightweight-charts.js
  REST autenticado /api/chart/candles → velas públicas de futuros (no bot)
```

Archivos principales:

| Archivo | Responsabilidad |
|---|---|
| `smcdesk/config.py` | 40 campos, tipos/rangos, defaults, validación, hash canónico, esquema UI. |
| `smcdesk/strategy.py` | Motor SMC adaptado del backtest: pivotes, liquidez, FVG, OB HTF, setups, TP/SL. |
| `smcdesk/service.py` | Estado del bot, paper broker, snapshot de trades, persistencia, SSE, controles, feed REST. |
| `smcdesk/storage.py` | SQLite con WAL, versiones de config, trades, logs, usuarios/sesiones. |
| `smcdesk/api.py` | Rutas REST/SSE, autenticación, CSRF, cabeceras CSP/seguridad, estáticos. |
| `smcdesk/auth.py` | scrypt, validación/normalización de usuario y contraseña, tokens de sesión. |
| `smcdesk/workspaces.py` | `Workspace` y `WorkspaceManager`: un conjunto completo de servicios y SQLite por usuario; el id 1 es la base principal. |
| `smcdesk/real_account.py` | Cliente HMAC Binance **solo GET**: time, account, openOrders; normalización de saldo/posiciones; `RealAccountService` y estado sin secretos. |
| `smcdesk/vault.py` | Cifrado/descifrado Windows DPAPI del usuario actual; sin dependencias externas. |
| `smcdesk/testnet.py` | Cliente REST HMAC solo para el host oficial Futures Testnet y adaptador de ejecución protegida. |
| `smcdesk/testnet_service.py` | Servicio Testnet: credenciales separadas, feed de velas Testnet, señales SMC, límites, reconciliación, recuperación y registro local. |
| `static/testnet.css` | Estilos de la vista Testnet, compatibles con ambos temas. |
| `static/app.js`, `static/account.css`, `static/theme.css`, `static/theme-init.js`, `static/index.html`, `static/styles.css` | PWA, panel, modos, login usuario+contraseña, mi cuenta/usuarios, tema persistente y estilos claros/oscuros sin CDN. |
| `static/chart.js` | Gráfico de velas, indicadores, dibujos y paletas sincronizadas al tema. |
| `static/brand/`, `static/icons/`, `static/favicon.ico` | Logotipos optimizados, favicons e iconos PWA propios. |
| `assets/brand/originals/`, `scripts/prepare_brand_assets.py` | Originales entregados sin modificar y generador reproducible de derivados. |
| `frontend/chart-entry.mjs`, `package.json`, `static/vendor/lightweight-charts.js` | Build reproducible del gráfico (`npm install && npm run build:chart`); el bundle ya está incluido para ejecutar sin Node. |
| `tests/` | 86 pruebas: configuración, broker, recovery, API, modos, gráfico, conexión real solo lectura, cifrado DPAPI, tema, marca, adaptador/servicio Testnet, OKX/Binance y multiusuario (roles, migración, aislamiento, reinicio y revocación de sesiones). |

## Modelo paper: qué hace exactamente y qué no

El backend conserva este motor y sus rutas por compatibilidad y para las pruebas; su dashboard clásico (hero, métricas, controles) fue retirado de la interfaz en v0.14.5. La pestaña **Actividad** funciona como archivo de solo lectura del historial paper y los eventos del sistema. Las operaciones de prueba visibles en la PWA actual se gestionan desde **OKX - Demo** y **Binance - Testnet**.

El backend consulta las velas del **perpetuo USDT-M** de Binance (`fapi.binance.com/fapi/v1/klines`) cada dos segundos. No usa las velas spot de los CSV históricos. El motor solo evalúa **velas cerradas**, igual que la idea original de no repintar; la vela en formación solo actualiza el último precio.

Decisiones y diferencias del MVP, deliberadas y visibles:

1. **Entrada:** al cerrarse una vela con señal cruda válida y estar plano/habilitado/dirección permitida, el paper abre al instante usando el cierre de referencia con deslizamiento adverso. El backtest original llena en la apertura de la siguiente vela; aquí se aproxima con el cierre de la señal más fricción, porque el MVP no mantiene una orden pendiente hasta la siguiente apertura.
2. **Detección de salidas:** cada sondeo REST revisa el último precio. SL/BE/tiempo/cierre manual se llenan con deslizamiento adverso; el TP límite se llena exactamente en su nivel. Es una aproximación a muestras de ~2 s: una mecha que cruce y vuelva entre dos sondeos puede no detectarse; no es un motor de libro de órdenes ni de ticks completo.
3. **Break-even:** se evalúa al cerrar una vela usando su máximo/mínimo y el snapshot de la operación, y afecta a los precios posteriores.
4. **Cierre por tiempo:** se comprueba al recibir un precio; vence por reloj desde el llenado. En paper el proceso sigue vigilando aunque el bot esté «detenido».
5. **Riesgo:** `qty = min(capital × riesgo% / distancia al stop, capital × apal × precio⁻¹)`; `apal` es tope y además endurece el filtro de distancia a liquidación del motor. `riesgoUsd = qty × riesgo_unitario_planificado`. No es apalancamiento efectivo forzado.
6. **Costes:** comisión porcentual en entrada y salida y ticks de deslizamiento son **supuestos provisionales**. No se modela funding, spread/order book, tiers de margen de mantenimiento, margen cruzado real, liquidación real, impuestos ni conversión de colateral.
7. **Motor:** `scan_signals` replica la lógica del baseline Python sobre el histórico disponible; asume posiciones planas al contabilizar OB usados. Si una señal cruda aparece con una posición abierta o el bot detenido, no se persigue después. No se ha demostrado paridad tick a tick con TradingView/Pine.

Por todo esto es un **laboratorio paper**, no un simulador de ejecución de producción ni una promesa de rentabilidad. El motor paper no tiene modo live; las ejecuciones reales son adaptadores separados descritos arriba y requieren confirmación explícita.

## Datos, persistencia y seguridad

- Bases de datos: `app/var/smc_control.sqlite3` (cuentas, sesiones y espacio del administrador original) y `app/var/workspaces/u-XXXXXXXX.sqlite3` para cada usuario adicional. Para respaldar, detén el backend y copia la carpeta `app/var` completa, incluida `workspaces/`; contiene posiciones abiertas, hashes de contraseña y credenciales cifradas. No compartas `var` ni la subas a Git.
- El backend escucha en `127.0.0.1:8765`. No hay CORS abierto ni carga de scripts externos. CSP restringe todo a mismo origen. La API exige sesión y las mutaciones llevan token CSRF.
- Las contraseñas de acceso son solo para este panel; no deben ser las de ningún exchange. El frontend no guarda la contraseña ni las API keys; las credenciales de exchange se introducen en sus paneles y se cifran en el backend.
- **Recuperación:** un administrador puede restablecer la clave de otro usuario desde **Administración de usuarios**; la persona deberá cambiarla al entrar. No hay recuperación por email. Si se olvida la clave del único administrador, define `DESDIBOT_ADMIN_PASSWORD` al arrancar (en Railway, como variable del servicio) para sincronizarla; no hace falta borrar la base. Cambiar o restablecer la clave no elimina configuración, historial ni credenciales de exchange.
- Para **acceso fuera de casa** sigue [la guía de acceso remoto privado](docs/ACCESO_REMOTO.md). La aplicación está preparada (HTTPS detrás de proxy, cookies Secure si detecta `https`, diseño móvil), pero la conexión remota no se ha activado en esta máquina porque Tailscale requiere instalar e iniciar sesión en tus dispositivos.
- **Cuenta real:** sigue [la guía de cuenta real, depósitos y retiros](docs/CUENTA_REAL_Y_FONDOS.md). La v0.3.0 permite conectar la cuenta para **consultar saldo y posiciones**, con credenciales cifradas DPAPI y sin métodos de órdenes. El modo de ejecución Real sigue bloqueado mientras no exista un adaptador probado en testnet y el modelo de riesgo de futuros. DesDiBot nunca debe ser el medio para depositar o retirar: eso se hace en Binance.

## Pruebas ejecutadas

```powershell
.\.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider tests
# 90 passed
```

Cubren: validación de los 40 parámetros y límites de apalancamiento; sizing por riesgo; comisión/deslizamiento; SL/TP/BE/tiempo; snapshot de config frente a edición en caliente; persistencia de posición y enabled tras reiniciar; reset protegido; autorización, CSRF, login/logout, límites; bloqueo de mercado mientras opera.

Cubren además: ojo de contraseña cambia `type=password/text` y `aria-pressed`; gráfico real de futuros con velas/EMA/volumen; activación independiente de Bollinger, RSI y MACD con valores; dibujo de tendencia, horizontal, zona, Fibonacci y medición persistidos en `localStorage`; deshacer y limpieza confirmada; cambio de temporalidad/símbolo; modal de modos con cuatro bloqueos y rechazo del backend. Verificación manual automatizada con Edge 159/Playwright en **v0.4.0**: alternar tema en acceso y panel cambia `data-theme`, favicon, logotipo visible, `theme-color`, gráfico (incluidos RSI/MACD y dibujos) y persiste tras recargar; los 8 indicadores y 3 dibujos permanecieron al alternar claro→oscuro; capturas en escritorio 1440 px y móvil 390 px sin overflow horizontal ni errores de consola. Capturas vigentes en [`docs/screenshots/`](docs/screenshots/).

**v0.14.0 (multiusuario):** 86 pruebas backend verdes, incluidas 8 nuevas de autenticación con usuario, migración del `admin` existente, creación con clave temporal, cambio obligatorio, roles, revocación de sesiones, restablecimiento, límite de intentos, aislamiento de configuración y logs, y recuperación de dos espacios tras reiniciar. Verificación real en Edge sin cabeza sobre una base temporal: primer acceso, crear `ana.trader` desde la UI, restablecer clave, desactivar/reactivar, cambiar rol y volver a usuario, logout con usuario recordado, cambio obligatorio (incluido rechazo de contraseña actual incorrecta y bloqueo `403` de `/api/state`), cuenta sin privilegios de administrador, y móvil a 390 px en oscuro y claro sin overflow horizontal. La prueba de navegador usa `bypass_csp` solo para que Playwright pueda evaluar esperas; la aplicación mantiene su CSP y no usa `unsafe-eval`.

**v0.14.1 (logo y cuenta):** 86 pruebas backend verdes y verificación Edge adicional: los tres logos (acceso, lateral escritorio y cabecera móvil) recargan de verdad la página; los de la app conservan el hash `#config` y la vista Parámetros; la tarjeta lateral muestra avatar, `admin` y **Administración de usuarios** sin el separador antiguo; el diálogo abre con el texto nuevo; el menú móvil muestra **Administración de usuarios**; 1366×768 sin desbordar el lateral y 390 px sin overflow horizontal. Sin errores de página ni de consola.

**v0.14.2 (acceso móvil):** 86 pruebas backend verdes; verificación Edge móvil real a 390×844 (DSF 2, touch): wordmark visible y cargado, gráfico decorativo y 22 animaciones activas al primer acceso; el `stroke-dashoffset` de la línea y la opacidad de las barras cambian con el tiempo; login diario oscuro/claro cabe en el viewport (botón a y=744, card bottom 821, `scrollWidth=390`) y conserva ambos logos recargables. `prefers-reduced-motion: reduce` deja 0 animaciones `auth*`, línea sólida y sin brillo en el botón; 360×780 sin overflow; escritorio 1440×950 mantiene `.auth-motion` oculto, features visibles y H1 de 70 px. Sin errores de página ni consola.

**v0.14.3 (colores del menú):** 86 pruebas backend verdes y E2E Edge en escritorio 1440×950 (oscuro/claro) y móvil 390×844. Las cuatro filas de cuenta tienen `strong` y pill del mismo color (OKX Demo cian, OKX Real rojo, Binance Testnet oro, Binance Real rojo); los contrastes de etiqueta medidos son 12,66 / 9,10 / 12,22 / 9,10 en oscuro y 5,71 / 6,28 / 6,83 / 6,28 en claro, todos ≥ 4,5. La pill de OKX Demo dice DEMO y la palabra FICTICIO ya no aparece en el menú; hover de Binance Real y móvil sin overflow (390) ni errores de página/consola.

**v0.14.4 (estabilidad y responsive):** 86 pruebas backend verdes. Auditoría Edge con backend temporal: las seis vistas esperan >2,9 s de SSE sin errores de consola (antes fallaban tres); las tarjetas del Resumen no se recrean (`0` mutaciones de hijos), conservan foco y un marcador JS durante 5,5 s, y el DOM paper oculto baja de 245 a 5 mutaciones en ese lapso. El menú cabe en viewport a 360×780 (x=38..348), 390×844, 414×896, 700×900 y 844×390; en horizontal su altura visible es 292 px con `scrollHeight=463` y la última fila sigue accesible. 1440, 1024, 768, 390 y 360 sin overflow horizontal en las seis vistas; sin errores de página/HTTP; `prefers-reduced-motion` deja 0 animaciones tras asentar. Animaciones vivas del Resumen verificadas: 38 volúmenes, 38 velas, pulso, barrido, línea y escaneo.

**v0.14.5 (retiro del paper clásico):** 86 pruebas backend verdes, `node --check` correcto, 524 IDs HTML sin duplicados y ninguna referencia de JavaScript a nodos retirados. Verificación Edge con backend temporal: las seis vistas cargan sin errores de página/HTTP; 0 nodos del antiguo paper en el DOM; sin `Iniciar bot`, `Cerrar todo`, `Reiniciar cuenta paper`, selector de modo ni tarjeta `CUENTA PAPER`; `Actividad` conserva `Historial paper (archivo)` y su estado vacío; `askConfirm` sigue devolviendo `{confirmed:true}`; el Resumen mantiene sus 92 animaciones vivas y a 360 px sin overflow. El motor/rutas paper permanecen en el backend.

**v0.14.6 (logo vuelve al inicio):** 86 pruebas backend verdes; `node --check` OK. Verificación Edge: en escritorio y móvil, pulsar el logo estando en otra vista lleva a **Resumen**, actualiza `location.hash` a `#dashboard`, hace scroll al inicio y refresca estado/datos sin recargar la página ni perder la sesión; los dos logos de la app comparten el comportamiento y el del acceso mantiene la recarga. Sin errores de página/HTTP.

**v0.14.7 (arranque e iconos):** 86 pruebas backend verdes; `node --check` OK. Verificación Edge móvil 390×844 con la respuesta de `/api/auth/status` retrasada 1,4 s: a los 180 ms solo se ve la pantalla de arranque; ni el login ni el panel están visibles. Con sesión, al resolver aparece el panel (login oculto); sin sesión, aparece el login (panel oculto). En escritorio las seis secciones muestran iconos de 19 px (4 SVG) y de 18 px para las dos marcas; en móvil las seis son de 15 px, con máscaras OKX/Binance activas y el logo OKX en color mint cuando la sección está activa. Con `prefers-reduced-motion`, la barra de arranque no anima. Sin errores de página/HTTP.

**v0.15.0 (español e inglés):** **87 pruebas backend verdes**; `node --check` OK en app.js, sw.js, i18n.js, locale-init.js e i18n-en.js. Verificación Edge: contexto `es-ES` sin preferencia se queda en `/`; `en-US` nuevo redirige a `/en` y muestra login/panel en inglés; tras elegir ES en un dispositivo `en-US` y recargar permanece en `/`. El botón de acceso y el de la app cambian el idioma y la ruta; al cambiar desde `#testnet` se conserva la vista. `/en` y `/en/` responden 200; el HTML, JS, CSS y SW v43 se sirven con los assets i18n. Recorridas las seis vistas en inglés no quedan etiquetas visibles con acentos españoles; los parámetros traducidos salen del esquema real. En anchos 390 y 360 px (español e inglés) no hay desborde horizontal y los botones tema/idioma quedan dentro de la barra. Sin errores de página/consola.

**v0.15.1 (pestañas y parámetros en móvil):** **87 pruebas backend verdes**; `node --check` OK. Verificación Edge móvil: OKX y Binance muestran dos botones `.venue-tab` con borde de 1 px, radio de 12 px y 8 px de separación; el contenedor ya no tiene borde, fondo ni sombra; ambos alternan `aria-selected` y su panel activo. Los siete grupos de Parámetros inician con `open=false`; el primero y el segundo se abren individualmente al pulsarlos, los demás siguen cerrados y al recargar vuelven todos a cerrado. A 390 y 360 px en español e inglés: `scrollWidth==innerWidth`, sin recorte interno en los botones y el panel desbordado no aparece. Sin errores de página/consola.

**v0.15.2 (incidente OKX Demo):** **89 pruebas backend verdes**. Se añadieron dos regresiones: un corto en modo neto sigue armado y gestionado sin `position_mismatch`, y un desajuste real solo genera un evento `okx.blocked` aunque el monitor se repita; al ejecutarse el OCO, el trade usa el precio medio y la hora reales del historial de OKX. La verificación de producción se hizo por lecturas de Railway SQLite y API de OKX: el cierre real fue −548,80 USDT y el estimado antiguo −407,33. No se enviaron órdenes.

**v0.16.0 (estudio de gráfico y visor móvil):** **90 pruebas backend verdes**; `node --check` OK en app, chart, sw e i18n inglés. Prueba móvil real con Edge/Playwright a 390×844 y backend temporal aislado: el visor abrió dentro de la misma página (sin popup), mostró la captura 1200×720 al 175 % con el botón de cerrar de 48×48 px dentro del viewport, amplió a 200 %, ajustó al 100 %, cerró con × y con Escape, y liberó el bloqueo de scroll. El menú marcó OKX Demo con `aria-current=true` y ✓, y al elegir OKX Real pasó la marca a esa fila. Canal/Rayo/Vertical/Riesgo-Beneficio se dibujaron y persistieron, Deshacer/Rehacer recuperó el conteo y pantalla completa quedó en [0,0,390,844] sin desborde. EMA 200, Keltner, Estocástico y ATR calcularon valores y crearon sus capas/paneles; el marcador histórico apareció en la vela de entrada y el overlay de posición abierta siguió mostrando banner, dos zonas y tres etiquetas. Se probó también la ruta `/en` con controles traducidos y sin errores JavaScript. Las capturas 66–68 usan un backend local aislado y datos ficticios, no órdenes reales.

**v0.16.1 (resaltado único del menú):** **90 pruebas backend verdes**; el test estático exige `.pm-home { margin-bottom:6px; }` sin fondo ni borde permanentes y la neutralización de `:hover` táctil fuera de `.active`. En Chrome real sobre Railway, estando en OKX Demo, se verificó que «Resumen» y las demás filas inactivas conservan fondo y borde transparentes, sin la marca ✓, mientras OKX Demo es la única fila con `aria-current=true`, fondo acentuado y ✓. No se tocaron límites, credenciales, posiciones ni operaciones.

## Limitaciones y siguiente iteración

- **Ya:** PWA multiusuario con espacios aislados, panel, persistencia y los ejecutores separados de OKX/Binance descritos arriba. El motor paper clásico permanece en el backend, pero sus controles fueron retirados de la interfaz en v0.14.5; **Actividad** conserva su archivo de solo lectura. Las pruebas no conectaron credenciales reales ni enviaron órdenes.
- **Pendiente para acceso remoto real:** Tailscale en PC y móvil, iniciar sesión y ejecutar `scripts/tailscale_serve.ps1`; opcionalmente inicio automático con Windows.
- **Pendiente para fidelidad:** validar señales contra TradingView, comparar con el backtest, muestrear ticks/OHLC más fieles, incorporar modelo realista de futuros (funding, mark price, mantenimiento/cross, límites de contrato), pruebas de costes y robustez.
- **Pendiente de producto:** auto-registro público, recuperación por email, facturación/cuotas, notificaciones push, inicio automático y orquestación multi-instancia. El multiusuario v0.14.0 es una base de espacios aislados en una sola instancia, no un SaaS terminado; los ejecutores reales siguen requiriendo confirmación explícita y sus propios límites.
- **Límite diario OKX:** el límite configurado es una compuerta sobre el PnL ya realizado antes de nuevas entradas, no un tope del riesgo de cada operación. Una primera operación del día puede arriesgar/variar más que ese límite; el sizing, la comisión y el deslizamiento determinan la pérdida. No confundir el límite diario con el riesgo por trade.
- **Conexión real v0.3.0:** no se ha probado con una API key válida del usuario; el flujo se verificó con cliente simulado y el cliente HMAC solo puede validarse realmente cuando el usuario cree e introduzca su clave. El guardado falla cerrado si Binance rechaza. Si Binance exige habilitar Futuros para consultar la cuenta, la clave tendrá esa capacidad en el exchange aunque DesDiBot no llame a órdenes; el usuario debe decidirlo informado. No activar Retiros.
- **Tema v0.4.0:** preferencia local del navegador; no se sincroniza entre dispositivos ni cambia la sesión, el bot o el modo de cuenta. La primera visita en un navegador nuevo inicia en oscuro. Los SVG de dibujos usan colores de la paleta activa; los dibujos guardados no se pierden al cambiar de tema. Las capturas 09–19 se conservan como historial de versiones previas.
- **Testnet v0.5.0:** probado con exchange simulado (20 pruebas nuevas entre servicio/API y adaptador y recorrido completo en Edge; total 48). Aún no se ha probado con una API key válida de Binance Futures Testnet ni se ha enviado orden alguna. El break-even automático no está soportado: desactiva `usarBE` en Parámetros antes de armar. El PnL/R del historial local es bruto estimado con la comisión configurada y no incluye funding; el saldo y posiciones del exchange son la referencia autoritativa. No usar credenciales reales en la vista Testnet. Detalles y checklist en [docs/TESTNET.md](docs/TESTNET.md).
