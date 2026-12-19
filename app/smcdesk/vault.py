"""Cifrado local de credenciales con Windows DPAPI (ámbito del usuario actual)."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import os


class VaultError(RuntimeError):
    pass


class _DataBlob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_ubyte))]


def _api():
    if os.name != "nt":
        raise VaultError("El almacén seguro de esta versión usa Windows DPAPI y requiere Windows.")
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
    crypt32, kernel32 = _api()
    if not ciphertext:
        raise VaultError("Credencial cifrada vacía.")
    buffer = (ctypes.c_ubyte * len(ciphertext)).from_buffer_copy(ciphertext)
    source = _DataBlob(len(ciphertext), buffer)
    target = _DataBlob()
    if not crypt32.CryptUnprotectData(ctypes.byref(source), None, None, None, None, 0x1, ctypes.byref(target)):
        raise VaultError("Windows DPAPI no pudo descifrar la credencial. Debe hacerse con el mismo usuario de Windows; vuelve a conectar la cuenta.")
    try:
        return ctypes.string_at(target.pbData, target.cbData).decode("utf-8")
    finally:
        kernel32.LocalFree(target.pbData)

