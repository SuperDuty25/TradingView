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
from fastapi.responses import JSONResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from . import APP_NAME, __version__
from . import auth
from .config import ConfigError, public_schema, validate_config
from .market import MarketError, chart_source_label, fetch_chart, fetch_klines
from .backtest_service import datasets as backtest_datasets, run_backtest
from .push import push_config_from_env, validate_subscription
from .real_account import ExchangeError
from .service import ServiceError, iso_utc
from .storage import now_ms
from .testnet import TestnetError
from .vault import VaultError, vault_info
from .workspaces import Workspace, WorkspaceManager

APP_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = APP_DIR / "static"


class PasswordBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str | None = Field(default=None, max_length=128)
    password: str = Field(max_length=1024)
    confirmation: str | None = Field(default=None, max_length=1024)


class LoginBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # Compatibilidad con clientes anteriores: sin usuario se entiende «admin».
    username: str | None = Field(default=None, max_length=128)
    password: str = Field(max_length=1024)


class CreateUserBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(max_length=128)
    password: str = Field(max_length=1024)
    confirmation: str | None = Field(default=None, max_length=1024)
    role: str = "user"


class ChangePasswordBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current_password: str = Field(max_length=1024)
    new_password: str = Field(max_length=1024)
    confirmation: str | None = Field(default=None, max_length=1024)


class ResetUserPasswordBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    password: str = Field(max_length=1024)
    confirmation: str | None = Field(default=None, max_length=1024)


class UpdateUserBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: str | None = None
    active: bool | None = None


class ConfigPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    changes: dict[str, Any]


class BacktestApplyBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    params: dict[str, Any]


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


class OkxSettingsBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    daily_loss_limit_pct: float
    max_losing_trades_per_day: int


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


class PushSubscriptionBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    endpoint: str = Field(max_length=2048)
    p256dh: str = Field(max_length=512)
    auth: str = Field(max_length=256)
    lang: str = Field(default="es", max_length=8)
    user_agent: str = Field(default="", max_length=240)


class PushUnsubscribeBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    endpoint: str = Field(max_length=2048)


class PushTestBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    lang: str = Field(default="es", max_length=8)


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
    primary = Workspace(db_path, auto_market=auto_market, fetch=fetch, ws_connect=ws_connect)
    workspaces = WorkspaceManager(
        data_dir, primary, auto_market=auto_market, fetch=fetch, ws_connect=ws_connect
    )
    # Alias del espacio principal: conserva la API pública usada por pruebas y
    # por el resto del código. Las rutas autenticadas usan el workspace de la sesión.
    store = primary.store
    service = primary.service
    real_account = primary.real_account
    testnet = primary.testnet
    okx = primary.okx
    okx_live = primary.okx_live
    binance_live = primary.binance_live
    okx_real_account = primary.okx_real_account

    def _active_execution_accounts(ws: Workspace) -> list[str]:
        """Cuentas con entradas armadas o una posición viva (sin el paper heredado)."""
        out: list[str] = []
        for label, svc in (
            ("OKX - Demo", ws.okx),
            ("Binance - Testnet", ws.testnet),
            ("OKX - Cuenta Real", ws.okx_live),
            ("Binance - Cuenta Real", ws.binance_live),
        ):
            if getattr(svc, "enabled", False) or getattr(svc, "position", None):
                out.append(label)
        return out

    def _blocked_market_executors(ws: Workspace, changes: dict[str, Any]) -> list[str]:
        """Bloquea cambios de mercado si alguna cuenta de exchange está en uso."""
        base = ws.store.latest_config_info()["config"]
        market_change = any(
            key in ("symbol", "chartTf") and key in changes and changes[key] != base.get(key)
            for key in changes
        )
        return _active_execution_accounts(ws) if market_change else []
    # Primera puesta en marcha en la nube: el secreto del entorno solo crea a
    # `admin` si aún no existe. Después manda siempre el hash guardado; un
    # reinicio no debe revertir una contraseña que se cambió en el panel.
    # Para una recuperación deliberada se exige además un token de un solo uso:
    # el valor de DESDIBOT_ADMIN_PASSWORD_RESET identifica ese restablecimiento
    # y se guarda como hash para no volver a aplicarlo en arranques posteriores.
    bootstrap_password = os.environ.pop("DESDIBOT_ADMIN_PASSWORD", None) or None
    reset_token = os.environ.pop("DESDIBOT_ADMIN_PASSWORD_RESET", "") or ""
    admin_user = store.get_user("admin")
    if bootstrap_password and admin_user is None:
        auth.validate_password(bootstrap_password, bootstrap_password)
        store.create_user("admin", auth.hash_password(bootstrap_password), role="admin")
        store.add_log("info", "auth.bootstrap", "Acceso inicial creado desde variable de entorno segura; la contraseña se guarda con scrypt.")
    elif bootstrap_password and admin_user is not None and reset_token:
        token_hash = auth.token_hash(reset_token)
        consumed = str(store.get_meta("admin_password_reset_token_hash") or "")
        if not hmac.compare_digest(consumed, token_hash):
            auth.validate_password(bootstrap_password, bootstrap_password)
            store.update_user_password(
                int(admin_user["id"]), auth.hash_password(bootstrap_password), must_change_password=True,
            )
            store.update_user_access(int(admin_user["id"]), role="admin", active=True)
            store.set_meta("admin_password_reset_token_hash", token_hash)
            store.add_log(
                "warning", "auth.password_env_reset",
                "Contraseña de admin restablecida mediante recuperación explícita. Deberá cambiarla al entrar.",
            )
    attempts: dict[str, list[float]] = {}

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await workspaces.ensure(WorkspaceManager.PRIMARY_USER_ID)
        # Los bots de todas las cuentas deben seguir trabajando aunque su dueño
        # no tenga una sesión abierta en ese momento.
        for account in store.list_users():
            if int(account["id"]) == WorkspaceManager.PRIMARY_USER_ID:
                continue
            try:
                await workspaces.ensure(int(account["id"]))
            except Exception as exc:  # un espacio dañado no tumba al resto
                store.add_log(
                    "error", "workspace.start_failed",
                    f"No se pudo iniciar el espacio de {account['username']}: {type(exc).__name__}: {exc}"[:500],
                )
        try:
            yield
        finally:
            await workspaces.shutdown_all()

    app = FastAPI(title=APP_NAME, version=__version__, docs_url=None, redoc_url=None, openapi_url="/api/openapi.json", lifespan=lifespan)
    app.state.service = service
    app.state.store = store
    app.state.workspaces = workspaces
    app.state.real_account = real_account
    app.state.testnet = testnet
    app.state.okx = okx
    app.state.okx_live = okx_live
    app.state.binance_live = binance_live
    app.state.okx_real_account = okx_real_account

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        # Dominio canónico: la www redirige al ápice con certificado propio.
        # El host público antiguo de Railway quedó retirado en v0.25.0.
        host = (request.headers.get("host") or "").split(":", 1)[0].strip().lower()
        if host == "www.desdibot.com":
            destination = f"https://desdibot.com{request.url.path}"
            if request.url.query:
                destination += f"?{request.url.query}"
            return RedirectResponse(destination, status_code=308)
        if host == "desdibot-production.up.railway.app":
            return JSONResponse(status_code=410, content={"error": {"code": "legacy_host_gone", "message": "DesDiBot solo está disponible en https://desdibot.com."}})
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

    @app.exception_handler(auth.UsernameError)
    async def username_error_handler(_: Request, exc: auth.UsernameError):
        return _error(422, "invalid_username", str(exc))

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
        # Una contraseña temporal solo permite cambiarla o cerrar sesión.
        if session.get("must_change_password") and request.url.path not in (
            "/api/auth/change-password", "/api/auth/logout",
        ):
            raise HTTPException(status_code=403, detail={
                "code": "password_change_required",
                "message": "Debes cambiar tu contraseña temporal antes de continuar.",
            })
        return session

    def require_csrf(request: Request, session: dict[str, Any] = Depends(require_user)) -> dict[str, Any]:
        supplied = request.headers.get("x-csrf-token", "")
        if not supplied or not hmac.compare_digest(supplied, session["csrf_token"]):
            raise HTTPException(status_code=403, detail={"code": "invalid_csrf", "message": "Token de seguridad inválido. Recarga la página."})
        return session

    async def require_workspace(session: dict[str, Any] = Depends(require_user)) -> Workspace:
        return await workspaces.ensure(int(session["user_id"]))

    async def require_workspace_csrf(session: dict[str, Any] = Depends(require_csrf)) -> Workspace:
        return await workspaces.ensure(int(session["user_id"]))

    def require_admin(session: dict[str, Any] = Depends(require_user)) -> dict[str, Any]:
        if session.get("role") != "admin":
            raise HTTPException(status_code=403, detail={"code": "admin_required", "message": "Solo un administrador puede gestionar usuarios."})
        return session

    def require_admin_csrf(session: dict[str, Any] = Depends(require_csrf)) -> dict[str, Any]:
        if session.get("role") != "admin":
            raise HTTPException(status_code=403, detail={"code": "admin_required", "message": "Solo un administrador puede gestionar usuarios."})
        return session

    def _set_session_cookie(response: Response, request: Request, token: str) -> None:
        response.set_cookie(
            auth.SESSION_COOKIE, token, max_age=auth.SESSION_DAYS * 86400, httponly=True,
            secure=_is_https(request), samesite="strict", path="/",
        )

    # Límite en memoria: 20 fallos por IP y 5 por usuario en una ventana de 60 s.
    def _recent_failures(key: str, now: float) -> list[float]:
        recent = [t for t in attempts.get(key, []) if now - t < 60]
        if recent:
            attempts[key] = recent
        else:
            attempts.pop(key, None)
        return recent

    def _login_limited(ip: str, username: str, now: float) -> bool:
        return len(_recent_failures(f"ip:{ip}", now)) >= 20 or len(_recent_failures(f"user:{username}", now)) >= 5

    def _register_login_failure(ip: str, username: str, now: float) -> None:
        for key in (f"ip:{ip}", f"user:{username}"):
            recent = _recent_failures(key, now)
            recent.append(now)
            attempts[key] = recent
        if len(attempts) > 2000:
            for key in list(attempts):
                _recent_failures(key, now)

    def _session_payload(user: dict[str, Any], csrf: str) -> dict[str, Any]:
        return {
            "ok": True, "username": user["username"], "role": user["role"],
            "must_change_password": bool(user.get("must_change_password", 0)),
            "csrf_token": csrf,
        }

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
            "role": session["role"] if session else None,
            "must_change_password": bool(session["must_change_password"]) if session else False,
            # Ya no hay contraseña administrada por entorno: los cambios del
            # panel persisten en todos los arranques. Se conserva la clave por
            # compatibilidad con clientes anteriores.
            "password_managed_by_env": False,
            "csrf_token": session["csrf_token"] if session else None,
        }

    @app.post("/api/auth/setup")
    async def auth_setup(body: PasswordBody, request: Request) -> Response:
        if store.user_count() > 0:
            raise ServiceError("El acceso ya fue configurado; inicia sesión.", 409, "already_set_up")
        host = request.client.host if request.client else ""
        if host not in ("127.0.0.1", "::1", "testclient"):
            raise ServiceError("El primer acceso debe crearse desde este equipo. Hazlo antes de habilitar el acceso remoto.", 403, "setup_local_only")
        username = auth.validate_username(body.username or "admin")
        auth.validate_password(body.password, body.confirmation)
        user_id = store.create_user(username, auth.hash_password(body.password), role="admin")
        store.touch_last_login(user_id)
        sess = auth.create_session(store, user_id)
        store.add_log("info", "auth.setup", f"Acceso administrador creado para {username}. La contraseña se guarda con scrypt; nunca se envía al frontend.")
        user = store.get_user_by_id(user_id)
        response = JSONResponse(_session_payload(user, sess["csrf"]))
        _set_session_cookie(response, request, sess["token"])
        return response

    @app.post("/api/auth/login")
    async def auth_login(body: LoginBody, request: Request) -> Response:
        ip = request.client.host if request.client else "desconocida"
        now = time.time()
        username = auth.normalize_username(body.username if body.username is not None else "admin")
        if _login_limited(ip, username, now):
            raise HTTPException(status_code=429, detail={"code": "rate_limited", "message": "Demasiados intentos. Espera un minuto."})
        user = store.get_user(username) if username else None
        stored_hash = user["password_hash"] if user is not None else auth.DUMMY_PASSWORD_HASH
        valid = auth.verify_password(body.password, stored_hash)
        if user is None or not valid:
            _register_login_failure(ip, username, now)
            raise HTTPException(status_code=401, detail={"code": "bad_credentials", "message": "Usuario o contraseña incorrectos."})
        if not bool(user["is_active"]):
            raise HTTPException(status_code=403, detail={"code": "account_disabled", "message": "Esta cuenta está desactivada. Contacta al administrador."})
        attempts.pop(f"user:{username}", None)
        sess = auth.create_session(store, int(user["id"]))
        store.touch_last_login(int(user["id"]))
        store.add_log("info", "auth.login", f"Inicio de sesión correcto · {user['username']}.")
        response = JSONResponse(_session_payload(user, sess["csrf"]))
        _set_session_cookie(response, request, sess["token"])
        return response

    @app.post("/api/auth/change-password")
    async def auth_change_password(body: ChangePasswordBody, session: dict[str, Any] = Depends(require_csrf)) -> dict[str, Any]:
        user = store.get_user_by_id(int(session["user_id"]))
        if user is None or not auth.verify_password(body.current_password, user["password_hash"]):
            raise ServiceError("La contraseña actual no es correcta.", 400, "bad_current_password")
        auth.validate_password(body.new_password, body.confirmation)
        if auth.verify_password(body.new_password, user["password_hash"]):
            raise ServiceError("La nueva contraseña debe ser distinta de la actual.", 422, "same_password")
        store.update_user_password(
            int(user["id"]), auth.hash_password(body.new_password), must_change_password=False,
            keep_token_hash=session["token_hash"],
        )
        store.add_log("info", "auth.password_changed", f"Contraseña actualizada por {user['username']}. Se revocaron sus otras sesiones.")
        return {"ok": True}

    @app.post("/api/auth/logout")
    async def auth_logout(request: Request, _: dict[str, Any] = Depends(require_csrf)) -> Response:
        token = request.cookies.get(auth.SESSION_COOKIE)
        if token:
            store.delete_session(auth.token_hash(token))
        response = JSONResponse({"ok": True})
        response.delete_cookie(auth.SESSION_COOKIE, path="/")
        return response

    # ---------------------------------------------------------- web push
    def _push_status_payload(workspace: Workspace) -> dict[str, Any]:
        config = None
        error_code = None
        try:
            config = push_config_from_env()
        except Exception:
            error_code = "invalid_configuration"
        status = workspace.store.push_status()
        return {
            "ok": True, "configured": config is not None, "configuration_error": error_code,
            "public_key": config.public_key if config is not None else None,
            "subscriptions": status["n"], "max_subscriptions": 12,
            "subscription_hashes": [item["endpoint_hash"] for item in workspace.store.push_subscriptions()],
            "last_success_at": status["last_success_at"], "last_failure_at": status["last_failure_at"],
        }

    @app.get("/api/push/status")
    async def push_status(workspace: Workspace = Depends(require_workspace)) -> dict[str, Any]:
        return _push_status_payload(workspace)

    @app.post("/api/push/subscribe")
    async def push_subscribe(body: PushSubscriptionBody, workspace: Workspace = Depends(require_workspace_csrf)) -> dict[str, Any]:
        try:
            endpoint, p256dh, auth_key = validate_subscription(body.endpoint, body.p256dh, body.auth)
        except ValueError as exc:
            raise ServiceError(str(exc), 422, "invalid_push_subscription") from exc
        config = None
        try:
            config = push_config_from_env()
        except Exception as exc:
            raise ServiceError("La configuración VAPID del servidor no es válida.", 503, "push_not_configured") from exc
        if config is None:
            raise ServiceError("El servidor aún no tiene configuradas las notificaciones push.", 503, "push_not_configured")
        workspace.store.save_push_subscription(
            endpoint=endpoint, p256dh=p256dh, auth=auth_key, lang=body.lang, user_agent=body.user_agent,
        )
        result = _push_status_payload(workspace)
        result.update({"subscribed": True, "language": "en" if body.lang.lower().startswith("en") else "es"})
        return result

    @app.post("/api/push/unsubscribe")
    async def push_unsubscribe(body: PushUnsubscribeBody, workspace: Workspace = Depends(require_workspace_csrf)) -> dict[str, Any]:
        removed = workspace.store.delete_push_subscription(body.endpoint.strip())
        result = _push_status_payload(workspace)
        result.update({"removed": removed})
        return result

    @app.post("/api/push/test")
    async def push_test(body: PushTestBody, workspace: Workspace = Depends(require_workspace_csrf)) -> dict[str, Any]:
        try:
            configured = push_config_from_env() is not None
        except Exception:
            configured = False
        if not configured:
            raise ServiceError("Las notificaciones push aún no están configuradas en el servidor.", 503, "push_not_configured")
        if not workspace.store.push_subscriptions():
            raise ServiceError("Activa primero los avisos en este dispositivo.", 409, "push_not_subscribed")
        report = await asyncio.to_thread(workspace.push.deliver_test, "en" if body.lang.lower().startswith("en") else "es")
        return {"ok": report["sent"] > 0, **report}

    # ------------------------------------------------- users (solo administradores)
    @app.get("/api/users")
    async def list_users(_: dict[str, Any] = Depends(require_admin)) -> dict[str, Any]:
        return {"users": store.list_users()}

    @app.post("/api/users")
    async def create_user(body: CreateUserBody, session: dict[str, Any] = Depends(require_admin_csrf)) -> dict[str, Any]:
        username = auth.validate_username(body.username)
        if body.role not in ("admin", "user"):
            raise ServiceError("Rol no reconocido.", 422, "invalid_role")
        auth.validate_password(body.password, body.confirmation)
        if store.get_user(username) is not None:
            raise ServiceError("Ese nombre de usuario ya está en uso.", 409, "username_taken")
        user_id = store.create_user(
            username, auth.hash_password(body.password), role=body.role, must_change_password=True,
        )
        await workspaces.ensure(user_id)
        store.add_log(
            "info", "users.created",
            f"{session['username']} creó la cuenta {username} ({'administrador' if body.role == 'admin' else 'usuario'}) con espacio aislado.",
        )
        return {"ok": True, "user": next(u for u in store.list_users() if int(u["id"]) == user_id)}

    @app.patch("/api/users/{user_id}")
    async def update_user(
        user_id: int, body: UpdateUserBody, session: dict[str, Any] = Depends(require_admin_csrf)
    ) -> dict[str, Any]:
        target = store.get_user_by_id(user_id)
        if target is None:
            raise ServiceError("Usuario no encontrado.", 404, "user_not_found")
        if body.role is not None and body.role not in ("admin", "user"):
            raise ServiceError("Rol no reconocido.", 422, "invalid_role")
        if body.role is None and body.active is None:
            raise ServiceError("Indica un rol o un estado para actualizar.", 422, "nothing_to_update")
        if user_id == int(session["user_id"]):
            if body.active is False:
                raise ServiceError("No puedes desactivar tu propia cuenta.", 409, "cannot_change_self")
            if body.role is not None and body.role != "admin":
                raise ServiceError("No puedes quitarte tu propio rol de administrador.", 409, "cannot_change_self")
        active_admins = [u for u in store.list_users() if u["role"] == "admin" and u["is_active"]]
        loses_admin = target["role"] == "admin" and bool(target["is_active"]) and (
            (body.role is not None and body.role != "admin") or body.active is False
        )
        if loses_admin and len(active_admins) <= 1:
            raise ServiceError("Debe quedar al menos un administrador activo.", 409, "last_admin")
        store.update_user_access(user_id, role=body.role, active=body.active)
        if body.active is False and workspaces.get_loaded(user_id) is not None:
            workspaces.get_loaded(user_id).store.clear_push_subscriptions()
        changes = []
        if body.role is not None and body.role != target["role"]:
            changes.append(f"rol={body.role}")
        if body.active is not None and bool(body.active) != bool(target["is_active"]):
            changes.append("activada" if body.active else "desactivada (sesiones revocadas)")
        store.add_log("info", "users.updated", f"{session['username']} actualizó a {target['username']}: {', '.join(changes) or 'sin cambios'}.")
        return {"ok": True, "user": next(u for u in store.list_users() if int(u["id"]) == user_id)}

    @app.post("/api/users/{user_id}/reset-password")
    async def reset_user_password(
        user_id: int, body: ResetUserPasswordBody, session: dict[str, Any] = Depends(require_admin_csrf)
    ) -> dict[str, Any]:
        target = store.get_user_by_id(user_id)
        if target is None:
            raise ServiceError("Usuario no encontrado.", 404, "user_not_found")
        if user_id == int(session["user_id"]):
            raise ServiceError("Cambia tu propia contraseña desde «Mi cuenta»; ahí se exige la contraseña actual.", 409, "use_own_password_change")
        auth.validate_password(body.password, body.confirmation)
        store.update_user_password(user_id, auth.hash_password(body.password), must_change_password=True)
        store.add_log("info", "users.password_reset", f"{session['username']} restableció la contraseña de {target['username']}; sus sesiones fueron revocadas y deberá cambiarla al entrar.")
        if workspaces.get_loaded(user_id) is not None:
            workspaces.get_loaded(user_id).store.clear_push_subscriptions()
        return {"ok": True}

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
    async def get_config(ws: Workspace = Depends(require_workspace)) -> dict[str, Any]:
        return ws.service.config_public()

    @app.get("/api/mode")
    async def get_mode(ws: Workspace = Depends(require_workspace)) -> dict[str, Any]:
        return ws.service.mode_public()

    @app.post("/api/mode")
    async def set_mode(body: ModeBody, ws: Workspace = Depends(require_workspace_csrf)) -> dict[str, Any]:
        return ws.service.set_account_mode(body.mode)

    @app.get("/api/real-account")
    async def get_real_account(ws: Workspace = Depends(require_workspace)) -> dict[str, Any]:
        return ws.real_account.status()

    @app.post("/api/real-account/connect")
    async def connect_real_account(body: RealCredentialsBody, ws: Workspace = Depends(require_workspace_csrf)) -> dict[str, Any]:
        # Solo se llaman endpoints GET de Binance. Ninguna ruta de este servicio crea órdenes.
        return await asyncio.to_thread(ws.real_account.connect, body.api_key, body.api_secret)

    @app.post("/api/real-account/refresh")
    async def refresh_real_account(ws: Workspace = Depends(require_workspace_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(ws.real_account.refresh)

    @app.delete("/api/real-account")
    async def disconnect_real_account(ws: Workspace = Depends(require_workspace_csrf)) -> dict[str, Any]:
        return ws.real_account.disconnect()

    # --------------------------------------- OKX cuenta real: SOLO LECTURA
    @app.get("/api/okx-real-account")
    async def get_okx_real_account(ws: Workspace = Depends(require_workspace)) -> dict[str, Any]:
        return ws.okx_real_account.status()

    @app.post("/api/okx-real-account/connect")
    async def connect_okx_real_account(body: OkxCredentialsBody, ws: Workspace = Depends(require_workspace_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(ws.okx_real_account.connect, body.api_key, body.api_secret, body.passphrase)

    @app.post("/api/okx-real-account/refresh")
    async def refresh_okx_real_account(ws: Workspace = Depends(require_workspace_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(ws.okx_real_account.refresh)

    @app.delete("/api/okx-real-account")
    async def disconnect_okx_real_account(ws: Workspace = Depends(require_workspace_csrf)) -> dict[str, Any]:
        return ws.okx_real_account.disconnect()

    # ------------------------------------------------------------ Testnet aislado
    @app.get("/api/testnet")
    async def get_testnet(ws: Workspace = Depends(require_workspace)) -> dict[str, Any]:
        return ws.testnet.status()

    @app.post("/api/testnet/connect")
    async def connect_testnet(body: RealCredentialsBody, ws: Workspace = Depends(require_workspace_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(ws.testnet.connect, body.api_key, body.api_secret)

    @app.post("/api/testnet/refresh")
    async def refresh_testnet(ws: Workspace = Depends(require_workspace_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(ws.testnet.refresh_account)

    @app.delete("/api/testnet")
    async def disconnect_testnet(ws: Workspace = Depends(require_workspace_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(ws.testnet.disconnect)

    @app.patch("/api/testnet/settings")
    async def patch_testnet_settings(body: TestnetSettingsBody, ws: Workspace = Depends(require_workspace_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(ws.testnet.update_settings, daily_loss_limit=body.daily_loss_limit, max_trades_per_day=body.max_trades_per_day)

    @app.post("/api/testnet/start")
    async def start_testnet(ws: Workspace = Depends(require_workspace_csrf)) -> dict[str, Any]:
        if (ws.store.get_meta("execution_provider") or "okx") != "binance":
            raise ServiceError("Binance Testnet está pausado. Cambia el proveedor activo a Binance para volver a usarlo.", 409, "binance_paused")
        if ws.service.position:
            raise ServiceError("Hay una posición Demo abierta. Ciérrala antes de armar Testnet para no operar dos motores a la vez.", 409, "demo_position_open")
        if ws.service.enabled:
            ws.service.stop_bot()
        return await asyncio.to_thread(ws.testnet.start_bot)

    @app.post("/api/testnet/stop")
    async def stop_testnet(ws: Workspace = Depends(require_workspace_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(ws.testnet.stop_bot)

    @app.post("/api/testnet/close-all")
    async def close_all_testnet(body: TestnetCloseBody, ws: Workspace = Depends(require_workspace_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(ws.testnet.close_all, confirmed=body.confirm)

    @app.post("/api/testnet/reconcile")
    async def reconcile_testnet(ws: Workspace = Depends(require_workspace_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(ws.testnet.reconcile)

    # ------------------------------------------------------------ OKX Demo Trading (aislado)
    @app.get("/api/providers")
    async def get_providers(ws: Workspace = Depends(require_workspace)) -> dict[str, Any]:
        active = ws.store.get_meta("execution_provider") or "okx"
        return {"active": active, "providers": [{"id": "okx", "label": "OKX Demo Trading", "active": active == "okx"}, {"id": "binance", "label": "Binance Futures Testnet", "active": active == "binance", "paused": active != "binance"}]}

    @app.post("/api/providers/switch")
    async def switch_provider(body: ProviderBody, ws: Workspace = Depends(require_workspace_csrf)) -> dict[str, Any]:
        if body.provider not in ("okx", "binance"): raise ServiceError("Proveedor no reconocido.", 422, "invalid_provider")
        if ws.testnet.enabled or ws.testnet.position or ws.okx.enabled or ws.okx.position: raise ServiceError("Detén el bot y cierra cualquier posición antes de cambiar de exchange.", 409, "provider_in_use")
        ws.store.set_meta("execution_provider", body.provider)
        ws.store.add_log("info", "provider.switched", f"Proveedor de ejecución activo: {'OKX Demo Trading' if body.provider == 'okx' else 'Binance Futures Testnet'}. Las credenciales guardadas no se borran ni se mezclan.")
        active = ws.store.get_meta("execution_provider") or "okx"
        return {"active": active, "providers": [{"id": "okx", "label": "OKX Demo Trading", "active": active == "okx"}, {"id": "binance", "label": "Binance Futures Testnet", "active": active == "binance", "paused": active != "binance"}]}

    @app.get("/api/okx/snapshots/{snapshot_id}")
    async def get_okx_snapshot(snapshot_id: str, ws: Workspace = Depends(require_workspace)) -> Response:
        row = await asyncio.to_thread(ws.store.okx_entry_snapshot, snapshot_id)
        if not row or len(snapshot_id) > 100: raise HTTPException(404, detail={"code": "snapshot_not_found", "message": "Captura de entrada no encontrada."})
        safe_id = "".join(c for c in str(row["snapshot_id"]) if c.isalnum() or c in "-_")[:80]
        return Response(content=bytes(row["image_svg"]), media_type="image/svg+xml", headers={"Cache-Control": "private, max-age=3600", "Content-Disposition": f'inline; filename="desdibot-entrada-{safe_id}.svg"', "X-Content-Type-Options": "nosniff"})

    @app.get("/api/okx/reviews/{review_id}")
    async def get_okx_review(review_id: str, ws: Workspace = Depends(require_workspace)) -> Response:
        row = await asyncio.to_thread(ws.okx.review, review_id)
        if not row or len(review_id) > 100: raise HTTPException(404, detail={"code": "review_not_found", "message": "Revisión al cierre no encontrada."})
        safe_id = "".join(c for c in str(row["review_id"]) if c.isalnum() or c in "-_")[:80]
        return Response(content=bytes(row["image_svg"]), media_type="image/svg+xml", headers={"Cache-Control": "private, max-age=3600", "Content-Disposition": f'inline; filename="desdibot-revision-{safe_id}.svg"', "X-Content-Type-Options": "nosniff"})
    # ------------------------------------------ Binance USDⓈ-M REAL: DINERO REAL (aislado)
    @app.get("/api/binance-live")
    async def get_binance_live(ws: Workspace = Depends(require_workspace)) -> dict[str, Any]:
        return ws.binance_live.status()

    @app.post("/api/binance-live/connect")
    async def connect_binance_live(body: RealCredentialsBody, ws: Workspace = Depends(require_workspace_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(ws.binance_live.connect, body.api_key, body.api_secret)

    @app.post("/api/binance-live/refresh")
    async def refresh_binance_live(ws: Workspace = Depends(require_workspace_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(ws.binance_live.refresh_account)

    @app.delete("/api/binance-live")
    async def disconnect_binance_live(ws: Workspace = Depends(require_workspace_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(ws.binance_live.disconnect)

    @app.patch("/api/binance-live/settings")
    async def patch_binance_live_settings(body: TestnetSettingsBody, ws: Workspace = Depends(require_workspace_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(ws.binance_live.update_settings, daily_loss_limit=body.daily_loss_limit, max_trades_per_day=body.max_trades_per_day)

    @app.post("/api/binance-live/start")
    async def start_binance_live(body: OkxLiveStartBody, ws: Workspace = Depends(require_workspace_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(ws.binance_live.start_bot, confirm_real=body.confirm_real)

    @app.post("/api/binance-live/stop")
    async def stop_binance_live(ws: Workspace = Depends(require_workspace_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(ws.binance_live.stop_bot)

    @app.post("/api/binance-live/close-all")
    async def close_binance_live(body: TestnetCloseBody, ws: Workspace = Depends(require_workspace_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(ws.binance_live.close_all, confirmed=body.confirm)

    @app.post("/api/binance-live/reconcile")
    async def reconcile_binance_live(ws: Workspace = Depends(require_workspace_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(ws.binance_live.reconcile)

    # ------------------------------------------ OKX Cuenta REAL: DINERO REAL (aislado)
    @app.get("/api/okx-live")
    async def get_okx_live(ws: Workspace = Depends(require_workspace)) -> dict[str, Any]:
        return ws.okx_live.status()

    @app.post("/api/okx-live/connect")
    async def connect_okx_live(body: OkxCredentialsBody, ws: Workspace = Depends(require_workspace_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(ws.okx_live.connect, body.api_key, body.api_secret, body.passphrase)

    @app.post("/api/okx-live/refresh")
    async def refresh_okx_live(ws: Workspace = Depends(require_workspace_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(ws.okx_live.refresh_account)

    @app.delete("/api/okx-live")
    async def disconnect_okx_live(ws: Workspace = Depends(require_workspace_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(ws.okx_live.disconnect)

    @app.patch("/api/okx-live/settings")
    async def patch_okx_live_settings(body: OkxSettingsBody, ws: Workspace = Depends(require_workspace_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(ws.okx_live.update_settings, daily_loss_limit_pct=body.daily_loss_limit_pct, max_losing_trades_per_day=body.max_losing_trades_per_day)

    @app.post("/api/okx-live/start")
    async def start_okx_live(body: OkxLiveStartBody, ws: Workspace = Depends(require_workspace_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(ws.okx_live.start_bot, confirm_real=body.confirm_real)

    @app.post("/api/okx-live/stop")
    async def stop_okx_live(ws: Workspace = Depends(require_workspace_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(ws.okx_live.stop_bot)

    @app.post("/api/okx-live/close-all")
    async def close_okx_live(body: TestnetCloseBody, ws: Workspace = Depends(require_workspace_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(ws.okx_live.close_all, confirmed=body.confirm)

    @app.post("/api/okx-live/reconcile")
    async def reconcile_okx_live(ws: Workspace = Depends(require_workspace_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(ws.okx_live.reconcile)

    @app.get("/api/okx-live/snapshots/{snapshot_id}")
    async def get_okx_live_snapshot(snapshot_id: str, ws: Workspace = Depends(require_workspace)) -> Response:
        row = await asyncio.to_thread(ws.okx_live.snapshot, snapshot_id)
        if not row or len(snapshot_id) > 100: raise HTTPException(404, detail={"code": "snapshot_not_found", "message": "Captura de entrada no encontrada."})
        safe_id = "".join(c for c in str(row["snapshot_id"]) if c.isalnum() or c in "-_")[:80]
        return Response(content=bytes(row["image_svg"]), media_type="image/svg+xml", headers={"Cache-Control": "private, max-age=3600", "Content-Disposition": f'inline; filename="desdibot-real-{safe_id}.svg"', "X-Content-Type-Options": "nosniff"})

    @app.get("/api/okx-live/reviews/{review_id}")
    async def get_okx_live_review(review_id: str, ws: Workspace = Depends(require_workspace)) -> Response:
        row = await asyncio.to_thread(ws.okx_live.review, review_id)
        if not row or len(review_id) > 100: raise HTTPException(404, detail={"code": "review_not_found", "message": "Revisión al cierre no encontrada."})
        safe_id = "".join(c for c in str(row["review_id"]) if c.isalnum() or c in "-_")[:80]
        return Response(content=bytes(row["image_svg"]), media_type="image/svg+xml", headers={"Cache-Control": "private, max-age=3600", "Content-Disposition": f'inline; filename="desdibot-real-revision-{safe_id}.svg"', "X-Content-Type-Options": "nosniff"})

    @app.get("/api/okx")
    async def get_okx(ws: Workspace = Depends(require_workspace)) -> dict[str, Any]:
        data = ws.okx.status(); data["active_provider"] = (ws.store.get_meta("execution_provider") or "okx") == "okx"; return data

    @app.post("/api/okx/connect")
    async def connect_okx(body: OkxCredentialsBody, ws: Workspace = Depends(require_workspace_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(ws.okx.connect, body.api_key, body.api_secret, body.passphrase)

    @app.post("/api/okx/refresh")
    async def refresh_okx(ws: Workspace = Depends(require_workspace_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(ws.okx.refresh_account)

    @app.delete("/api/okx")
    async def disconnect_okx(ws: Workspace = Depends(require_workspace_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(ws.okx.disconnect)

    @app.patch("/api/okx/settings")
    async def patch_okx_settings(body: OkxSettingsBody, ws: Workspace = Depends(require_workspace_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(ws.okx.update_settings, daily_loss_limit_pct=body.daily_loss_limit_pct, max_losing_trades_per_day=body.max_losing_trades_per_day)

    @app.post("/api/okx/start")
    async def start_okx(ws: Workspace = Depends(require_workspace_csrf)) -> dict[str, Any]:
        if (ws.store.get_meta("execution_provider") or "okx") != "okx": raise ServiceError("OKX Demo está pausado porque Binance es el proveedor activo.", 409, "provider_paused")
        if ws.service.position: raise ServiceError("Hay una posición Demo abierta. Ciérrala antes de armar OKX Demo.", 409, "demo_position_open")
        if ws.service.enabled: ws.service.stop_bot()
        return await asyncio.to_thread(ws.okx.start_bot)

    @app.post("/api/okx/stop")
    async def stop_okx(ws: Workspace = Depends(require_workspace_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(ws.okx.stop_bot)

    @app.post("/api/okx/close-all")
    async def close_all_okx(body: TestnetCloseBody, ws: Workspace = Depends(require_workspace_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(ws.okx.close_all, confirmed=body.confirm)

    @app.post("/api/okx/reconcile")
    async def reconcile_okx(ws: Workspace = Depends(require_workspace_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(ws.okx.reconcile)


    # ------------------------------------------------------------ Backtesting histórico (no toca el bot)
    @app.get("/api/backtest/datasets")
    async def get_backtest_datasets(_: dict[str, Any] = Depends(require_user)) -> dict[str, Any]:
        return {"datasets": await asyncio.to_thread(backtest_datasets)}

    @app.post("/api/backtest/run")
    async def post_backtest_run(body: dict[str, Any], _: dict[str, Any] = Depends(require_csrf)) -> dict[str, Any]:
        return await asyncio.to_thread(run_backtest, body)

    @app.post("/api/backtest/apply")
    async def post_backtest_apply(body: BacktestApplyBody, ws: Workspace = Depends(require_workspace_csrf)) -> dict[str, Any]:
        try:
            tested = validate_config(body.params)
        except ConfigError as exc:
            raise ServiceError(f"Los parámetros del backtest no son válidos: {exc.message}", 422, "invalid_backtest_params")
        current = ws.store.latest_config_info()["config"]
        capital_not_copied = float(tested["capital"]) != float(current["capital"])
        # El capital inicial solo siembra la simulación. En OKX/Binance el
        # tamaño usa el saldo real de la cuenta; el capital paper no se toca.
        proposed = {**tested, "capital": current["capital"]}
        changes = {key: value for key, value in proposed.items() if value != current[key]}
        public = ws.service.config_public()
        active = _active_execution_accounts(ws)
        if not changes:
            return {**public, "applied": False, "changed_keys": [], "capital_not_copied": capital_not_copied, "active_accounts": active}
        blocked = _blocked_market_executors(ws, changes)
        if blocked:
            raise ServiceError(
                "Para cambiar el par o la temporalidad hay que detener las entradas y cerrar la posición en " + ", ".join(blocked) + ".",
                409,
                "testnet_market_locked",
            )
        result = await ws.service.update_config(changes, source="backtest")
        return {
            **result,
            "applied": True,
            "changed_keys": sorted(changes),
            "capital_not_copied": capital_not_copied,
            "active_accounts": active,
        }

    @app.patch("/api/config")
    async def patch_config(body: ConfigPatch, ws: Workspace = Depends(require_workspace_csrf)) -> dict[str, Any]:
        blocked = _blocked_market_executors(ws, body.changes)
        if blocked:
            raise ServiceError("Para cambiar el par o la temporalidad hay que detener las entradas y cerrar la posición en " + ", ".join(blocked) + ".", 409, "testnet_market_locked")
        return await ws.service.update_config(body.changes)

    @app.get("/api/state")
    async def get_state(ws: Workspace = Depends(require_workspace)) -> dict[str, Any]:
        return ws.service.snapshot()

    @app.get("/api/trades")
    async def get_trades(limit: int = Query(default=100, ge=1, le=500), ws: Workspace = Depends(require_workspace)) -> dict[str, Any]:
        rows = []
        for raw in ws.store.trades(limit):
            row = ws.service._public_trade(raw)
            row["config"] = json.loads(raw["config_json"])
            rows.append(row)
        return {"trades": rows, "stats": ws.store.all_trade_stats()}

    @app.get("/api/logs")
    async def get_logs(limit: int = Query(default=100, ge=1, le=1000), ws: Workspace = Depends(require_workspace)) -> dict[str, Any]:
        return {"logs": ws.store.logs(limit)}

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
    async def control_start(ws: Workspace = Depends(require_workspace_csrf)) -> dict[str, Any]:
        if ws.testnet.enabled or ws.testnet.position:
            raise ServiceError("Testnet está armado o tiene una posición. Detén Testnet antes de iniciar el bot Demo.", 409, "testnet_active")
        if ws.okx.enabled or ws.okx.position:
            raise ServiceError("OKX Demo está armado o tiene una posición. Detén OKX antes de iniciar el bot Demo.", 409, "okx_active")
        return ws.service.start_bot()

    @app.post("/api/control/stop")
    async def control_stop(ws: Workspace = Depends(require_workspace_csrf)) -> dict[str, Any]:
        return ws.service.stop_bot()

    @app.post("/api/control/close-all")
    async def control_close_all(ws: Workspace = Depends(require_workspace_csrf)) -> dict[str, Any]:
        return ws.service.close_all("Manual")

    @app.post("/api/control/reset-account")
    async def control_reset(body: ResetBody, ws: Workspace = Depends(require_workspace_csrf)) -> dict[str, Any]:
        return ws.service.reset_account(body.initial_capital)

    # -------------------------------------------------------------------- SSE
    @app.get("/api/stream")
    async def stream(request: Request, ws: Workspace = Depends(require_workspace)) -> StreamingResponse:
        svc = ws.service

        async def generate() -> AsyncIterator[str]:
            q = svc.hub.subscribe()
            try:
                yield "retry: 2000\n\n"
                snapshot = svc.snapshot()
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
                svc.hub.unsubscribe(q)

        return StreamingResponse(
            generate(), media_type="text/event-stream",
            headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"},
        )

    # ------------------------------------------------------------ static/PWA
    @app.get("/en", include_in_schema=False)
    @app.get("/en/", include_in_schema=False)
    async def english_index() -> Response:
        """Misma PWA; el idioma inglés se activa por la ruta /en."""
        return Response(content=(STATIC_DIR / "index.html").read_bytes(), media_type="text/html", headers={"Cache-Control": "no-cache"})

    if STATIC_DIR.exists():
        app.mount("/", StaticFiles(directory=str(STATIC_DIR), html=True), name="static")
    return app
