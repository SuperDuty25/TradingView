# Desplegar DesDiBot en Railway

> Estado actual: el servicio **desdibot** está desplegado en Railway desde la rama `main` del repositorio y responde en `https://desdibot-production.up.railway.app` con volume persistente y cifrado Fernet. La versión desplegada se comprueba en `/api/health`.

## Qué incluye el repositorio

- `railway.json` en la raíz: build con Nixpacks (`pip install -r app/requirements.txt`), arranque `cd app && python -B run.py --host 0.0.0.0 --no-browser`, healthcheck `/api/health`, reinicio en fallo y **numReplicas: 1**.
- `.python-version`: Python 3.12.
- `run.py`: en local sigue usando `127.0.0.1:8765`. En Railway usa el `PORT` inyectado por la plataforma y escucha en `0.0.0.0` (sin abrir navegador). Si hay proxy, confía cabeceras reenviadas para HTTPS.
- `vault.py`: cifrado portable Fernet con `DESDIBOT_VAULT_KEY`. En Windows local sin esa variable sigue usando DPAPI y puede leer filas antiguas. En Linux/nube exige la variable para guardar/leer credenciales.
- SQLite: usa `SMC_DATA_DIR` o `RAILWAY_VOLUME_MOUNT_PATH`; en su defecto `app/var`. En Railway hay que montar un Volume persistente.

## Configuración del servicio

1. En Railway crear un proyecto/servicio desde el repositorio GitHub `SuperDuty25/TradingView`, rama `main`.
2. **Root Directory:** dejar la raíz del repositorio. `railway.json` ya ejecuta la app desde `app/`.
3. Añadir un **Volume** persistente y montarlo en `/data`.
4. Variables del servicio (Railway → Variables):
   - `DESDIBOT_VAULT_KEY`: clave Fernet de 32 bytes codificada en urlsafe base64. Generar en la PC local:
     ```powershell
     .\.venv\Scripts\python.exe -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
     ```
     Pegarla en Railway como variable/secret. **No escribirla en GitHub ni en Capturas.**
   - `DESDIBOT_ADMIN_PASSWORD`: contraseña inicial fuerte para la cuenta `admin` (mínimo 8 caracteres, letras y números). En el primer arranque crea `admin` si falta; después ya no sobrescribe la contraseña que se cambie desde el panel. Railway la vuelve a inyectar en cada arranque, pero el arranque la descarta si no se está ejecutando una recuperación explícita. Para recuperar admin: escribe una temporal nueva en esta variable y un token único en `DESDIBOT_ADMIN_PASSWORD_RESET`; se aplica una sola vez, obliga a cambiarla al entrar y el mismo token no se reutiliza. Solo aplica a `admin`: los demás usuarios se crean y restablecen desde el panel.
   - `SMC_DATA_DIR=/data` (opcional si el Volume expone `RAILWAY_VOLUME_MOUNT_PATH`; es más explícito).
   - `DESDIBOT_HOST=0.0.0.0` (opcional; el comando de inicio ya lo fija).
   - No configurar `PORT` manualmente: Railway lo inyecta.
5. Dejar **una sola réplica**. El `railway.json` ya fija `numReplicas: 1`; no escalar mientras el bot esté armado. Varias réplicas podrían duplicar órdenes Demo.
6. Abrir el dominio público HTTPS de Railway. En la primera puesta en marcha el acceso del administrador es con usuario `admin` y la contraseña de `DESDIBOT_ADMIN_PASSWORD`; si se cambia en el panel, ese cambio persiste. Desde **Administración de usuarios** (tarjeta de cuenta del lateral) puede crear las demás cuentas y asignarles una contraseña temporal.

## Después del despliegue

- Revisar `https://<dominio>/api/health`. Debe responder `ok: true`, `version` actual y:
  - `"vault": "fernet_env"`
  - `"persistent_volume": true`
  - `"cloud_ready": true`
- Iniciar sesión con usuario y contraseña. La base principal vive en `/data/smc_control.sqlite3`; los usuarios adicionales se guardan en `/data/workspaces/u-XXXXXXXX.sqlite3`. Todo el árbol `/data` debe estar respaldado.
- **No subir `app/var/` local**: contiene sesiones y credenciales DPAPI atadas a esta PC. En Railway hay que conectar de nuevo las APIs deseadas.
- Las credenciales de OKX/Binance quedan cifradas con Fernet en SQLite. La clave maestra vive solo en variables de Railway. Si se pierde o cambia `DESDIBOT_VAULT_KEY`, las credenciales guardadas no se pueden descifrar y hay que reconectarlas.
- Desde v0.10.0 existe la pestaña separada OKX Real para ejecución con dinero real tras confirmación explícita. La cuenta real OKX se consulta en solo lectura en Parámetros, pero OKX Real usa credenciales propias de trading. Desde v0.13.0 existe también Binance USDⓈ-M Cuenta Real con ejecutor propio, confirmación explícita y credenciales aisladas; la consulta de solo lectura sigue siendo opcional. No actives cuentas reales en una instancia sin supervisión.

## Límites y comprobaciones importantes

- **Memoria:** el backtester conserva en memoria un solo dataset a la vez. Railway necesita al menos ~512 MB de RAM recomendables; 1 GB es más cómodo para backtests de 1m.
- **Persistencia:** SQLite WAL vive en `/data` (principal + `workspaces/`). Sin volume, cada redeploy pierde usuarios, configuración, credenciales y trades. Desactivar un usuario no borra su archivo ni detiene sus bots o posiciones; para retirarlo con seguridad, coordina primero el cierre de su operación.
- **Multiusuario:** todos los workspaces activos corren en la misma réplica y cada uno mantiene su propio feed y servicios. Es adecuado para un grupo pequeño con `numReplicas: 1`; no agregues réplicas (duplicaría bots/órdenes) ni lo presentes como SaaS escalable sin separar recursos y revisar cuotas. Ver [USUARIOS_Y_ACCESO.md](USUARIOS_Y_ACCESO.md).
- **Red saliente:** OKX Demo/Real puede limitar o bloquear solicitudes desde la IP de Railway. Las API keys con allowlist de IP doméstica pueden rechazar la nube. Comprobar la conexión desde la app; no asumir que funcionará solo porque funcione en la PC local.
- **Sleep de Railway:** si el servicio se duerme/no está siempre activo, el bot no escanea mientras esté dormido. Para operar continuamente el servicio debe permanecer activo.
- **Seguridad:** no usar `--host 0.0.0.0` en la PC sin HTTPS; no publicar variables en logs; no deshabilitar autenticación. Railway aporta HTTPS en su dominio. Si hay acceso público no confiable, considerar además IP allowlist de Railway.
- **Rollback:** un snapshot de volumen o redeploy anterior no revierte operaciones ya enviadas al exchange. Detener OKX BT antes de cambios.

## Comprobaciones realizadas

- Pruebas unitarias del baúl Fernet (cifrado/descifrado, manipulación, falta de clave, compatibilidad DPAPI).
- Arranque con `PORT`, `DESDIBOT_VAULT_KEY` y `DESDIBOT_ADMIN_PASSWORD` en un directorio temporal. La recuperación de admin con `DESDIBOT_ADMIN_PASSWORD_RESET` se verifica en `tests/test_password_persistence.py`, incluido que el mismo token no se reaplique.
- `/api/health` debe indicar backend de cifrado y volumen persistente.
- El despliegue de Railway se verificó con `/api/health` (`version`, `vault: fernet_env`, `persistent_volume: true`, `cloud_ready: true`) y `/api/auth/status`; los cambios de `main` se publican en el servicio `desdibot`. Tras un cambio de versión, comprobar de nuevo `/api/health` y que el arranque no haya perdido el volume.
- La actualización v0.14.0 añade columnas a `users` de forma aditiva y crea `/data/workspaces/` para los usuarios nuevos; el administrador y sus credenciales existentes en el volume se conservan. No borres el volume ni reemplaces la base para “migrar”.
