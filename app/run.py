"""Arranca DesDiBot localmente o en un contenedor (Railway) usando PORT/HOST del entorno."""
from __future__ import annotations

import argparse
import os
import threading
import time
import webbrowser

import uvicorn


def _is_cloud() -> bool:
    return any(os.environ.get(k) for k in ("RAILWAY_ENVIRONMENT", "RAILWAY_ENVIRONMENT_ID", "RAILWAY_PROJECT_ID", "DESDIBOT_CLOUD"))


def _default_host() -> str:
    return os.environ.get("DESDIBOT_HOST") or ("0.0.0.0" if _is_cloud() or os.environ.get("PORT") else "127.0.0.1")


def _default_port() -> int:
    try: return int(os.environ.get("PORT") or 8765)
    except ValueError: return 8765


def main() -> None:
    parser = argparse.ArgumentParser(description="DesDiBot · panel local o desplegado en la nube")
    parser.add_argument("--host", default=_default_host(), help="Interfaz de escucha. En local el valor seguro es 127.0.0.1; Railway usa 0.0.0.0.")
    parser.add_argument("--port", type=int, default=_default_port())
    parser.add_argument("--no-browser", action="store_true", help="No abrir el navegador automáticamente.")
    parser.add_argument("--log-level", default="info", choices=["critical", "error", "warning", "info"])
    args = parser.parse_args()
    cloud = _is_cloud()
    if args.host not in ("127.0.0.1", "localhost", "::1"):
        print("AVISO: el backend escucha en una interfaz de red. Debe estar detrás de HTTPS y autenticación; en Railway no uses una réplica múltiple.", flush=True)
    url = f"http://127.0.0.1:{args.port}"
    if not args.no_browser and not cloud and os.environ.get("SMC_NO_BROWSER") != "1":
        def open_later() -> None:
            time.sleep(1.4)
            webbrowser.open(url)
        threading.Thread(target=open_later, daemon=True).start()
    print(f"DesDiBot (DEMO / PAPER) -> {url}" if not cloud else f"DesDiBot nube -> puerto {args.port} (una replica, HTTPS en el proxy)", flush=True)
    if not cloud: print("Mantén esta ventana abierta. Para detener el backend pulsa Ctrl+C.", flush=True)
    kwargs = {"proxy_headers": True}
    if cloud: kwargs["forwarded_allow_ips"] = os.environ.get("FORWARDED_ALLOW_IPS", "*")
    uvicorn.run("smcdesk.main:app", host=args.host, port=args.port, log_level=args.log_level, access_log=False, **kwargs)


if __name__ == "__main__":
    main()