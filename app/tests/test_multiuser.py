from __future__ import annotations

import sqlite3

from fastapi.testclient import TestClient

from smcdesk import auth
from smcdesk.api import create_app

ADMIN_PASSWORD = "PruebaSegura2026"
TEMP_PASSWORD = "TemporalSegura2026"


def _headers(response) -> dict[str, str]:
    return {"X-CSRF-Token": response.json()["csrf_token"]}


def _setup(client: TestClient, username: str = "admin", password: str = ADMIN_PASSWORD) -> dict[str, str]:
    response = client.post(
        "/api/auth/setup",
        json={"username": username, "password": password, "confirmation": password},
    )
    assert response.status_code == 200, response.text
    return _headers(response)


def _login(client: TestClient, username: str, password: str):
    return client.post("/api/auth/login", json={"username": username, "password": password})


def _create_user(client: TestClient, admin_headers: dict[str, str], username: str, password: str = TEMP_PASSWORD, role: str = "user"):
    return client.post(
        "/api/users", headers=admin_headers,
        json={"username": username, "password": password, "confirmation": password, "role": role},
    )


def _first_login_and_change(client: TestClient, username: str, temporary: str, final: str) -> dict[str, str]:
    response = _login(client, username, temporary)
    assert response.status_code == 200, response.text
    assert response.json()["must_change_password"] is True
    headers = _headers(response)
    blocked = client.get("/api/state")
    assert blocked.status_code == 403 and blocked.json()["detail"]["code"] == "password_change_required"
    changed = client.post(
        "/api/auth/change-password", headers=headers,
        json={"current_password": temporary, "new_password": final, "confirmation": final},
    )
    assert changed.status_code == 200, changed.text
    return headers


def test_username_is_required_and_status_describes_session(client):
    status = client.get("/api/auth/status").json()
    assert status["setup_required"] is True and status["authenticated"] is False
    assert status["role"] is None and status["must_change_password"] is False
    bad = client.post("/api/auth/setup", json={"username": "a!", "password": ADMIN_PASSWORD, "confirmation": ADMIN_PASSWORD})
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "invalid_username"
    r = client.post("/api/auth/setup", json={
        "username": "  Dueno.Principal ", "password": ADMIN_PASSWORD, "confirmation": ADMIN_PASSWORD,
    })
    assert r.status_code == 200, r.text
    assert r.json()["username"] == "dueno.principal" and r.json()["role"] == "admin"
    assert r.json()["must_change_password"] is False
    headers = _headers(r)
    status = client.get("/api/auth/status").json()
    assert status["authenticated"] is True and status["setup_required"] is False
    assert status["username"] == "dueno.principal" and status["role"] == "admin"
    assert client.post("/api/auth/logout", headers=headers).status_code == 200
    wrong_user = _login(client, "admin", ADMIN_PASSWORD)
    wrong_password = _login(client, "dueno.principal", "OtraClaveLarga2026")
    assert wrong_user.status_code == wrong_password.status_code == 401
    assert wrong_user.json()["detail"] == wrong_password.json()["detail"]
    assert wrong_user.json()["detail"]["message"] == "Usuario o contraseña incorrectos."
    ok = _login(client, "DUENO.PRINCIPAL", ADMIN_PASSWORD)
    assert ok.status_code == 200 and ok.json()["username"] == "dueno.principal"
    assert client.get("/api/state").status_code == 200


def test_migration_promotes_existing_single_user_to_admin(tmp_path):
    db = tmp_path / "smc_control.sqlite3"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE users (id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT NOT NULL UNIQUE, password_hash TEXT NOT NULL, created_at INTEGER NOT NULL)")
    con.execute("INSERT INTO users(username,password_hash,created_at) VALUES (?,?,?)", ("admin", auth.hash_password(ADMIN_PASSWORD), 1700000000000))
    con.commit()
    con.close()
    app = create_app(tmp_path, auto_market=False)
    with TestClient(app) as c:
        assert c.get("/api/auth/status").json()["setup_required"] is False
        assert app.state.store.get_user("admin")["role"] == "admin"
        assert app.state.store.get_user("admin")["must_change_password"] == 0
        r = _login(c, "admin", ADMIN_PASSWORD)
        assert r.status_code == 200 and r.json()["role"] == "admin", r.text
        assert c.get("/api/state").status_code == 200
        # El segundo arranque vuelve a abrir la misma base sin duplicar usuarios.
    app2 = create_app(tmp_path, auto_market=False)
    with TestClient(app2) as c:
        assert app2.state.store.user_count() == 1
        assert _login(c, "admin", ADMIN_PASSWORD).status_code == 200


def test_admin_creates_isolated_user_and_first_login_forces_password_change(app, client, tmp_path):
    admin_headers = _setup(client)
    created = _create_user(client, admin_headers, "  Comerciante.Uno ")
    assert created.status_code == 200, created.text
    bob = created.json()["user"]
    assert bob["username"] == "comerciante.uno" and bob["role"] == "user"
    assert bob["is_active"] is True and bob["must_change_password"] is True
    assert "password_hash" not in bob
    users = client.get("/api/users").json()["users"]
    assert [u["username"] for u in users] == ["admin", "comerciante.uno"]
    assert all("password_hash" not in u for u in users)
    workspace_path = tmp_path / "workspaces" / "u-00000002.sqlite3"
    assert workspace_path.exists()
    assert app.state.workspaces.get_loaded(2).store.path == workspace_path
    duplicate = _create_user(client, admin_headers, "comerciante.uno")
    assert duplicate.status_code == 409 and duplicate.json()["error"]["code"] == "username_taken"
    weak = _create_user(client, admin_headers, "otro", "corta")
    assert weak.status_code == 422 and weak.json()["error"]["code"] == "weak_password"

    # El admin personaliza su espacio antes de que el segundo usuario entre.
    changed_admin = client.patch("/api/config", headers=admin_headers, json={"changes": {"apal": 20, "riesgoPct": 0.5}})
    assert changed_admin.status_code == 200
    started = client.post("/api/control/start", headers=admin_headers)
    assert started.status_code == 200 and started.json()["bot"]["enabled"] is True

    other = TestClient(app)
    try:
        login = _login(other, "comerciante.uno", TEMP_PASSWORD)
        assert login.status_code == 200
        assert login.json()["role"] == "user" and login.json()["must_change_password"] is True
        h = _headers(login)
        assert other.get("/api/state").status_code == 403
        # El cambio de clave exige la temporal actual y confirmación válida.
        wrong_current = other.post("/api/auth/change-password", headers=h, json={
            "current_password": "NoEsLaActual2026", "new_password": "DefinitivaSegura2026", "confirmation": "DefinitivaSegura2026",
        })
        assert wrong_current.status_code == 400 and wrong_current.json()["error"]["code"] == "bad_current_password"
        same = other.post("/api/auth/change-password", headers=h, json={
            "current_password": TEMP_PASSWORD, "new_password": TEMP_PASSWORD, "confirmation": TEMP_PASSWORD,
        })
        assert same.status_code == 422 and same.json()["error"]["code"] == "same_password"
        mismatch = other.post("/api/auth/change-password", headers=h, json={
            "current_password": TEMP_PASSWORD, "new_password": "DefinitivaSegura2026", "confirmation": "OtraDefinitiva2026",
        })
        assert mismatch.status_code == 422 and mismatch.json()["error"]["code"] == "weak_password"
        ok = other.post("/api/auth/change-password", headers=h, json={
            "current_password": TEMP_PASSWORD, "new_password": "DefinitivaSegura2026", "confirmation": "DefinitivaSegura2026",
        })
        assert ok.status_code == 200, ok.text
        assert other.get("/api/auth/status").json()["must_change_password"] is False
        state = other.get("/api/state").json()
        assert state["config"]["config"]["apal"] == 5 and state["config"]["config"]["riesgoPct"] == 1.0
        assert state["bot"]["enabled"] is False and state["app"]["mode"] == "PAPER"
        # Los logs del administrador no aparecen en el espacio nuevo.
        own_logs = [x["event"] for x in other.get("/api/logs").json()["logs"]]
        assert "users.created" not in own_logs and "auth.setup" not in own_logs
        # Cada uno guarda su propia configuración sin pisar la del otro.
        assert other.patch("/api/config", headers=h, json={"changes": {"apal": 15}}).status_code == 200
        assert client.get("/api/config").json()["config"]["apal"] == 20
        assert other.get("/api/config").json()["config"]["apal"] == 15
        # Un usuario normal no administra cuentas ni puede tocar las ajenas.
        assert other.get("/api/users").status_code == 403
        denied = _create_user(other, h, "intruso")
        assert denied.status_code == 403 and denied.json()["detail"]["code"] == "admin_required"
        assert other.patch("/api/users/1", headers=h, json={"active": False}).status_code == 403
        # La contraseña temporal ya no sirve después del cambio.
        other.cookies.clear()
        assert _login(other, "comerciante.uno", TEMP_PASSWORD).status_code == 401
        assert _login(other, "comerciante.uno", "DefinitivaSegura2026").status_code == 200
    finally:
        other.close()


def test_admin_reset_revokes_sessions_and_deactivation_blocks_login(app, client):
    admin_headers = _setup(client)
    assert _create_user(client, admin_headers, "bob").status_code == 200
    bob = TestClient(app)
    try:
        bob_headers = _first_login_and_change(bob, "bob", TEMP_PASSWORD, "DefinitivaSegura2026")
        assert bob.get("/api/state").status_code == 200
        reset = client.post("/api/users/2/reset-password", headers=admin_headers, json={
            "password": "NuevaTemporal2026", "confirmation": "NuevaTemporal2026",
        })
        assert reset.status_code == 200
        # La sesión anterior queda revocada y la clave vieja ya no entra.
        assert bob.get("/api/state").status_code == 401
        bob.cookies.clear()
        assert _login(bob, "bob", "DefinitivaSegura2026").status_code == 401
        temp = _login(bob, "bob", "NuevaTemporal2026")
        assert temp.status_code == 200 and temp.json()["must_change_password"] is True
        # El admin no puede usar el reset para saltarse la contraseña actual propia.
        own_reset = client.post("/api/users/1/reset-password", headers=admin_headers, json={
            "password": "OtraTemporal2026", "confirmation": "OtraTemporal2026",
        })
        assert own_reset.status_code == 409 and own_reset.json()["error"]["code"] == "use_own_password_change"
        # Autoprotección y último administrador.
        self_demote = client.patch("/api/users/1", headers=admin_headers, json={"role": "user"})
        self_disable = client.patch("/api/users/1", headers=admin_headers, json={"active": False})
        assert self_demote.status_code == 409 and self_demote.json()["error"]["code"] == "cannot_change_self"
        assert self_disable.status_code == 409
        deactivated = client.patch("/api/users/2", headers=admin_headers, json={"active": False})
        assert deactivated.status_code == 200 and deactivated.json()["user"]["is_active"] is False
        bob.cookies.clear()
        blocked = _login(bob, "bob", "NuevaTemporal2026")
        assert blocked.status_code == 403 and blocked.json()["detail"]["code"] == "account_disabled"
        assert _login(bob, "admin", ADMIN_PASSWORD).status_code == 200
        # Restaurar el cliente de administrador tras las pruebas de login.
        restored = client.patch("/api/users/2", headers=admin_headers, json={"active": True})
        assert restored.status_code == 200 and restored.json()["user"]["is_active"] is True
    finally:
        bob.close()


def test_change_own_password_keeps_current_session_and_revokes_other_sessions(app, client):
    admin_headers = _setup(client)
    assert _create_user(client, admin_headers, "carla").status_code == 200
    carla = TestClient(app)
    try:
        headers = _first_login_and_change(carla, "carla", TEMP_PASSWORD, "DefinitivaSegura2026")
        second = TestClient(app)
        try:
            assert _login(second, "carla", "DefinitivaSegura2026").status_code == 200
            changed = carla.post("/api/auth/change-password", headers=headers, json={
                "current_password": "DefinitivaSegura2026", "new_password": "OtraDefinitiva2026", "confirmation": "OtraDefinitiva2026",
            })
            assert changed.status_code == 200, changed.text
            assert carla.get("/api/state").status_code == 200  # la sesión actual sigue viva
            assert second.get("/api/state").status_code == 401  # las demás se revocaron
            second.cookies.clear()
            assert _login(second, "carla", "DefinitivaSegura2026").status_code == 401
            assert _login(second, "carla", "OtraDefinitiva2026").status_code == 200
            # El administrador sigue con su propia clave y su sesión intacta.
            assert client.get("/api/state").status_code == 200
            assert _login(TestClient(app), "admin", ADMIN_PASSWORD).status_code == 200
        finally:
            second.close()
    finally:
        carla.close()


def test_role_changes_apply_to_existing_sessions_and_admins_can_be_added(app, client):
    admin_headers = _setup(client)
    assert _create_user(client, admin_headers, "bob").status_code == 200
    bob = TestClient(app)
    try:
        bob_headers = _first_login_and_change(bob, "bob", TEMP_PASSWORD, "DefinitivaSegura2026")
        assert bob.get("/api/users").status_code == 403
        promoted = client.patch("/api/users/2", headers=admin_headers, json={"role": "admin"})
        assert promoted.status_code == 200 and promoted.json()["user"]["role"] == "admin"
        # El rol se lee de la sesión vigente en cada petición.
        assert bob.get("/api/users").status_code == 200
        assert bob.get("/api/auth/status").json()["role"] == "admin"
        # bob ahora es admin y puede crear otros administradores, pero nunca quitarse su propio rol.
        created_admin = _create_user(bob, bob_headers, "segundo.admin", role="admin")
        assert created_admin.status_code == 200 and created_admin.json()["user"]["role"] == "admin"
        demoted = bob.patch("/api/users/2", headers=bob_headers, json={"role": "user"})
        assert demoted.status_code == 409 and demoted.json()["error"]["code"] == "cannot_change_self"
        # Quitar el rol de admin a bob desde el admin original funciona y surte efecto ya.
        demoted_bob = client.patch("/api/users/2", headers=admin_headers, json={"role": "user"})
        assert demoted_bob.status_code == 200
        assert bob.get("/api/users").status_code == 403
    finally:
        bob.close()


def test_login_rate_limit_counts_per_username(tmp_path):
    app = create_app(tmp_path, auto_market=False)
    with TestClient(app) as c:
        _setup(c)
        for _ in range(5):
            assert _login(c, "admin", "ClaveIncorrecta2026").status_code == 401
        limited = _login(c, "admin", ADMIN_PASSWORD)
        assert limited.status_code == 429 and limited.json()["detail"]["code"] == "rate_limited"
        # Otro nombre no existente no está bloqueado por el contador de admin.
        assert _login(c, "otro.usuario", "ClaveIncorrecta2026").status_code == 401


def test_secondary_workspace_persists_and_restarts_with_its_own_data(tmp_path):
    app = create_app(tmp_path, auto_market=False)
    with TestClient(app) as c:
        admin_headers = _setup(c)
        assert _create_user(c, admin_headers, "bob").status_code == 200
        bob = TestClient(app)
        try:
            h = _first_login_and_change(bob, "bob", TEMP_PASSWORD, "DefinitivaSegura2026")
            assert bob.patch("/api/config", headers=h, json={"changes": {"apal": 17, "riesgoPct": 0.4}}).status_code == 200
            started = bob.post("/api/control/start", headers=h)
            assert started.status_code == 200 and started.json()["bot"]["enabled"] is True
        finally:
            bob.close()
        assert c.get("/api/config").json()["config"]["apal"] == 5
    # Segundo arranque sobre el mismo volumen: ambos espacios se recuperan.
    app2 = create_app(tmp_path, auto_market=False)
    with TestClient(app2) as c:
        assert app2.state.store.user_count() == 2
        assert app2.state.workspaces.get_loaded(2) is not None
        bob = TestClient(app2)
        try:
            r = _login(bob, "bob", "DefinitivaSegura2026")
            assert r.status_code == 200, r.text
            state = bob.get("/api/state").json()
            assert state["config"]["config"]["apal"] == 17
            assert state["config"]["config"]["riesgoPct"] == 0.4
            assert state["bot"]["enabled"] is True
            assert app2.state.workspaces.get_loaded(2) is not app2.state.workspaces.primary
        finally:
            bob.close()
        admin_headers = _headers(_login(c, "admin", ADMIN_PASSWORD))
        assert c.get("/api/config").json()["config"]["apal"] == 5
        created = _create_user(c, admin_headers, "carla")
        assert created.status_code == 200 and created.json()["user"]["id"] == 3
        assert (tmp_path / "workspaces" / "u-00000003.sqlite3").exists()
