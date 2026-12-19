"""Autenticación local de un único usuario, sin dependencias externas."""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
import time
from typing import Any

from .storage import Storage

SESSION_COOKIE = "smc_session"
SESSION_DAYS = int(os.environ.get("SMC_SESSION_DAYS", "30"))


class PasswordError(ValueError):
    pass


def validate_password(password: str, confirmation: str | None = None) -> None:
    if not isinstance(password, str) or len(password) < 10:
        raise PasswordError("La contraseña debe tener al menos 10 caracteres.")
    if len(password) > 128:
        raise PasswordError("La contraseña no puede superar 128 caracteres.")
    if confirmation is not None and password != confirmation:
        raise PasswordError("Las contraseñas no coinciden.")
    if not any(c.isalpha() for c in password) or not any(c.isdigit() for c in password):
        raise PasswordError("Usa al menos una letra y un número.")
    if password.lower() in {"1234567890", "password12", "qwerty12345", "administrador1"}:
        raise PasswordError("Elige una contraseña menos predecible.")


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    n, r, p = 2**14, 8, 1
    dk = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=n, r=r, p=p, dklen=32)
    return f"scrypt${n}${r}${p}${base64.b64encode(salt).decode()}${base64.b64encode(dk).decode()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt_b64, dk_b64 = stored.split("$")
        if scheme != "scrypt":
            return False
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(dk_b64)
        actual = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=int(n), r=int(r), p=int(p), dklen=len(expected))
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_session(store: Storage, user_id: int) -> dict[str, Any]:
    token = secrets.token_urlsafe(32)
    csrf = secrets.token_urlsafe(24)
    expires = int(time.time() * 1000) + SESSION_DAYS * 86400 * 1000
    store.add_session(token_hash(token), user_id, csrf, expires)
    return {"token": token, "csrf": csrf, "expires_at": expires}


def session_from_token(store: Storage, token: str | None) -> dict[str, Any] | None:
    if not token:
        return None
    return store.get_session(token_hash(token))

