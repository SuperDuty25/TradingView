from __future__ import annotations

import base64
import hashlib
import hmac
import json
import threading
import time

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from smcdesk.push import (
    PushNotifier,
    b64url_decode,
    b64url_encode,
    encrypt_web_push,
    generate_vapid_keys,
    notification_for_log,
    push_config_from_env,
    validate_subscription,
    vapid_authorization,
)
from smcdesk.storage import Storage


def _receiver():
    private = ec.generate_private_key(ec.SECP256R1())
    public = private.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    auth = b64url_encode(b"0123456789abcdef")
    return private, public, b64url_encode(public), auth


def _decrypt(body: bytes, private, ua_public: bytes, auth_b64: str) -> bytes:
    assert len(body) > 86
    salt, record_size, id_len = body[:16], int.from_bytes(body[16:20], "big"), body[20]
    as_public = body[21:21 + id_len]
    ciphertext = body[21 + id_len:]
    shared = private.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), as_public))
    # Implementación independiente con HKDF de cryptography para contrastar constantes RFC 8291.
    from cryptography.hazmat.primitives.kdf.hkdf import HKDFExpand
    auth = b64url_decode(auth_b64)
    prk_key = hmac.new(auth, shared, hashlib.sha256).digest()
    ikm = HKDFExpand(algorithm=hashes.SHA256(), length=32, info=b"WebPush: info\x00" + ua_public + as_public).derive(prk_key)
    prk = hmac.new(salt, ikm, hashlib.sha256).digest()
    cek = HKDFExpand(algorithm=hashes.SHA256(), length=16, info=b"Content-Encoding: aes128gcm\x00").derive(prk)
    nonce = HKDFExpand(algorithm=hashes.SHA256(), length=12, info=b"Content-Encoding: nonce\x00").derive(prk)
    plain = AESGCM(cek).decrypt(nonce, ciphertext, None)
    assert record_size == 4096 and plain.endswith(b"\x02")
    return plain[:-1]


def test_rfc8291_encrypt_roundtrip_and_tamper_rejected():
    private, public, p256dh, auth = _receiver()
    payload = json.dumps({"title": "Orden ejecutada · OKX Demo", "body": "Entrada protegida ✓"}, ensure_ascii=False).encode()
    body = encrypt_web_push(payload, p256dh, auth)
    assert body[:16] != body[21:37] and _decrypt(body, private, public, auth) == payload
    with pytest.raises(Exception):
        _decrypt(body[:-1] + bytes([body[-1] ^ 1]), private, public, auth)
    with pytest.raises(ValueError):
        encrypt_web_push(b"x" * 3001, p256dh, auth)


def test_subscription_validation_rejects_ssrf_and_bad_keys():
    _, public, p256dh, auth = _receiver()
    endpoint = validate_subscription("https://fcm.googleapis.com/fcm/send/real-looking-token", p256dh, auth)[0]
    assert endpoint.startswith("https://fcm.googleapis.com/")
    for bad in (
        "http://fcm.googleapis.com/fcm/send/x", "https://127.0.0.1/push", "https://evil.example/fcm.googleapis.com",
        "https://user@fcm.googleapis.com/fcm/send/x", "https://fcm.googleapis.com.evil.example/x", "https://fcm.googleapis.com:8443/fcm/send/x",
    ):
        with pytest.raises(ValueError):
            validate_subscription(bad, p256dh, auth)
    with pytest.raises(ValueError):
        validate_subscription("https://fcm.googleapis.com/fcm/send/x", b64url_encode(b"short"), auth)
    with pytest.raises(ValueError):
        validate_subscription("https://fcm.googleapis.com/fcm/send/x", p256dh, b64url_encode(b"too-short"))
    assert validate_subscription("https://web.push.apple.com/QG-test", p256dh, auth)[0].startswith("https://web.push.apple.com/")


def test_vapid_jwt_es256_signature_and_public_key(monkeypatch):
    private_b64, public_b64 = generate_vapid_keys()
    monkeypatch.setenv("DESDIBOT_VAPID_PRIVATE_KEY", private_b64)
    monkeypatch.setenv("DESDIBOT_VAPID_SUBJECT", "https://example.test")
    config = push_config_from_env()
    assert config is not None and config.public_key == public_b64
    assert push_config_from_env({"DESDIBOT_VAPID_PRIVATE_KEY": private_b64}).subject == "https://desdibot.com"
    auth = vapid_authorization("https://fcm.googleapis.com/fcm/send/token-secreto", config, now=1797900000)
    assert auth.startswith("vapid t=") and auth.endswith(", k=" + public_b64)
    token = auth.split("t=", 1)[1].split(", k=", 1)[0]
    header_b64, claims_b64, signature_b64 = token.split(".")
    header, claims = json.loads(b64url_decode(header_b64)), json.loads(b64url_decode(claims_b64))
    assert header == {"typ": "JWT", "alg": "ES256"}
    assert claims == {"aud": "https://fcm.googleapis.com", "exp": 1797900000 + 12 * 3600, "sub": "https://example.test"}
    raw = b64url_decode(signature_b64)
    assert len(raw) == 64
    public = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), b64url_decode(public_b64))
    public.verify(encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big")), f"{header_b64}.{claims_b64}".encode(), ec.ECDSA(hashes.SHA256()))
    # La clave privada nunca forma parte de la respuesta pública.
    assert private_b64 not in auth and private_b64 not in public_b64


def test_notification_mapping_titles_and_requested_events():
    expected = {
        "okx.trade_open": "Orden ejecutada · OKX Demo", "okx.trade_close": "Posición cerrada · OKX Demo",
        "okx_live.trade_open": "Orden ejecutada · OKX Real", "okx_live.trade_close": "Posición cerrada · OKX Real",
        "testnet.trade_open": "Orden ejecutada · Binance Testnet", "binance_live.trade_close": "Posición cerrada · Binance Real",
        "okx.blocked": "DesDiBot bloqueado · OKX Demo", "binance_live.protection_lost": "Protección perdida · Binance Real",
    }
    for event, title in expected.items():
        payload = notification_for_log({"id": 1, "ts": 1797900000000, "event": event, "message": "Detalle confirmado."})
        assert payload is not None and payload["title"] == title and payload["body"] == "Detalle confirmado."
        assert payload["tag"].startswith("desdibot-") and payload["timestamp"] == 1797900000000
    assert notification_for_log({"event": "okx.account_refreshed", "message": "x"}) is None
    assert notification_for_log({"event": "testnet.signal_skipped", "message": "x"}) is None
    english = notification_for_log({"id": 2, "ts": 1, "event": "okx.trade_close", "message": "Detalle"}, "en")
    assert english is not None and english["title"] == "Position closed · OKX Demo" and english["url"] == "/en#okx"


def test_log_hook_dispatches_only_to_subscribed_devices_and_cleans_expired(tmp_path):
    store = Storage(tmp_path / "push.sqlite3")
    _, _, p256dh, auth = _receiver()
    store.save_push_subscription(endpoint="https://fcm.googleapis.com/fcm/send/token-uno", p256dh=p256dh, auth=auth)
    config = push_config_from_env({"DESDIBOT_VAPID_PRIVATE_KEY": generate_vapid_keys()[0]})
    received = []
    event = threading.Event()

    def sender(sub, body, cfg):
        received.append((sub, json.loads(body), cfg))
        event.set()
        return {"ok": True, "status": 201, "expired": False}

    notifier = PushNotifier(store, sender=sender, config_provider=lambda: config)
    store.add_log("success", "okx.trade_open", "CORTO BTC-USDT-SWAP · OCO confirmado.", {"side": -1})
    assert event.wait(2.0), "El hilo de Web Push no despachó la entrada"
    sub, payload, cfg = received[0]
    assert sub["endpoint"].endswith("/token-uno") and cfg.public_key == config.public_key
    assert payload["title"] == "Orden ejecutada · OKX Demo" and payload["body"].startswith("CORTO BTC-USDT-SWAP")
    assert payload["url"] == "/#okx" and payload["requireInteraction"] is True
    deadline = time.time() + 2
    while time.time() < deadline and not store.push_subscriptions()[0].get("last_success_at"):
        time.sleep(0.01)
    assert store.push_subscriptions()[0]["last_success_at"] is not None
    # Un evento de rutina no despierta ni envía nada.
    store.add_log("info", "okx.account_refreshed", "Lectura de saldo.")
    time.sleep(0.15)
    assert len(received) == 1
    # Un endpoint expirado (410) se retira automáticamente.
    expired = PushNotifier(store, sender=lambda *_: {"ok": False, "status": 410, "expired": True}, config_provider=lambda: config)
    report = expired.deliver_test("es")
    assert report == {"sent": 0, "failed": 0, "expired": 1} and store.push_subscriptions() == []
    notifier.close(); expired.close(); store.close()


def test_push_api_requires_csrf_validates_and_keeps_workspaces_isolated(app, client, authed, monkeypatch):
    private_b64, public_b64 = generate_vapid_keys()
    monkeypatch.setenv("DESDIBOT_VAPID_PRIVATE_KEY", private_b64)
    assert client.post("/api/push/subscribe", json={}).status_code == 403  # sin sesión ni CSRF
    status = client.get("/api/push/status", headers=authed).json()
    assert status["configured"] is True and status["public_key"] == public_b64 and status["subscriptions"] == 0
    assert private_b64 not in json.dumps(status)
    _, _, p256dh, auth = _receiver()
    endpoint = "https://web.push.apple.com/QG-suscripcion-de-prueba"
    r = client.post("/api/push/subscribe", headers=authed, json={"endpoint": endpoint, "p256dh": p256dh, "auth": auth, "lang": "es", "user_agent": "iPhone Prueba"})
    assert r.status_code == 200 and r.json()["subscriptions"] == 1 and r.json()["subscribed"] is True
    assert endpoint not in r.text and private_b64 not in r.text
    # Re-suscribir el mismo dispositivo actualiza, no duplica.
    r = client.post("/api/push/subscribe", headers=authed, json={"endpoint": endpoint, "p256dh": p256dh, "auth": auth, "lang": "en"})
    assert r.status_code == 200 and r.json()["subscriptions"] == 1
    assert app.state.store.push_subscriptions()[0]["lang"] == "en"
    bad = client.post("/api/push/subscribe", headers=authed, json={"endpoint": "https://evil.example/push", "p256dh": p256dh, "auth": auth})
    assert bad.status_code == 422 and "ssrf" not in bad.text.lower() and "html" not in bad.text.lower()
    # Probar un aviso usa el remitente inyectado; aquí no hay red externa.
    sent = []
    app.state.workspaces.primary.push.sender = lambda sub, body, cfg: (sent.append((sub, json.loads(body), cfg)) or {"ok": True, "status": 201, "expired": False})
    test = client.post("/api/push/test", headers=authed, json={"lang": "es"})
    assert test.status_code == 200 and test.json() == {"ok": True, "sent": 1, "failed": 0, "expired": 0}
    assert sent[0][1]["title"] == "DesDiBot · Prueba de avisos" and sent[0][1]["body"].startswith("Los avisos Web Push están activos")
    # Un segundo usuario tiene otra base y no ve la suscripción del primero.
    r = client.post("/api/users", headers=authed, json={"username": "otro.movil", "password": "OtraClaveSegura2026", "confirmation": "OtraClaveSegura2026", "role": "user"})
    assert r.status_code == 200
    other = app.state.workspaces.get_loaded(int(r.json()["user"]["id"]))
    assert other is not None and other.store.push_subscriptions() == []
    removed = client.post("/api/push/unsubscribe", headers=authed, json={"endpoint": endpoint})
    assert removed.status_code == 200 and removed.json()["removed"] is True and removed.json()["subscriptions"] == 0
