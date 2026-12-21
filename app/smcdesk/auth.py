"""Autenticación local multiusuario: scrypt, sesiones y validación de identidad."""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re
import secrets
import time
from typing import Any

from .storage import Storage

SESSION_COOKIE = "smc_session"
SESSION_DAYS = int(os.environ.get("SMC_SESSION_DAYS", "30"))
USERNAME_RE = re.compile(r"^[a-z0-9](?:[a-z0-9._-]{1,30}[a-z0-9])$")


class PasswordError(ValueError):
    pass


class UsernameError(ValueError):
    pass


def normalize_username(username: str) -> str:
    """Los nombres de usuario se guardan y comparan en minúsculas, sin espacios laterales."""
    if not isinstance(username, str):
        return ""
    return username.strip().lower()


def validate_username(username: str) -> str:
    clean = normalize_username(username)
    if not clean:
        raise UsernameError("Escribe un nombre de usuario.")
    if not USERNAME_RE.fullmatch(clean):
        raise UsernameError(
            "El usuario debe tener entre 3 y 32 caracteres: empieza y termina con letra o número; "
            "puede incluir punto, guion o guion bajo."
        )
    return clean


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


# Se usa cuando el usuario no existe para que el tiempo de respuesta no revele
# qué nombres están registrados.
DUMMY_PASSWORD_HASH = hash_password("DesDiBotNoExiste2026!")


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
