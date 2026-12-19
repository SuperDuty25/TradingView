"""Cifrado de credenciales de DesDiBot.

- Local Windows: Windows DPAPI del usuario actual (retrocompatible con filas antiguas).
- Nube/Linux o Windows con ``DESDIBOT_VAULT_KEY``: Fernet (AES-128-CBC + HMAC-SHA256).
  La clave maestra se inyecta como variable de entorno/secret y nunca se guarda en SQLite.
"""
from __future__ import annotations

import ctypes
import os

from cryptography.fernet import Fernet, InvalidToken

ENV_KEY = "DESDIBOT_VAULT_KEY"
_MAGIC = b"DBF1:"


class VaultError(RuntimeError):
    pass


if os.name == "nt":
    from ctypes import wintypes

    class _DataBlob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_ubyte))]


def _fernet() -> Fernet | None:
    raw = os.environ.get(ENV_KEY, "").strip()
    if not raw:
        return None
    try:
        return Fernet(raw.encode("ascii"))
    except Exception as exc:
        raise VaultError("DESDIBOT_VAULT_KEY no es una clave Fernet válida. Genera una con Fernet.generate_key() o elimina la variable en tu PC local.") from exc


def vault_info() -> dict[str, str]:
    """Estado no sensible del backend de cifrado, para diagnóstico y UI."""
    if os.environ.get(ENV_KEY, "").strip(): return {"backend": "fernet_env", "label": "Clave maestra de entorno (portable)"}
    if os.name == "nt": return {"backend": "dpapi", "label": "Windows DPAPI (equipo/usuario actual)"}
    return {"backend": "unavailable", "label": "Sin cifrado configurado: define DESDIBOT_VAULT_KEY"}


def _api():
    if os.name != "nt":
        raise VaultError("El almacén local Windows DPAPI no está disponible en este sistema. Define DESDIBOT_VAULT_KEY para usar el cifrado portable.")
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    crypt32.CryptProtectData.argtypes = [ctypes.POINTER(_DataBlob), wintypes.LPCWSTR, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_DataBlob)]
    crypt32.CryptProtectData.restype = wintypes.BOOL
    crypt32.CryptUnprotectData.argtypes = [ctypes.POINTER(_DataBlob), ctypes.POINTER(wintypes.LPWSTR), ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_DataBlob)]
    crypt32.CryptUnprotectData.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p
    return crypt32, kernel32


def protect(plaintext: str) -> bytes:
    """Cifra texto. Si hay clave de entorno usa formato portable; si no, DPAPI en Windows."""
    if not isinstance(plaintext, str): raise VaultError("La credencial debe ser texto.")
    f = _fernet()
    if f is not None:
        return _MAGIC + f.encrypt(plaintext.encode("utf-8"))
    crypt32, kernel32 = _api()
    raw = plaintext.encode("utf-8")
    buffer = (ctypes.c_ubyte * len(raw)).from_buffer_copy(raw)
    source = _DataBlob(len(raw), buffer)
    target = _DataBlob()
    if not crypt32.CryptProtectData(ctypes.byref(source), "DesDiBot API credential", None, None, None, 0x1, ctypes.byref(target)):
        raise VaultError("Windows DPAPI no pudo cifrar la credencial.")
    try:
        return ctypes.string_at(target.pbData, target.cbData)
    finally:
        kernel32.LocalFree(target.pbData)


def unprotect(ciphertext: bytes) -> str:
    """Descifra formato Fernet portable o, en Windows, una fila DPAPI anterior."""
    if not ciphertext: raise VaultError("Credencial cifrada vacía.")
    ciphertext = bytes(ciphertext)
    if ciphertext.startswith(_MAGIC):
        f = _fernet()
        if f is None: raise VaultError("Esta credencial usa cifrado portable. Define DESDIBOT_VAULT_KEY con la misma clave usada al cifrarla.")
        try:
            return f.decrypt(ciphertext[len(_MAGIC):]).decode("utf-8")
        except InvalidToken as exc:
            raise VaultError("DESDIBOT_VAULT_KEY no coincide con la clave que cifró esta credencial.") from exc
        except (UnicodeDecodeError, ValueError) as exc:
            raise VaultError("La credencial portable está dañada.") from exc
    crypt32, kernel32 = _api()
    buffer = (ctypes.c_ubyte * len(ciphertext)).from_buffer_copy(ciphertext)
    source = _DataBlob(len(ciphertext), buffer)
    target = _DataBlob()
    if not crypt32.CryptUnprotectData(ctypes.byref(source), None, None, None, None, 0x1, ctypes.byref(target)):
        raise VaultError("No se pudo descifrar la credencial. En Windows debe hacerse con el mismo usuario; en la nube configura DESDIBOT_VAULT_KEY o vuelve a conectar la cuenta.")
    try:
        return ctypes.string_at(target.pbData, target.cbData).decode("utf-8")
    finally:
        kernel32.LocalFree(target.pbData)