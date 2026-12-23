from __future__ import annotations

from fastapi.testclient import TestClient

from smcdesk import auth
from smcdesk.api import create_app


def _login(client: TestClient, username: str, password: str):
    return client.post("/api/auth/login", json={"username": username, "password": password})


def _headers(response) -> dict[str, str]:
    return {"X-CSRF-Token": response.json()["csrf_token"]}


def test_admin_panel_password_survives_restart_with_bootstrap_env(tmp_path, monkeypatch):
    data = tmp_path / "data"
    monkeypatch.setenv("SMC_DATA_DIR", str(data))
    monkeypatch.setenv("DESDIBOT_ADMIN_PASSWORD", "NubeInicial2026")
    app = create_app(data, auto_market=False)
    with TestClient(app) as c:
        login = _login(c, "admin", "NubeInicial2026")
        assert login.status_code == 200, login.text
        changed = c.post(
            "/api/auth/change-password", headers=_headers(login),
            json={"current_password": "NubeInicial2026", "new_password": "AdminElegida2026", "confirmation": "AdminElegida2026"},
        )
        assert changed.status_code == 200, changed.text

    # Railway vuelve a inyectar la variable antigua en cada arranque. El hash
    # elegido en el panel debe mandar: la variable solo crea la cuenta si falta.
    monkeypatch.setenv("DESDIBOT_ADMIN_PASSWORD", "NubeInicial2026")
    app2 = create_app(data, auto_market=False)
    with TestClient(app2) as c:
        assert _login(c, "admin", "NubeInicial2026").status_code == 401
        chosen = _login(c, "admin", "AdminElegida2026")
        assert chosen.status_code == 200, chosen.text
        assert chosen.json()["must_change_password"] is False
        assert c.get("/api/auth/status").json()["password_managed_by_env"] is False
        assert not any(row["event"] == "auth.password_env_reset" for row in app2.state.store.logs(100))


def test_admin_recovery_requires_explicit_single_use_token(tmp_path, monkeypatch):
    data = tmp_path / "data"
    monkeypatch.setenv("DESDIBOT_ADMIN_PASSWORD", "NubeInicial2026")
    app = create_app(data, auto_market=False)
    with TestClient(app) as c:
        assert _login(c, "admin", "NubeInicial2026").status_code == 200

    # Cambiar la contraseña del entorno sin token no toca la cuenta existente.
    monkeypatch.setenv("DESDIBOT_ADMIN_PASSWORD", "NoDebeAplicarse2026")
    app2 = create_app(data, auto_market=False)
    with TestClient(app2) as c:
        assert _login(c, "admin", "NubeInicial2026").status_code == 200
        assert _login(c, "admin", "NoDebeAplicarse2026").status_code == 401

    token = "recuperacion-admin-2026-12-23-unica"
    monkeypatch.setenv("DESDIBOT_ADMIN_PASSWORD", "RecuperacionTemporal2026")
    monkeypatch.setenv("DESDIBOT_ADMIN_PASSWORD_RESET", token)
    app3 = create_app(data, auto_market=False)
    with TestClient(app3) as c:
        assert _login(c, "admin", "NubeInicial2026").status_code == 401
        temporary = _login(c, "admin", "RecuperacionTemporal2026")
        assert temporary.status_code == 200, temporary.text
        assert temporary.json()["must_change_password"] is True
        assert c.get("/api/state").status_code == 403
        changed = c.post(
            "/api/auth/change-password", headers=_headers(temporary),
            json={"current_password": "RecuperacionTemporal2026", "new_password": "AdminDefinitiva2026", "confirmation": "AdminDefinitiva2026"},
        )
        assert changed.status_code == 200, changed.text
        assert c.get("/api/state").status_code == 200
        assert app3.state.store.get_meta("admin_password_reset_token_hash") == auth.token_hash(token)
        assert app3.state.store.get_meta("admin_password_reset_token_hash") != token
        assert sum(1 for row in app3.state.store.logs(100) if row["event"] == "auth.password_env_reset") == 1

    # El mismo token ya consumido no vuelve a resetear la contraseña definitiva,
    # aunque Railway mantenga las variables de recuperación en el siguiente arranque.
    monkeypatch.setenv("DESDIBOT_ADMIN_PASSWORD", "RecuperacionTemporal2026")
    monkeypatch.setenv("DESDIBOT_ADMIN_PASSWORD_RESET", token)
    app4 = create_app(data, auto_market=False)
    with TestClient(app4) as c:
        assert _login(c, "admin", "RecuperacionTemporal2026").status_code == 401
        final = _login(c, "admin", "AdminDefinitiva2026")
        assert final.status_code == 200, final.text
        assert final.json()["must_change_password"] is False
        assert sum(1 for row in app4.state.store.logs(100) if row["event"] == "auth.password_env_reset") == 1


def test_guest_temporary_password_is_replaced_by_persistent_final_password(tmp_path, monkeypatch):
    data = tmp_path / "data"
    monkeypatch.setenv("SMC_DATA_DIR", str(data))
    monkeypatch.setenv("DESDIBOT_ADMIN_PASSWORD", "NubeInicial2026")
    app = create_app(data, auto_market=False)
    with TestClient(app) as admin:
        login = _login(admin, "admin", "NubeInicial2026")
        assert login.status_code == 200
        created = admin.post(
            "/api/users", headers=_headers(login),
            json={"username": "invitado", "role": "user", "password": "activate26", "confirmation": "activate26"},
        )
        assert created.status_code == 200, created.text
        guest = TestClient(app)
        try:
            first = _login(guest, "invitado", "activate26")
            assert first.status_code == 200 and first.json()["must_change_password"] is True
            assert guest.get("/api/state").status_code == 403
            changed = guest.post(
                "/api/auth/change-password", headers=_headers(first),
                json={"current_password": "activate26", "new_password": "ClaveFinalInvitado2026", "confirmation": "ClaveFinalInvitado2026"},
            )
            assert changed.status_code == 200, changed.text
            assert guest.get("/api/state").status_code == 200
        finally:
            guest.close()

    monkeypatch.setenv("DESDIBOT_ADMIN_PASSWORD", "NubeInicial2026")
    app2 = create_app(data, auto_market=False)
    with TestClient(app2) as c:
        # La clave temporal consumida no vuelve a servir; la definitiva sí
        # sobrevive al reinicio y conserva el espacio aislado del invitado.
        assert _login(c, "invitado", "activate26").status_code == 401
        final = _login(c, "invitado", "ClaveFinalInvitado2026")
        assert final.status_code == 200 and final.json()["must_change_password"] is False
        assert c.get("/api/state").status_code == 200
        assert (data / "workspaces" / "u-00000002.sqlite3").exists()
