from .conftest import auth_headers, register_and_login


def test_register_then_login_roundtrip(client):
    resp = client.post("/api/auth/register", json={"email": "a@example.com", "password": "password123"})
    assert resp.status_code == 201

    resp = client.post("/api/auth/login", json={"email": "a@example.com", "password": "password123"})
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["user"]["email"] == "a@example.com"
    assert body["access_token"]


def test_register_rejects_short_password(client):
    resp = client.post("/api/auth/register", json={"email": "a@example.com", "password": "short"})
    assert resp.status_code == 400


def test_register_rejects_duplicate_email(client):
    client.post("/api/auth/register", json={"email": "a@example.com", "password": "password123"})
    resp = client.post("/api/auth/register", json={"email": "a@example.com", "password": "password123"})
    assert resp.status_code == 409


def test_login_rejects_wrong_password(client):
    client.post("/api/auth/register", json={"email": "a@example.com", "password": "password123"})
    resp = client.post("/api/auth/login", json={"email": "a@example.com", "password": "wrong"})
    assert resp.status_code == 401


def test_login_rejects_unknown_email(client):
    resp = client.post("/api/auth/login", json={"email": "nobody@example.com", "password": "password123"})
    assert resp.status_code == 401


def test_protected_route_requires_token(client):
    resp = client.get("/api/projects")
    assert resp.status_code == 401


def test_protected_route_accepts_valid_token(client):
    token, _ = register_and_login(client)
    resp = client.get("/api/projects", headers=auth_headers(token))
    assert resp.status_code == 200
    assert resp.get_json() == []
