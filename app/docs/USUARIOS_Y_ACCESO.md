# Usuarios y acceso en DesDiBot

## Qué cambió

- El acceso pide **Usuario + Contraseña**. Ya no basta con una contraseña global.
- La primera cuenta es **administradora**. El acceso de un solo usuario de v0.13.x se migra automáticamente al administrador `admin`, con su misma contraseña, configuración, historial y credenciales.
- Cada usuario tiene **su propio espacio aislado**: otra base SQLite, otra configuración, otros bots, otro paper, otros trades, otros logs y otras credenciales cifradas. No comparte posiciones ni estrategia con los demás.

## Primer arranque

1. Abre `http://127.0.0.1:8765`.
2. En una instalación nueva verás **Crea la cuenta administradora**. Elige usuario (por ejemplo `admin`) y una contraseña de al menos 8 caracteres con letras y números. No se guarda en claro: solo su hash `scrypt`.
3. Entra con usuario y contraseña. El navegador recuerda únicamente el último nombre de usuario para facilitar el siguiente acceso; nunca recuerda la contraseña.

**Si vienes de la versión anterior:** tu usuario actual es `admin`. Escribe `admin` en *Usuario* y tu contraseña de siempre. Si ya tenías una sesión abierta, sigue activa; al cerrarla, el siguiente ingreso pedirá también el usuario. No se borra ni se reinicia nada.

## Crear y administrar usuarios

Solo un usuario con rol **administrador** ve la sección de usuarios:

1. Pulsa la tarjeta de tu cuenta en el lateral (**Administración de usuarios**, bajo tu nombre) o abre el menú superior **Panel y cuentas → Administración de usuarios**.
2. Despliega **＋ Crear usuario**, elige nombre de usuario, rol y contraseña temporal; pulsa **Crear usuario**.
3. La cuenta nueva recibe su propio espacio. Al iniciar sesión con la contraseña temporal, el backend bloquea el resto del panel y muestra **Un último paso** para que elija una contraseña nueva. Hasta cambiarla no puede consultar estado, operar ni administrar.

### Reglas

- **Usuario:** 3 a 32 caracteres; empieza y termina con letra o número; admite punto, guion y guion bajo. Se guarda en minúsculas y no distingue mayúsculas al entrar (`Ana.Trader` → `ana.trader`).
- **Contraseña:** 8 a 128 caracteres, al menos una letra y un número. La nueva debe ser distinta de la temporal/actual. La contraseña temporal solo permite iniciar el primer acceso: al entrar se debe elegir una definitiva diferente y la temporal deja de funcionar.
- **Roles:** `Usuario` usa su espacio; `Administrador` puede crear cuentas, cambiar roles, restablecer claves y activar/desactivar. El administrador no puede quitarse su propio rol ni desactivarse; siempre debe quedar al menos un administrador activo.
- **Restablecer clave:** en la fila del usuario pulsa **Restablecer clave**, escribe dos veces una temporal y guarda. Todas sus sesiones se cierran y deberá cambiarla al volver a entrar. No se puede ver la contraseña existente.
- **Desactivar / Activar:** desactivar cierra sus sesiones y le impide entrar. Sus datos se conservan. La cuenta no se elimina desde la interfaz.
- **Mi cuenta:** cualquier persona puede cambiar su propia contraseña. Se exige la actual; las demás sesiones de esa persona se cierran y la sesión en uso continúa activa.
- **Logo de inicio (v0.14.6):** pulsar el logotipo DesDiBot en el lateral de escritorio o en la cabecera móvil vuelve al **Resumen** (`#dashboard`), restablece el desplazamiento arriba y refresca el estado sin recargar la página. En la pantalla de acceso, el logo recarga el login. En el lateral, la cuenta se presenta como tarjeta con avatar, usuario y subtítulo; en móvil la entrada está en el menú superior.
- **Idioma español / inglés (v0.15.0):** el botón **EN/ES** está junto al tema en el acceso y en la barra superior. El inglés se sirve en `/en` (y `/en/`) y el español en `/`; al cambiar se conservan sesión, tema y vista/hash. Sin preferencia guardada, un dispositivo con idioma `es-*` abre español y uno en inglés (u otro idioma no español) abre `/en`. La elección manual se recuerda en `localStorage` y en la cookie `desdibot_lang`.
- **Comprobación de sesión al abrir (v0.14.7):** la PWA muestra primero una pantalla de arranque con la marca y «Comprobando sesión…»; el login o el panel solo aparecen cuando `/api/auth/status` responde. Evita que en móvil se vea el login durante uno o dos segundos antes de entrar a la sesión ya autenticada. La barra de progreso queda estática si el sistema pide movimiento reducido.
- **Acceso móvil (v0.14.2):** en pantallas de hasta 900 px el login muestra el wordmark DesDiBot, el lema de la marca, una rejilla técnica, halos y un gráfico de mercado decorativo animado sobre el que se lee «Multicuenta · Paper · Demo · Testnet · Real». El formulario diario cabe en 390×844 y funciona en tema oscuro y claro; con `prefers-reduced-motion` el gráfico y los brillos quedan estáticos. Es decoración de marca: no muestra precios reales ni afecta al login.

## Aislamiento y operación

- La base principal `app/var/smc_control.sqlite3` contiene usuarios/sesiones y el espacio del administrador original (`id` 1).
- Los usuarios adicionales usan `app/var/workspaces/u-00000002.sqlite3`, `u-00000003.sqlite3`, etc. Cada archivo tiene su propia configuración versionada, cuenta paper, posición, trades, logs, credenciales de OKX/Binance/Testnet, posiciones, historial y capturas.
- El backend decide el espacio desde la cookie de sesión firmada y no acepta un identificador de usuario desde el cliente. Las rutas de administración verifican el rol en cada petición y las mutaciones exigen CSRF.
- Al iniciar el backend se cargan todos los espacios registrados, aunque su dueño no tenga sesión abierta. Los bots y posiciones siguen su ciclo habitual.
- **Desactivar no detiene el bot ni cierra posiciones.** Se hace adrede: una posición con protección no debe quedar abandonada. Si necesitas retirar a alguien que opera, primero detén/cierra desde su cuenta o coordina esa operación; desactivar solo corta el acceso.
- En un navegador compartido, los dibujos e indicadores del gráfico (`localStorage`) se separan por usuario. El tema claro/oscuro y el último usuario recordado son preferencias del navegador, no secretos.

## Seguridad

- Contraseñas con hash `scrypt` y sal aleatoria; nunca se devuelven al frontend ni se guardan en logs o `localStorage`.
- Sesiones con token aleatorio en cookie `HttpOnly`, `SameSite=Strict`; `Secure` cuando hay HTTPS. CSRF por sesión.
- Límite de intentos en memoria: hasta 5 fallos por usuario y 20 por IP en 60 segundos. El mensaje de error es genérico y no revela si acertó el usuario.
- El primer acceso local solo se permite desde loopback/testclient. En la nube el administrador nace desde `DESDIBOT_ADMIN_PASSWORD`.
- No hay registro público ni recuperación por email. Un administrador restablece la contraseña de otro desde **Administración de usuarios**; la persona deberá cambiarla al entrar.
- **Contraseña persistente (v0.30.1):** cambiar la contraseña desde el panel sí la conserva en reinicios y despliegues. `DESDIBOT_ADMIN_PASSWORD` solo crea la cuenta `admin` si todavía no existe. Si ya existe, esa variable por sí sola no modifica su contraseña.
- **Recuperar admin:** define una contraseña temporal nueva (mínimo 8, letras y números) en `DESDIBOT_ADMIN_PASSWORD` y un token único que no se haya usado en `DESDIBOT_ADMIN_PASSWORD_RESET` (por ejemplo un UUID). Guardar las variables en Railway reinicia el servicio y aplica la recuperación una sola vez: revoca las sesiones de admin y obliga a cambiarla al entrar. El siguiente arranque con el mismo token no vuelve a cambiar la contraseña. Para otra recuperación utiliza un token distinto.
- **No se puede leer la contraseña anterior:** solo se guarda su hash scrypt. Si se olvidó la definitiva de una cuenta, hay que restablecerla con el procedimiento anterior (admin) o desde Administración de usuarios (invitados).
- El cifrado de credenciales de exchange sigue siendo DPAPI en Windows o Fernet con `DESDIBOT_VAULT_KEY` en la nube. Las credenciales de cada usuario viven cifradas en su propio archivo.

## Respaldo y alcance

Detén el backend y copia **toda** la carpeta `app/var`, incluida `workspaces/`. No subas `var` a Git ni compartas sus archivos: contienen hashes de contraseña y credenciales cifradas. No borres ni reemplaces la base principal para “resetear” una contraseña; usa el restablecimiento desde el panel o la variable de entorno.

Esta versión es una base multiusuario para una sola instancia de DesDiBot. No es todavía un SaaS público: faltan auto-registro, verificación de correo, recuperación por email, facturación, cuotas, aislamiento de procesos y orquestación para muchos clientes. Cada espacio activo conserva feed y servicios propios; para escalar habría que medir y separar recursos. El administrador de la instalación controla el servidor y los archivos aunque la API no le muestre datos ajenos.

## Comprobación ejecutada

- Suite backend: **86 passed**; 8 pruebas nuevas en `tests/test_multiuser.py` cubren usuario/contraseña, migración, clave temporal obligatoria, roles, revocación de sesiones, restablecimiento, último administrador, límite de intentos, aislamiento y reinicio con dos espacios.
- Navegador Edge real automatizado sobre base temporal: crear administrador, crear `ana.trader`, restablecer su clave, desactivar/reactivar, cambiar rol y volver a usuario, logout/login con usuario recordado, primer acceso con cambio obligatorio, bloqueo del backend, rechazo de cuenta sin privilegios admin y móvil a 390 px en oscuro/claro sin overflow horizontal ni errores JavaScript. Las llamadas HTTP deliberadamente rechazadas (400/403) son las únicas respuestas de error registradas por el navegador.
- Capturas: `docs/screenshots/40` a `47`.
