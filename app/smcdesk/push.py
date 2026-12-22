"""Notificaciones Web Push (VAPID + RFC 8291) para DesDiBot.

El teléfono recibe únicamente avisos; las credenciales de exchange, la órdenes
y el estado del bot siguen viviendo exclusivamente en Railway. Las claves
privadas VAPID se leen del entorno y nunca se devuelven al cliente.
"""
from __future__ import annotations

import base64
from dataclasses import dataclass
import hashlib
import hmac
import json
import os
import queue
import struct
import threading
import time
from typing import Any, Callable, Iterable
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .storage import now_ms

VAPID_PRIVATE_ENV = "DESDIBOT_VAPID_PRIVATE_KEY"
VAPID_SUBJECT_ENV = "DESDIBOT_VAPID_SUBJECT"
DEFAULT_VAPID_SUBJECT = "https://desdibot-production.up.railway.app"

# Solo destinos de los servicios push reales. Se rechaza cualquier URL arbitraria
# para que una sesión comprometida no convierta al backend en un SSRF.
ALLOWED_PUSH_HOSTS = (
    "fcm.googleapis.com",
    "android.googleapis.com",
    "updates.push.services.mozilla.com",
    "push.services.mozilla.com",
    "web.push.apple.com",
    "notify.windows.com",
)
MAX_SUBSCRIPTIONS = 12
MAX_ENDPOINT_CHARS = 2048
MAX_PAYLOAD_BYTES = 3000


def b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def b64url_decode(value: str) -> bytes:
    if not isinstance(value, str) or not value or len(value) > 4096:
        raise ValueError("valor base64url inválido")
    try:
        return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
    except Exception as exc:  # binascii.Error / ValueError
        raise ValueError("valor base64url inválido") from exc


def generate_vapid_keys() -> tuple[str, str]:
    """Devuelve (clave_privada_b64url, clave_pública_b64url) para configurar Railway."""
    private = ec.generate_private_key(ec.SECP256R1())
    raw_private = private.private_numbers().private_value.to_bytes(32, "big")
    public = private.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    return b64url_encode(raw_private), b64url_encode(public)


@dataclass(frozen=True)
class PushConfig:
    private_key: ec.EllipticCurvePrivateKey
    subject: str
    public_key: str


def push_config_from_env(env: dict[str, str] | None = None) -> PushConfig | None:
    source = os.environ if env is None else env
    raw_private = str(source.get(VAPID_PRIVATE_ENV) or "").strip()
    if not raw_private:
        return None
    key_bytes = b64url_decode(raw_private)
    if len(key_bytes) != 32:
        raise ValueError("DESDIBOT_VAPID_PRIVATE_KEY debe contener 32 bytes en base64url")
    private = ec.derive_private_key(int.from_bytes(key_bytes, "big"), ec.SECP256R1())
    subject = str(source.get(VAPID_SUBJECT_ENV) or DEFAULT_VAPID_SUBJECT).strip()
    if not (subject.startswith("https://") or subject.startswith("mailto:")):
        raise ValueError("DESDIBOT_VAPID_SUBJECT debe ser https:// o mailto:")
    public = b64url_encode(private.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint))
    return PushConfig(private_key=private, subject=subject, public_key=public)


def validate_subscription(endpoint: str, p256dh: str, auth: str) -> tuple[str, str, str]:
    """Valida una suscripción antes de almacenarla o enviarle datos."""
    endpoint = str(endpoint or "").strip()
    if not endpoint or len(endpoint) > MAX_ENDPOINT_CHARS or any(ch.isspace() or ord(ch) < 32 for ch in endpoint):
        raise ValueError("La suscripción no tiene un endpoint válido.")
    parsed = urlsplit(endpoint)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or not host or parsed.username or parsed.password or parsed.fragment:
        raise ValueError("El servicio de notificaciones debe usar HTTPS.")
    try:
        port = parsed.port
    except ValueError as exc:
        raise ValueError("El puerto del servicio de notificaciones no es válido.") from exc
    if port not in (None, 443):
        raise ValueError("El servicio de notificaciones debe usar el puerto HTTPS estándar.")
    if not any(host == allowed or host.endswith("." + allowed) for allowed in ALLOWED_PUSH_HOSTS):
        raise ValueError("El endpoint de notificaciones pertenece a un servicio no admitido.")
    try:
        public_raw = b64url_decode(str(p256dh or ""))
        auth_raw = b64url_decode(str(auth or ""))
        if len(public_raw) != 65 or public_raw[0] != 4:
            raise ValueError("p256dh inválido")
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), public_raw)
        if len(auth_raw) != 16:
            raise ValueError("auth inválido")
    except Exception as exc:
        raise ValueError("Las claves de la suscripción push no son válidas.") from exc
    return endpoint, b64url_encode(public_raw), b64url_encode(auth_raw)


def _hkdf_expand(prk: bytes, info: bytes, length: int) -> bytes:
    result = b""
    block = b""
    counter = 1
    while len(result) < length:
        block = hmac.new(prk, block + info + bytes([counter]), hashlib.sha256).digest()
        result += block
        counter += 1
    return result[:length]


def encrypt_web_push(payload: bytes, p256dh: str, auth: str, *, record_size: int = 4096) -> bytes:
    """Cifra una única carga RFC 8291 en un cuerpo `aes128gcm` interoperable."""
    if len(payload) > MAX_PAYLOAD_BYTES:
        raise ValueError("El aviso push es demasiado largo.")
    ua_raw = b64url_decode(p256dh)
    auth_raw = b64url_decode(auth)
    if len(ua_raw) != 65 or len(auth_raw) != 16:
        raise ValueError("Suscripción push con formato inválido.")
    user_agent_public = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_raw)
    ephemeral = ec.generate_private_key(ec.SECP256R1())
    shared = ephemeral.exchange(ec.ECDH(), user_agent_public)
    as_public = ephemeral.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    salt = os.urandom(16)
    # RFC 8291 §3.4: IKM liga el secreto ECDH con ambas claves públicas.
    prk_key = hmac.new(auth_raw, shared, hashlib.sha256).digest()
    ikm = _hkdf_expand(prk_key, b"WebPush: info\x00" + ua_raw + as_public, 32)
    prk = hmac.new(salt, ikm, hashlib.sha256).digest()
    cek = _hkdf_expand(prk, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = _hkdf_expand(prk, b"Content-Encoding: nonce\x00", 12)
    encrypted = AESGCM(cek).encrypt(nonce, payload + b"\x02", None)
    header = salt + struct.pack(">I", record_size) + bytes([len(as_public)]) + as_public
    return header + encrypted


def _b64json(value: dict[str, Any]) -> str:
    return b64url_encode(json.dumps(value, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))


def vapid_authorization(endpoint: str, config: PushConfig, *, now: int | None = None) -> str:
    parsed = urlsplit(endpoint)
    audience = f"{parsed.scheme}://{parsed.netloc}"
    issued = int(time.time() if now is None else now)
    header = _b64json({"typ": "JWT", "alg": "ES256"})
    claims = _b64json({"aud": audience, "exp": issued + 12 * 3600, "sub": config.subject})
    signing_input = f"{header}.{claims}".encode("ascii")
    der = config.private_key.sign(signing_input, ec.ECDSA(hashes.SHA256()))
    r, s = decode_dss_signature(der)
    signature = b64url_encode(r.to_bytes(32, "big") + s.to_bytes(32, "big"))
    return f"vapid t={header}.{claims}.{signature}, k={config.public_key}"


def send_web_push(subscription: dict[str, Any], payload: bytes, config: PushConfig, *, ttl: int = 43200, urgency: str = "high", timeout: int = 10) -> dict[str, Any]:
    """Envía una notificación. Devuelve un resultado saneado (sin endpoint)."""
    endpoint = str(subscription.get("endpoint") or "")
    try:
        body = encrypt_web_push(payload, str(subscription.get("p256dh") or ""), str(subscription.get("auth") or ""))
        request = Request(endpoint, data=body, method="POST", headers={
            "Authorization": vapid_authorization(endpoint, config),
            "Content-Encoding": "aes128gcm",
            "Content-Type": "application/octet-stream",
            "TTL": str(max(0, int(ttl))),
            "Urgency": urgency if urgency in ("very-low", "low", "normal", "high") else "normal",
        })
        with urlopen(request, timeout=timeout) as response:
            status = int(getattr(response, "status", 201))
            return {"ok": 200 <= status < 300, "status": status, "expired": False, "error": "" if 200 <= status < 300 else f"HTTP {status}"}
    except HTTPError as exc:
        status = int(exc.code)
        return {"ok": False, "status": status, "expired": status in (404, 410), "error": f"HTTP {status}"}
    except (URLError, TimeoutError, OSError, ValueError) as exc:
        return {"ok": False, "status": 0, "expired": False, "error": f"{type(exc).__name__}: {getattr(exc, 'reason', exc)}"[:240]}


_PLATFORMS = {
    "okx": ("OKX Demo", "OKX Demo"),
    "okx_live": ("OKX Real", "OKX Real"),
    "testnet": ("Binance Testnet", "Binance Testnet"),
    "binance_live": ("Binance Real", "Binance Real"),
}


def _event_kind(event: str) -> tuple[str, str, str] | None:
    prefix, _, action = event.partition(".")
    platforms = _PLATFORMS.get(prefix)
    if not platforms or not action:
        return None
    if action == "trade_open":
        return "trade_open", platforms[0], platforms[1]
    if action == "trade_close":
        return "trade_close", platforms[0], platforms[1]
    if action == "blocked":
        return "blocked", platforms[0], platforms[1]
    if action == "protection_lost":
        return "protection_lost", platforms[0], platforms[1]
    if action in ("entry_failed", "time_exit_failed"):
        return "error", platforms[0], platforms[1]
    return None


def notification_for_log(record: dict[str, Any], language: str = "es") -> dict[str, Any] | None:
    event = str(record.get("event") or "")
    info = _event_kind(event)
    if info is None:
        return None
    kind, venue_es, venue_en = info
    en = str(language).lower().startswith("en")
    title_map = {
        "trade_open": ("Orden ejecutada", "Order executed"),
        "trade_close": ("Posición cerrada", "Position closed"),
        "blocked": ("DesDiBot bloqueado", "DesDiBot blocked"),
        "protection_lost": ("Protección perdida", "Protection lost"),
        "error": ("Alerta de ejecución", "Execution alert"),
    }
    title = f"{title_map[kind][1 if en else 0]} · {venue_en if en else venue_es}"
    message = str(record.get("message") or "").strip()
    if en:
        # Los mensajes operativos se generan en español; se conserva el detalle
        # trazable y se traduce el encabezado de la notificación.
        message = message or title
    view = "okx" if event.startswith("okx") else "testnet"
    url = f"/en#{view}" if en else f"/#{view}"
    high = kind in ("trade_open", "trade_close", "blocked", "protection_lost")
    return {
        "title": title[:120],
        "body": message[:900],
        "tag": f"desdibot-{event.replace('.', '-')}",
        "url": url,
        "icon": "/icons/icon-192.png",
        "badge": "/icons/icon-192.png",
        "timestamp": int(record.get("ts") or now_ms()),
        "requireInteraction": high,
        "renotify": high,
        "data": {"event": event, "log_id": record.get("id")},
    }


def test_notification(language: str = "es") -> dict[str, Any]:
    en = str(language).lower().startswith("en")
    return {
        "title": "DesDiBot · Prueba de avisos" if not en else "DesDiBot · Notification test",
        "body": ("Los avisos Web Push están activos. Recibirás aquí las entradas, cierres y alertas del bot." if not en
                 else "Web Push notifications are active. You will receive entries, closes and bot alerts here."),
        "tag": f"desdibot-test-{now_ms()}",
        "url": "/en#dashboard" if en else "/#dashboard",
        "icon": "/icons/icon-192.png", "badge": "/icons/icon-192.png",
        "timestamp": now_ms(), "requireInteraction": False, "renotify": False, "data": {"event": "push.test"},
    }


class PushNotifier:
    """Despacha los avisos en un hilo propio; nunca bloquea el bucle de trading."""

    def __init__(self, store: Any, *, sender: Callable[..., dict[str, Any]] = send_web_push,
                 config_provider: Callable[[], PushConfig | None] = push_config_from_env) -> None:
        self.store = store
        self.sender = sender
        self.config_provider = config_provider
        self._queue: queue.Queue[Any] = queue.Queue(maxsize=256)
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._closed = False
        store.register_log_hook(self._on_log)

    def _on_log(self, record: dict[str, Any]) -> None:
        if self._closed or notification_for_log(record) is None:
            return
        try:
            if self.config_provider() is None or not self.store.push_subscriptions():
                return
            self._queue.put_nowait(("log", record))
        except queue.Full:
            return
        except Exception:
            return
        self._ensure_worker()

    def _ensure_worker(self) -> None:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._thread = threading.Thread(target=self._run, name="desdibot-webpush", daemon=True)
            self._thread.start()

    def _run(self) -> None:
        while True:
            item = self._queue.get()
            try:
                if item is None:
                    return
                kind, value = item
                if kind == "log":
                    self._deliver_log(value)
                elif kind == "payload":
                    self._deliver_payload(value)
            except Exception:
                # Un aviso fallido no puede afectar la ejecución del bot.
                pass

    def _deliver_one(self, subscription: dict[str, Any], payload: dict[str, Any], config: PushConfig) -> dict[str, Any]:
        body = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        result = self.sender(subscription, body, config)
        try:
            if result.get("ok"):
                self.store.mark_push_delivery(int(subscription["id"]), True)
            elif result.get("expired"):
                self.store.delete_push_subscription_by_id(int(subscription["id"]))
            else:
                self.store.mark_push_delivery(int(subscription["id"]), False, str(result.get("error") or "Error de envío")[:240])
        except Exception:
            pass
        return result

    def _deliver_log(self, record: dict[str, Any]) -> dict[str, int]:
        config = self.config_provider()
        if config is None:
            return {"sent": 0, "failed": 0, "expired": 0}
        stats = {"sent": 0, "failed": 0, "expired": 0}
        for sub in self.store.push_subscriptions():
            payload = notification_for_log(record, str(sub.get("lang") or "es"))
            if payload is None:
                continue
            result = self._deliver_one(sub, payload, config)
            stats["sent" if result.get("ok") else "expired" if result.get("expired") else "failed"] += 1
        return stats

    def _deliver_payload(self, payload: dict[str, Any]) -> dict[str, int]:
        config = self.config_provider()
        stats = {"sent": 0, "failed": 0, "expired": 0}
        if config is None:
            return stats
        for sub in self.store.push_subscriptions():
            result = self._deliver_one(sub, payload, config)
            stats["sent" if result.get("ok") else "expired" if result.get("expired") else "failed"] += 1
        return stats

    def enqueue_payload(self, payload: dict[str, Any]) -> None:
        if self._closed:
            return
        self._queue.put_nowait(("payload", payload))
        self._ensure_worker()

    def deliver_test(self, language: str = "es") -> dict[str, int]:
        if self.config_provider() is None:
            return {"sent": 0, "failed": 0, "expired": 0}
        return self._deliver_payload(test_notification(language))

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            thread = self._thread
            try:
                self._queue.put_nowait(None)
            except queue.Full:
                pass
        if thread is not None and thread.is_alive():
            thread.join(timeout=1.5)
