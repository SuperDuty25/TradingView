"""Arranca DesDiBot en el equipo local y abre el panel en el navegador."""
from __future__ import annotations

import argparse
import os
import threading
import time
import webbrowser

import uvicorn


def main() -> None:
    parser = argparse.ArgumentParser(description="DesDiBot · panel local de paper trading")
    parser.add_argument("--host", default="127.0.0.1", help="Interfaz de escucha (por seguridad, deja 127.0.0.1 para acceso privado con Tailscale).")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true", help="No abrir el navegador automáticamente.")
    parser.add_argument("--log-level", default="info", choices=["critical", "error", "warning", "info"])
    args = parser.parse_args()
    if args.host not in ("127.0.0.1", "localhost", "::1"):
        print("AVISO: el backend quedará expuesto en la red. No lo uses sin autenticación HTTPS y una red de confianza.", flush=True)
    url = f"http://127.0.0.1:{args.port}"
    if not args.no_browser and os.environ.get("SMC_NO_BROWSER") != "1":
        def open_later() -> None:
            time.sleep(1.4)
            webbrowser.open(url)
        threading.Thread(target=open_later, daemon=True).start()
    print(f"DesDiBot (DEMO · PAPER) → {url}", flush=True)
    print("Mantén esta ventana abierta. Para detener el backend pulsa Ctrl+C.", flush=True)
    uvicorn.run("smcdesk.main:app", host=args.host, port=args.port, log_level=args.log_level, access_log=False)


if __name__ == "__main__":
    main()
