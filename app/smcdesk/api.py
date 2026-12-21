"""API FastAPI, autenticación, SSE y servidor de la PWA."""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
import hmac
import json
import os
from pathlib import Path
import time
from typing import Any, AsyncIterator

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict

from . import APP_NAME, __version__
from . import auth
from .config import ConfigError, public_schema
from .market import MarketError, chart_source_label, fetch_chart, fetch_klines, fetch_paper_klines, fetch_paper_recent
from .okx_service import OkxTradingService
from .okx_live_service import OkxLiveTradingService
from .binance_live_service import BinanceLiveTradingService
from .okx_real import OkxRealAccountService
from .backtest_service import datasets as backtest_datasets, run_backtest
from .real_account import ExchangeError, RealAccountService
from .service import ServiceError, TradingService, iso_utc
from .storage import Storage, now_ms
from .testnet import TestnetError
from .testnet_service import TestnetTradingService
from .vault import VaultError, vault_info

APP_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = APP_DIR / "static"


class PasswordBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    password: str
    confirmation: str | None = None


class LoginBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    password: str


class ConfigPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    changes: dict[str, Any]


class ResetBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    initial_capital: float | None = None


class ModeBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: str


class RealCredentialsBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    api_key: str
    api_secret: str


class TestnetSettingsBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    daily_loss_limit: float
    max_trades_per_day: int


class TestnetCloseBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirm: bool = False


class OkxCredentialsBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    api_key: str
    api_secret: str
    passphrase: str


class OkxLiveStartBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirm_real: bool = False


class ProviderBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider: str


def _error(status: int, code: str, message: str, field: str | None = None) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message, "field": field}})


def _is_https(request: Request) -> bool:
    proto = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip().lower()
    return request.url.scheme == "https" or proto == "https"


def create_app(
    data_dir: str | Path | None = None,
    *,
    auto_market: bool = True,
    fetch=fetch_klines,
    ws_connect=None,
) -> FastAPI:
    if data_dir is None:
        # En Railway, si hay un Volume montado, Railway expone su ruta en esta variable.
        data_dir = os.environ.get("SMC_DATA_DIR") or os.environ.get("RAILWAY_VOLUME_MOUNT_PATH") or (APP_DIR / "var")
    db_path = Path(data_dir) / "smc_control.sqlite3"
    store = Storage(db_path)
    if fetch is fetch_klines:
        service = TradingService(store, auto_market=auto_market, fetch=fetch_paper_klines, fetch_recent=fetch_paper_recent, ws_connect=ws_connect)
    else:
        service = TradingService(store, auto_market=auto_market, fetch=fetch, ws_connect=ws_connect)
    real_account = RealAccountService(store)
    testnet = TestnetTradingService(store, auto_market=auto_market)
    okx = OkxTradingService(store, auto_market=auto_market)
    okx_live = OkxLiveTradingService(store, auto_market=auto_market)
    binance_live = BinanceLiveTradingService(store, auto_market=auto_market)
    okx_real_account = OkxRealAccountService(store)
    if store.get_meta("execution_provider") is None:
        store.set_meta("execution_provider", "okx")
        if store.get_meta("testnet_enabled") == "1":
            testnet.stop_bot()
    # Primera puesta en marcha en la nube: no se puede exigir que el primer setup venga de localhost.
    # El secreto se toma del entorno, se cifra con scrypt y se elimina de este proceso cuanto antes.
    bootstrap_password = os.environ.get("DESDIBOT_ADMIN_PASSWORD")
    if bootstrap_password:
        # La variable de entorno es la fuente autoritativa para el acceso administrador.
        # Railway la inyecta en cada arranque; así un cambio de secreto restablece el acceso sin tocar el volumen.
        auth.validate_password(bootstrap_password, bootstrap_password)
        admin_user = store.get_user("admin")
        if admin_user is None and store.user_count() == 0:
            uid = store.create_user("admin", auth.hash_password(bootstrap_password))
            store.add_log("info", "auth.bootstrap", "Acceso inicial creado desde variable de entorno segura; la contraseña se guarda con scrypt.")
        elif admin_user is not None and not auth.verify_password(bootstrap_password, admin_user["password_hash"]):
            store.set_user_password("admin", auth.hash_password(bootstrap_password))
            store.add_log("info", "auth.password_env_reset", "Contraseña del administrador sincronizada desde variable de entorno segura de Railway.")
        os.environ.pop("DESDIBOT_ADMIN_PASSWORD", None)
    attempts: dict[str, list[float]] = {}

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await service.start()
        await testnet.start_background()
        await okx.start_background()
        await okx_live.start_background()
        await binance_live.start_background()
        try:
            yield
        finally:
            await testnet.shutdown()
            await okx.shutdown()
            await okx_live.shutdown()
            await binance_live.shutdown()
            await service.shutdown()
            store.close()

    app = FastAPI(title=APP_NAME, version=__version__, docs_url=None, redoc_url=None, openapi_url="/api/openapi.json", lifespan=lifespan)
    app.state.service = service
    app.state.store = store
    app.state.real_account = real_account
    app.state.testnet = testnet
    app.state.okx = okx
    app.state.okx_live = okx_live
    app.state.binance_live = binance_live
    app.state.okx_real_account = okx_real_account

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
            "font-src 'self'; connect-src 'self'; manifest-src 'self'; worker-src 'self'; "
            "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
        )
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        elif request.url.path in ("/sw.js", "/manifest.webmanifest"):
            response.headers.setdefault("Cache-Control", "no-cache")
        return response

    @app.exception_handler(ConfigError)
    async def config_error_handler(_: Request, exc: ConfigError):
        return _error(422, exc.code, exc.message, exc.field)

    @app.exception_handler(ServiceError)
    async def service_error_handler(_: Request, exc: ServiceError):
        return _error(exc.status_code, exc.code, exc.message)

    @app.exception_handler(auth.PasswordError)
    async def password_error_handler(_: Request, exc: auth.PasswordError):
        return _error(422, "weak_password", str(exc))

    @app.exception_handler(ExchangeError)
    async def exchange_error_handler(_: Request, exc: ExchangeError):
        return _error(exc.status_code, exc.code, exc.message)

    @app.exception_handler(VaultError)
    async def vault_error_handler(_: Request, exc: VaultError):
        return _error(500, "vault_error", str(exc))

    @app.exception_handler(TestnetError)
    async def testnet_error_handler(_: Request, exc: TestnetError):
        return _error(exc.status_code, exc.code, exc.message)

    def optional_session(request: Request) -> dict[str, Any] | None:
        return auth.session_from_token(store, request.cookies.get(auth.SESSION_COOKIE))

    def require_user(request: Request) -> dict[str, Any]:
        session = optional_session(request)
        if session is None:
            raise HTTPException(status_code=401, detail={"code": "unauthorized", "message": "Inicia sesión para continuar."})
        return session

    def require_csrf(request: Request, session: dict[str, Any] = Depends(require_user)) -> dict[str, Any]:
        supplied = request.headers.get("x-csrf-token", "")
        if not supplied or not hmac.compare_digest(supplied, session["csrf_token"]):
            raise HTTPException(status_code=403, detail={"code": "invalid_csrf", "message": "Token de seguridad inválido. Recarga la página."})
        return session

    def _set_session_cookie(response: Response, request: Request, token: str) -> None:
        response.set_cookie(
            auth.SESSION_COOKIE, token, max_age=auth.SESSION_DAYS * 86400, httponly=True,
            secure=_is_https(request), samesite="strict", path="/",
        )

    # ------------------------------------------------------------ public/auth
    @app.get("/api/health")
    async def health() -> dict[str, Any]:
        vi = vault_info(); persistent = bool(os.environ.get("SMC_DATA_DIR") or os.environ.get("RAILWAY_VOLUME_MOUNT_PATH"))
        return {"ok": True, "app": APP_NAME, "version": __version__, "mode": "PAPER", "time": iso_utc(now_ms()),
                "vault": vi["backend"], "persistent_volume": persistent, "cloud_ready": vi["backend"] != "unavailable" and persistent}

    @app.get("/api/auth/status")
    async def auth_status(request: Request) -> dict[str, Any]:
        session = optional_session(request)
        return {
            "setup_required": store.user_count() == 0,
            "authenticated": session is not None,
            "username": session["username"] if session else None,
            "csrf_token": session["csrf_token"] if session else None,
        }

    @app.post("/api/auth/setup")
    async def auth_setup(body: PasswordBody, request: Request) -> Response:
        if store.user_count() > 0:
            raise ServiceError("El acceso ya fue configurado; inicia sesión.", 409, "already_set_up")
        host = request.client.host if request.client else ""
        if host not in ("127.0.0.1", "::1", "testclient"):
            raise ServiceError("El primer acceso debe crearse desde este equipo. Hazlo antes de habilitar el acceso remoto.", 403, "setup_local_only")
        auth.validate_password(body.password, body.confirmation)
        user_id = store.create_user("admin", auth.hash_password(body.password))
        sess = auth.create_session(store, user_id)
        store.add_log("info", "auth.setup", "Acceso local creado. La contraseña se guarda con scrypt; nunca se envía al frontend.")
        response = JSONResponse({"ok": True, "username": "admin", "csrf_token": sess["csrf"]})
        _set_session_cookie(response, request, sess["token"])
        return response

    @app.post("/api/auth/login")
    async def auth_login(body: LoginBody, request: Request) -> Response:
        ip = request.client.host if request.client else "desconocida"
        now = time.time()
        recent = [t for t in attempts.get(ip, []) if now - t < 60]
        attempts[ip] = recent
        if len(recent) >= 5:
            raise HTTPException(status_code=429, detail={"code": "rate_limited", "message": "Demasiados intentos. Espera un minuto."})
        user = store.get_user("admin")
        if user is None or not auth.verify_password(body.password, user["password_hash"]):
            recent.append(now)
            attempts[ip] = recent
            raise HTTPException(status_code=401, detail={"code": "bad_credentials", "message": "Contraseña incorrecta."})
        attempts[ip] = []
        sess = auth.create_session(store, int(user["id"]))
        store.add_log("info", "auth.login", "Inicio de sesión correcto.")
        response = JSONResponse({"ok": True, "username": "admin", "csrf_token": sess["csrf"]})
        _set_session_cookie(response, request, sess["token"])
        return response

    @app.post("/api/auth/logout")
    async def auth_logout(request: Request, _: dict[str, Any] = Depends(require_csrf)) -> Response:
        token = request.cookies.get(auth.SESSION_COOKIE)
        if token:
            store.delete_session(auth.token_hash(token))
        response = JSONResponse({"ok": True})
        response.delete_cookie(auth.SESSION_COOKIE, path="/")
        return response

    # ---------------------------------------------------------------- read API
    @app.get("/api/meta")
    async def meta(_: dict[str, Any] = Depends(require_user)) -> dict[str, Any]:
        return {
            "app": {"name": APP_NAME, "version": __version__, "mode": "PAPER"},
            "schema": public_schema(),
            "intervals": {"chart": ["5m", "15m", "30m", "1h"], "htf": ["1h", "2h", "4h", "6h", "8h", "12h", "1d"]},
            "notice": "Modo PAPER: los precios son públicos de Binance USDⓈ-M, pero las órdenes y el saldo son simulados. No hay claves API ni envío de órdenes.",
        }

    @app.get("/api/config")
    async def get_config(_: dict[str, Any] = Depends(require_user)) -> dict[str, Any]:
        return service.config_public()

    @app.get("/api/mode")
    async def get_mode(_: dict[str, Any] = Depends(require_user)) -> dict[str, Any]:
        return service.mode_public()

    @app.post("/api/mode")
    async def set_mode(body: ModeBody, _: dict[str, Any] = Depends(require_csrf)) -> dict[str, Any]:
        return service.set_account_mode(body.mode)

    @app.get("/api/real-account")
    async def get_real_account(_: dict[str, Any] = Depends(require_user)) -> dict[str, Any]:
        return real_account.status()

    @app.post("/api/real-account/connect")
    async def connect_real_account(body: RealCredentialsBody, _: dict[str, Any] = Depends(require_csrf)) -> dict[str, Any]:
        # Solo se llaman endpoints GET de Binance. Ninguna ruta de este servicio crea órdenes.
        return await asyncio.to_thread(real_account.connect, body.api_key, body.api_secret)

    @app.post("/api/real-account/refresh")
    async def refresh_real_account(_: dict[str, Any] = Depends(require_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(real_account.refresh)

    @app.delete("/api/real-account")
    async def disconnect_real_account(_: dict[str, Any] = Depends(require_csrf)) -> dict[str, Any]:
        return real_account.disconnect()

    # --------------------------------------- OKX cuenta real: SOLO LECTURA
    @app.get("/api/okx-real-account")
    async def get_okx_real_account(_: dict[str, Any] = Depends(require_user)) -> dict[str, Any]:
        return okx_real_account.status()

    @app.post("/api/okx-real-account/connect")
    async def connect_okx_real_account(body: OkxCredentialsBody, _: dict[str, Any] = Depends(require_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(okx_real_account.connect, body.api_key, body.api_secret, body.passphrase)

    @app.post("/api/okx-real-account/refresh")
    async def refresh_okx_real_account(_: dict[str, Any] = Depends(require_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(okx_real_account.refresh)

    @app.delete("/api/okx-real-account")
    async def disconnect_okx_real_account(_: dict[str, Any] = Depends(require_csrf)) -> dict[str, Any]:
        return okx_real_account.disconnect()

    # ------------------------------------------------------------ Testnet aislado
    @app.get("/api/testnet")
    async def get_testnet(_: dict[str, Any] = Depends(require_user)) -> dict[str, Any]:
        return testnet.status()

    @app.post("/api/testnet/connect")
    async def connect_testnet(body: RealCredentialsBody, _: dict[str, Any] = Depends(require_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(testnet.connect, body.api_key, body.api_secret)

    @app.post("/api/testnet/refresh")
    async def refresh_testnet(_: dict[str, Any] = Depends(require_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(testnet.refresh_account)

    @app.delete("/api/testnet")
    async def disconnect_testnet(_: dict[str, Any] = Depends(require_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(testnet.disconnect)

    @app.patch("/api/testnet/settings")
    async def patch_testnet_settings(body: TestnetSettingsBody, _: dict[str, Any] = Depends(require_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(testnet.update_settings, daily_loss_limit=body.daily_loss_limit, max_trades_per_day=body.max_trades_per_day)

    @app.post("/api/testnet/start")
    async def start_testnet(_: dict[str, Any] = Depends(require_csrf)) -> dict[str, Any]:
        if (store.get_meta("execution_provider") or "okx") != "binance":
            raise ServiceError("Binance Testnet está pausado. Cambia el proveedor activo a Binance para volver a usarlo.", 409, "binance_paused")
        if service.position:
            raise ServiceError("Hay una posición Demo abierta. Ciérrala antes de armar Testnet para no operar dos motores a la vez.", 409, "demo_position_open")
        if service.enabled:
            service.stop_bot()
        return await asyncio.to_thread(testnet.start_bot)

    @app.post("/api/testnet/stop")
    async def stop_testnet(_: dict[str, Any] = Depends(require_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(testnet.stop_bot)

    @app.post("/api/testnet/close-all")
    async def close_all_testnet(body: TestnetCloseBody, _: dict[str, Any] = Depends(require_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(testnet.close_all, confirmed=body.confirm)

    @app.post("/api/testnet/reconcile")
    async def reconcile_testnet(_: dict[str, Any] = Depends(require_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(testnet.reconcile)

    # ------------------------------------------------------------ OKX Demo Trading (aislado)
    @app.get("/api/providers")
    async def get_providers(_: dict[str, Any] = Depends(require_user)) -> dict[str, Any]:
        active = store.get_meta("execution_provider") or "okx"
        return {"active": active, "providers": [{"id": "okx", "label": "OKX Demo Trading", "active": active == "okx"}, {"id": "binance", "label": "Binance Futures Testnet", "active": active == "binance", "paused": active != "binance"}]}

    @app.post("/api/providers/switch")
    async def switch_provider(body: ProviderBody, _: dict[str, Any] = Depends(require_csrf)) -> dict[str, Any]:
        if body.provider not in ("okx", "binance"): raise ServiceError("Proveedor no reconocido.", 422, "invalid_provider")
        if testnet.enabled or testnet.position or okx.enabled or okx.position: raise ServiceError("Detén el bot y cierra cualquier posición antes de cambiar de exchange.", 409, "provider_in_use")
        store.set_meta("execution_provider", body.provider)
        store.add_log("info", "provider.switched", f"Proveedor de ejecución activo: {'OKX Demo Trading' if body.provider == 'okx' else 'Binance Futures Testnet'}. Las credenciales guardadas no se borran ni se mezclan.")
        return await get_providers()

    @app.get("/api/okx/snapshots/{snapshot_id}")
    async def get_okx_snapshot(snapshot_id: str, _: dict[str, Any] = Depends(require_user)) -> Response:
        row = await asyncio.to_thread(store.okx_entry_snapshot, snapshot_id)
        if not row or len(snapshot_id) > 100: raise HTTPException(404, detail={"code": "snapshot_not_found", "message": "Captura de entrada no encontrada."})
        safe_id = "".join(c for c in str(row["snapshot_id"]) if c.isalnum() or c in "-_")[:80]
        return Response(content=bytes(row["image_svg"]), media_type="image/svg+xml", headers={"Cache-Control": "private, max-age=3600", "Content-Disposition": f'inline; filename="desdibot-entrada-{safe_id}.svg"', "X-Content-Type-Options": "nosniff"})
    # ------------------------------------------ Binance USDⓈ-M REAL: DINERO REAL (aislado)
    @app.get("/api/binance-live")
    async def get_binance_live(_: dict[str, Any] = Depends(require_user)) -> dict[str, Any]:
        return binance_live.status()

    @app.post("/api/binance-live/connect")
    async def connect_binance_live(body: RealCredentialsBody, _: dict[str, Any] = Depends(require_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(binance_live.connect, body.api_key, body.api_secret)

    @app.post("/api/binance-live/refresh")
    async def refresh_binance_live(_: dict[str, Any] = Depends(require_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(binance_live.refresh_account)

    @app.delete("/api/binance-live")
    async def disconnect_binance_live(_: dict[str, Any] = Depends(require_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(binance_live.disconnect)

    @app.patch("/api/binance-live/settings")
    async def patch_binance_live_settings(body: TestnetSettingsBody, _: dict[str, Any] = Depends(require_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(binance_live.update_settings, daily_loss_limit=body.daily_loss_limit, max_trades_per_day=body.max_trades_per_day)

    @app.post("/api/binance-live/start")
    async def start_binance_live(body: OkxLiveStartBody, _: dict[str, Any] = Depends(require_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(binance_live.start_bot, confirm_real=body.confirm_real)

    @app.post("/api/binance-live/stop")
    async def stop_binance_live(_: dict[str, Any] = Depends(require_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(binance_live.stop_bot)

    @app.post("/api/binance-live/close-all")
    async def close_binance_live(body: TestnetCloseBody, _: dict[str, Any] = Depends(require_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(binance_live.close_all, confirmed=body.confirm)

    @app.post("/api/binance-live/reconcile")
    async def reconcile_binance_live(_: dict[str, Any] = Depends(require_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(binance_live.reconcile)

    # ------------------------------------------ OKX Cuenta REAL: DINERO REAL (aislado)
    @app.get("/api/okx-live")
    async def get_okx_live(_: dict[str, Any] = Depends(require_user)) -> dict[str, Any]:
        return okx_live.status()

    @app.post("/api/okx-live/connect")
    async def connect_okx_live(body: OkxCredentialsBody, _: dict[str, Any] = Depends(require_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(okx_live.connect, body.api_key, body.api_secret, body.passphrase)

    @app.post("/api/okx-live/refresh")
    async def refresh_okx_live(_: dict[str, Any] = Depends(require_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(okx_live.refresh_account)

    @app.delete("/api/okx-live")
    async def disconnect_okx_live(_: dict[str, Any] = Depends(require_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(okx_live.disconnect)

    @app.patch("/api/okx-live/settings")
    async def patch_okx_live_settings(body: TestnetSettingsBody, _: dict[str, Any] = Depends(require_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(okx_live.update_settings, daily_loss_limit=body.daily_loss_limit, max_trades_per_day=body.max_trades_per_day)

    @app.post("/api/okx-live/start")
    async def start_okx_live(body: OkxLiveStartBody, _: dict[str, Any] = Depends(require_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(okx_live.start_bot, confirm_real=body.confirm_real)

    @app.post("/api/okx-live/stop")
    async def stop_okx_live(_: dict[str, Any] = Depends(require_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(okx_live.stop_bot)

    @app.post("/api/okx-live/close-all")
    async def close_okx_live(body: TestnetCloseBody, _: dict[str, Any] = Depends(require_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(okx_live.close_all, confirmed=body.confirm)

    @app.post("/api/okx-live/reconcile")
    async def reconcile_okx_live(_: dict[str, Any] = Depends(require_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(okx_live.reconcile)

    @app.get("/api/okx-live/snapshots/{snapshot_id}")
    async def get_okx_live_snapshot(snapshot_id: str, _: dict[str, Any] = Depends(require_user)) -> Response:
        row = await asyncio.to_thread(okx_live.snapshot, snapshot_id)
        if not row or len(snapshot_id) > 100: raise HTTPException(404, detail={"code": "snapshot_not_found", "message": "Captura de entrada no encontrada."})
        safe_id = "".join(c for c in str(row["snapshot_id"]) if c.isalnum() or c in "-_")[:80]
        return Response(content=bytes(row["image_svg"]), media_type="image/svg+xml", headers={"Cache-Control": "private, max-age=3600", "Content-Disposition": f'inline; filename="desdibot-real-{safe_id}.svg"', "X-Content-Type-Options": "nosniff"})

    @app.get("/api/okx")
    async def get_okx(_: dict[str, Any] = Depends(require_user)) -> dict[str, Any]:
        data = okx.status(); data["active_provider"] = (store.get_meta("execution_provider") or "okx") == "okx"; return data

    @app.post("/api/okx/connect")
    async def connect_okx(body: OkxCredentialsBody, _: dict[str, Any] = Depends(require_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(okx.connect, body.api_key, body.api_secret, body.passphrase)

    @app.post("/api/okx/refresh")
    async def refresh_okx(_: dict[str, Any] = Depends(require_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(okx.refresh_account)

    @app.delete("/api/okx")
    async def disconnect_okx(_: dict[str, Any] = Depends(require_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(okx.disconnect)

    @app.patch("/api/okx/settings")
    async def patch_okx_settings(body: TestnetSettingsBody, _: dict[str, Any] = Depends(require_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(okx.update_settings, daily_loss_limit=body.daily_loss_limit, max_trades_per_day=body.max_trades_per_day)

    @app.post("/api/okx/start")
    async def start_okx(_: dict[str, Any] = Depends(require_csrf)) -> dict[str, Any]:
        if (store.get_meta("execution_provider") or "okx") != "okx": raise ServiceError("OKX Demo está pausado porque Binance es el proveedor activo.", 409, "provider_paused")
        if service.position: raise ServiceError("Hay una posición Demo abierta. Ciérrala antes de armar OKX Demo.", 409, "demo_position_open")
        if service.enabled: service.stop_bot()
        return await asyncio.to_thread(okx.start_bot)

    @app.post("/api/okx/stop")
    async def stop_okx(_: dict[str, Any] = Depends(require_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(okx.stop_bot)

    @app.post("/api/okx/close-all")
    async def close_all_okx(body: TestnetCloseBody, _: dict[str, Any] = Depends(require_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(okx.close_all, confirmed=body.confirm)

    @app.post("/api/okx/reconcile")
    async def reconcile_okx(_: dict[str, Any] = Depends(require_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(okx.reconcile)


    # ------------------------------------------------------------ Backtesting histórico (no toca el bot)
    @app.get("/api/backtest/datasets")
    async def get_backtest_datasets(_: dict[str, Any] = Depends(require_user)) -> dict[str, Any]:
        return {"datasets": await asyncio.to_thread(backtest_datasets)}

    @app.post("/api/backtest/run")
    async def post_backtest_run(body: dict[str, Any], _: dict[str, Any] = Depends(require_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(run_backtest, body)
    @app.patch("/api/config")
    async def patch_config(body: ConfigPatch, _: dict[str, Any] = Depends(require_csrf)) -> dict[str, Any]:
        if testnet.enabled or testnet.position or okx.enabled or okx.position:
            base = store.latest_config_info()["config"]
            if any(k in ("symbol", "chartTf") and k in body.changes and body.changes[k] != base[k] for k in body.changes):
                raise ServiceError("Para cambiar el par o la temporalidad hay que detener el exchange de pruebas y cerrar su posición.", 409, "testnet_market_locked")
        return await service.update_config(body.changes)

    @app.get("/api/state")
    async def get_state(_: dict[str, Any] = Depends(require_user)) -> dict[str, Any]:
        return service.snapshot()

    @app.get("/api/trades")
    async def get_trades(limit: int = Query(default=100, ge=1, le=500), _: dict[str, Any] = Depends(require_user)) -> dict[str, Any]:
        rows = []
        for raw in store.trades(limit):
            row = service._public_trade(raw)
            row["config"] = json.loads(raw["config_json"])
            rows.append(row)
        return {"trades": rows, "stats": store.all_trade_stats()}

    @app.get("/api/logs")
    async def get_logs(limit: int = Query(default=100, ge=1, le=1000), _: dict[str, Any] = Depends(require_user)) -> dict[str, Any]:
        return {"logs": store.logs(limit)}

    @app.get("/api/chart/candles")
    async def chart_candles(
        symbol: str = Query(default="BTCUSDT"),
        interval: str = Query(default="15m"),
        limit: int = Query(default=420, ge=50, le=1000),
        provider: str | None = Query(default=None, pattern="^(okx|binance)$"),
        _: dict[str, Any] = Depends(require_user),
    ) -> dict[str, Any]:
        try:
            if provider:
                candles = await asyncio.to_thread(fetch_chart, symbol, interval, limit, provider=provider)
            else:
                candles = await asyncio.to_thread(fetch_chart, symbol, interval, limit)
        except MarketError as exc:
            raise HTTPException(status_code=502, detail={"code": "chart_unavailable", "message": str(exc)})
        return {
            "symbol": symbol, "interval": interval, "candles": candles, "provider": provider or "auto",
            "source": chart_source_label(), "fetched_at": iso_utc(now_ms()),
        }

    # ---------------------------------------------------------------- control
    @app.post("/api/control/start")
    async def control_start(_: dict[str, Any] = Depends(require_csrf)) -> dict[str, Any]:
        if testnet.enabled or testnet.position:
            raise ServiceError("Testnet está armado o tiene una posición. Detén Testnet antes de iniciar el bot Demo.", 409, "testnet_active")
        if okx.enabled or okx.position:
            raise ServiceError("OKX Demo está armado o tiene una posición. Detén OKX antes de iniciar el bot Demo.", 409, "okx_active")
        return service.start_bot()

    @app.post("/api/control/stop")
    async def control_stop(_: dict[str, Any] = Depends(require_csrf)) -> dict[str, Any]:
        return service.stop_bot()

    @app.post("/api/control/close-all")
    async def control_close_all(_: dict[str, Any] = Depends(require_csrf)) -> dict[str, Any]:
        return service.close_all("Manual")

    @app.post("/api/control/reset-account")
    async def control_reset(body: ResetBody, _: dict[str, Any] = Depends(require_csrf)) -> dict[str, Any]:
        return service.reset_account(body.initial_capital)

    # -------------------------------------------------------------------- SSE
    @app.get("/api/stream")
    async def stream(request: Request, _: dict[str, Any] = Depends(require_user)) -> StreamingResponse:
        async def generate() -> AsyncIterator[str]:
            q = service.hub.subscribe()
            try:
                yield "retry: 2000\n\n"
                snapshot = service.snapshot()
                yield f"event: state\ndata: {json.dumps(snapshot, ensure_ascii=False, separators=(',', ':'))}\n\n"
                while True:
                    try:
                        snapshot = await asyncio.wait_for(q.get(), timeout=15.0)
                        yield f"event: state\ndata: {json.dumps(snapshot, ensure_ascii=False, separators=(',', ':'))}\n\n"
                    except asyncio.TimeoutError:
                        yield ": keepalive\n\n"
            except asyncio.CancelledError:
                raise
            finally:
                service.hub.unsubscribe(q)

        return StreamingResponse(
            generate(), media_type="text/event-stream",
            headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"},
        )

    # ------------------------------------------------------------ static/PWA
    if STATIC_DIR.exists():
        app.mount("/", StaticFiles(directory=str(STATIC_DIR), html=True), name="static")
    return app
