# Acceso fuera de casa, privado y sin abrir puertos

**Estado:** preparado en la aplicación; pendiente de instalar/iniciar sesión en Tailscale. No se ha activado ninguna exposición pública.

El backend de DesDiBot escucha solo en `127.0.0.1:8765`. Para usar la PWA desde el móvil fuera de casa se recomienda **Tailscale Serve**, una red privada entre tus propios dispositivos con HTTPS. No uses Tailscale Funnel ni reenvíes el puerto 8765 en el router: este panel simulado no debe quedar abierto a todo Internet.

## Requisitos

1. La computadora donde corre DesDiBot debe estar encendida, despierta y conectada. Si se suspende, el bot deja de vigilar y el móvil no llega.
2. Instala [Tailscale para Windows](https://tailscale.com/download/windows) en la PC y la app de Tailscale en el teléfono. Inicia sesión con la misma cuenta en ambos. Documentación oficial: [Tailscale Serve](https://tailscale.com/docs/features/tailscale-serve).
3. **Antes de activar el acceso remoto**, abre `http://127.0.0.1:8765` en la PC y crea tu contraseña local. La contraseña de DesDiBot es independiente de tu cuenta Tailscale y de Binance.

## Pasos cuando ya tengas Tailscale iniciado

1. Arranca DesDiBot con `iniciar.bat` o `run.py`; deja la ventana abierta.
2. En la PC, PowerShell dentro de `app`:

   ```powershell
   .\scripts\tailscale_serve.ps1
   ```

   El script comprueba que `tailscale` existe y está conectado, ejecuta `tailscale serve --bg http://127.0.0.1:8765` y muestra el estado. Si pide habilitar HTTPS en tu tailnet, sigue el enlace de consentimiento de Tailscale. El comando también puede ejecutarse a mano.
3. Copia la URL `https://<nombre-de-tu-pc>.<tu-tailnet>.ts.net` que muestra `tailscale serve status`.
4. En el móvil, con la app Tailscale conectada, abre esa URL en Chrome/Safari. Inicia sesión con la contraseña que creaste en DesDiBot.
5. Instálala: en Android/Chrome, menú → **Instalar app** o **Añadir a pantalla de inicio**; en iPhone/Safari, Compartir → **Añadir a pantalla de inicio**. En Edge/Chrome de escritorio usa el icono de instalar de la barra de direcciones o el botón **Instalar como app** del panel.

La URL solo resuelve dentro de tu tailnet. La sesión del panel usa cookie `HttpOnly`, `SameSite=Strict`, token CSRF en mutaciones y se marca `Secure` cuando el proxy informa HTTPS. Nunca escribas la contraseña ni claves de exchange en capturas o chats.

## Comprobar y retirar

```powershell
tailscale status
tailscale serve status
# Retirar solo el proxy de DesDiBot; no cierra el backend local:
tailscale serve reset
```

Si el móvil no abre la URL: confirma que Tailscale está activo en ambos dispositivos, que la PC no está suspendida, que el backend sigue en `127.0.0.1:8765` en la PC y vuelve a ejecutar `tailscale serve status`. No cambies `--host` a `0.0.0.0` para “probarlo”: no hace falta y amplía la superficie de red.

## Si aún no hay cuenta o login

No se puede completar la conexión remota desde el agente sin iniciar sesión en tu identidad de Tailscale. La aplicación ya está lista para funcionar detrás de ese proxy cuando lo hagas. Como alternativa igualmente privada puede usarse otra VPN de confianza, pero Tailscale es la opción guiada aquí.
