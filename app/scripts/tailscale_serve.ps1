# Publica DesDiBot SOLO dentro de tu tailnet privada. No usa Funnel.
$ErrorActionPreference = 'Stop'
$exe = Get-Command tailscale -ErrorAction SilentlyContinue
if (-not $exe) {
    Write-Host 'Tailscale no esta instalado o no esta en PATH.' -ForegroundColor Yellow
    Write-Host 'Instala Tailscale en Windows y en el movil, inicia sesion en la misma cuenta y vuelve a ejecutar este script.'
    Write-Host 'Guia: docs/ACCESO_REMOTO.md'
    exit 1
}
Write-Host 'Comprobando estado de Tailscale...'
& tailscale status
if ($LASTEXITCODE -ne 0) { throw 'Tailscale no esta conectado. Inicia sesion primero.' }
Write-Host 'Configurando proxy HTTPS privado hacia 127.0.0.1:8765...'
& tailscale serve --bg http://127.0.0.1:8765
if ($LASTEXITCODE -ne 0) { throw 'No se pudo configurar tailscale serve.' }
Write-Host '--- Estado ---' -ForegroundColor Cyan
& tailscale serve status
Write-Host 'Usa la URL https://...ts.net que aparece arriba desde tu movil, con Tailscale activo. Para retirarla: tailscale serve reset'
