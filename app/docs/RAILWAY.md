# Desplegar DesDiBot en Railway (procedimiento preparado, aún sin publicar)

> Estado actual: los archivos de despliegue están listos y probados localmente, pero **el servicio todavía no se ha creado ni desplegado en Railway**.

## Qué incluye el repositorio

- `railway.json` en la raíz: build con Nixpacks (`pip install -r app/requirements.txt`), arranque `cd app && python -B run.py --host 0.0.0.0 --no-browser`, healthcheck `/api/health`, reinicio en fallo y **numReplicas: 1**.
- `.python-version`: Python 3.12.
- `run.py`: en local sigue usando `127.0.0.1:8765`. En Railway usa el `PORT` inyectado por la plataforma y escucha en `0.0.0.0` (sin abrir navegador). Si hay proxy, confía cabeceras reenviadas para HTTPS.
- `vault.py`: cifrado portable Fernet con `DESDIBOT_VAULT_KEY`. En Windows local sin esa variable sigue usando DPAPI y puede leer filas antiguas. En Linux/nube exige la variable para guardar/leer credenciales.
- SQLite: usa `SMC_DATA_DIR` o `RAILWAY_VOLUME_MOUNT_PATH`; en su defecto `app/var`. En Railway hay que montar un Volume persistente.

## Antes de publicar: crear el servicio (cuando el usuario lo autorice)

1. En Railway crear un proyecto/servicio desde el repositorio GitHub `SuperDuty25/TradingView`, rama `main`.
2. **Root Directory:** dejar la raíz del repositorio. `railway.json` ya ejecuta la app desde `app/`.
3. Añadir un **Volume** persistente y montarlo en `/data`.
4. Variables del servicio (Railway → Variables):
   - `DESDIBOT_VAULT_KEY`: clave Fernet de 32 bytes codificada en urlsafe base64. Generar en la PC local:
     ```powershell
     .\.venv\Scripts\python.exe -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
     ```
     Pegarla en Railway como variable/secret. **No escribirla en GitHub ni en Capturas.**
   - `DESDIBOT_ADMIN_PASSWORD`: contraseña inicial fuerte de al menos 10 caracteres con letras y números. En el primer arranque crea el usuario `admin`; se guarda solo el hash scrypt y la variable se retira del entorno del proceso. Se puede borrar de Railway después de confirmar el acceso.
   - `SMC_DATA_DIR=/data` (opcional si el Volume expone `RAILWAY_VOLUME_MOUNT_PATH`; es más explícito).
   - `DESDIBOT_HOST=0.0.0.0` (opcional; el comando de inicio ya lo fija).
   - No configurar `PORT` manualmente: Railway lo inyecta.
5. Dejar **una sola réplica**. El `railway.json` ya fija `numReplicas: 1`; no escalar mientras el bot esté armado. Varias réplicas podrían duplicar órdenes Demo.
6. Generar el dominio público HTTPS de Railway y abrirlo. El primer acceso será con usuario `admin` y la contraseña de `DESDIBOT_ADMIN_PASSWORD`.

## Después del despliegue

- Revisar `https://<dominio>/api/health`. Debe responder `ok: true`, `version` actual y:
  - `"vault": "fernet_env"`
  - `"persistent_volume": true`
  - `"cloud_ready": true`
- Iniciar sesión. La base nueva en `/data/smc_control.sqlite3` se cifra/guarda en el volumen.
- **No subir `app/var/` local**: contiene sesiones y credenciales DPAPI atadas a esta PC. En Railway hay que conectar de nuevo las APIs deseadas.
- Las credenciales de OKX/Binance quedan cifradas con Fernet en SQLite. La clave maestra vive solo en variables de Railway. Si se pierde o cambia `DESDIBOT_VAULT_KEY`, las credenciales guardadas no se pueden descifrar y hay que reconectarlas.
- Desde v0.10.0 existe la pestaña separada OKX Real para ejecución con dinero real tras confirmación explícita. La cuenta real OKX se consulta en solo lectura en Parámetros, pero OKX Real usa credenciales propias de trading. Desde v0.13.0 existe también Binance USDⓈ-M Cuenta Real con ejecutor propio, confirmación explícita y credenciales aisladas; la consulta de solo lectura sigue siendo opcional. No actives cuentas reales en una instancia sin supervisión.

## Límites y comprobaciones importantes

- **Memoria:** el backtester conserva en memoria un solo dataset a la vez. Railway necesita al menos ~512 MB de RAM recomendables; 1 GB es más cómodo para backtests de 1m.
- **Persistencia:** SQLite WAL vive en `/data`. Sin volume, cada redeploy pierde usuario, configuración, credenciales y trades.
- **Red saliente:** OKX Demo/Real puede limitar o bloquear solicitudes desde la IP de Railway. Las API keys con allowlist de IP doméstica pueden rechazar la nube. Comprobar la conexión desde la app; no asumir que funcionará solo porque funcione en la PC local.
- **Sleep de Railway:** si el servicio se duerme/no está siempre activo, el bot no escanea mientras esté dormido. Para operar continuamente el servicio debe permanecer activo.
- **Seguridad:** no usar `--host 0.0.0.0` en la PC sin HTTPS; no publicar variables en logs; no deshabilitar autenticación. Railway aporta HTTPS en su dominio. Si hay acceso público no confiable, considerar además IP allowlist de Railway.
- **Rollback:** un snapshot de volumen o redeploy anterior no revierte operaciones ya enviadas al exchange. Detener OKX BT antes de cambios.

## Comprobaciones locales realizadas (sin publicar)

- Pruebas unitarias del baúl Fernet (cifrado/descifrado, manipulación, falta de clave, compatibilidad DPAPI).
- Arranque con `PORT`, `DESDIBOT_VAULT_KEY` y `DESDIBOT_ADMIN_PASSWORD` en un directorio temporal.
- `/api/health` debe indicar backend de cifrado y volumen persistente.
- Build/worker no se ha desplegado en Railway todavía; falta la autorización final del usuario para commit/push y creación del servicio.