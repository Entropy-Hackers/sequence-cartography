"""Administrators manage accounts; project owners manage their members."""

from sqlalchemy import select

from seqcarto_api.models import User

from .conftest import auth_headers, register_and_login


def _make_admin(app, email):
    with app.app_context():
        session = app.extensions["db_sessionmaker"]()
        session.scalar(select(User).where(User.email == email)).is_admin = True
        session.commit()
        session.close()


def _admin(app, client, email="admin@example.com"):
    token, user_id = register_and_login(client, email)
    _make_admin(app, email)
    return auth_headers(token), user_id


def test_me_says_who_and_whether_admin(app, client):
    headers, _ = _admin(app, client)
    me = client.get("/api/auth/me", headers=headers).get_json()
    assert (me["email"], me["is_admin"]) == ("admin@example.com", True)
    token, _ = register_and_login(client, "plain@example.com")
    assert client.get("/api/auth/me", headers=auth_headers(token)).get_json()["is_admin"] is False
    login = client.post("/api/auth/login", json={"email": "admin@example.com", "password": "password123"}).get_json()
    assert login["user"]["is_admin"] is True


def test_only_admins_see_and_make_accounts(app, client):
    token, _ = register_and_login(client, "plain@example.com")
    assert client.get("/api/admin/users", headers=auth_headers(token)).status_code == 403
    assert client.post("/api/admin/users", headers=auth_headers(token), json={"email": "x@example.com", "password": "password123"}).status_code == 403

    headers, _ = _admin(app, client)
    made = client.post("/api/admin/users", headers=headers, json={"email": " New@Example.com ", "password": "password123"})
    assert made.status_code == 201
    assert made.get_json()["email"] == "new@example.com" and made.get_json()["is_admin"] is False
    assert client.post("/api/auth/login", json={"email": "new@example.com", "password": "password123"}).status_code == 200
    assert client.post("/api/admin/users", headers=headers, json={"email": "new@example.com", "password": "password123"}).status_code == 409
    assert client.post("/api/admin/users", headers=headers, json={"email": "short@example.com", "password": "short"}).status_code == 400

    client.post("/api/projects", headers=auth_headers(token), json={"name": "Zebra"})
    listed = {u["email"]: u for u in client.get("/api/admin/users", headers=headers).get_json()}
    assert sorted(listed) == ["admin@example.com", "new@example.com", "plain@example.com"]
    assert listed["plain@example.com"]["owns"] == ["Zebra"] and listed["plain@example.com"]["projects"] == 1


def test_admins_set_passwords_and_make_admins_but_keep_one(app, client):
    headers, admin_id = _admin(app, client)
    _, other = register_and_login(client, "other@example.com")
    assert client.patch(f"/api/admin/users/{other}", headers=headers, json={"password": "newpassword1"}).status_code == 200
    assert client.post("/api/auth/login", json={"email": "other@example.com", "password": "newpassword1"}).status_code == 200
    assert client.patch(f"/api/admin/users/{other}", headers=headers, json={"password": "x"}).status_code == 400

    assert client.patch(f"/api/admin/users/{admin_id}", headers=headers, json={"is_admin": False}).status_code == 409
    assert client.patch(f"/api/admin/users/{other}", headers=headers, json={"is_admin": True}).get_json()["is_admin"] is True
    assert client.patch(f"/api/admin/users/{admin_id}", headers=headers, json={"is_admin": False}).status_code == 200
    # no longer one
    assert client.get("/api/admin/users", headers=headers).status_code == 403


def test_removing_an_account_keeps_every_project_owned(app, client):
    headers, admin_id = _admin(app, client)
    token, owner = register_and_login(client, "owner@example.com")
    project = client.post("/api/projects", headers=auth_headers(token), json={"name": "Film"}).get_json()["id"]

    assert client.delete(f"/api/admin/users/{admin_id}", headers=headers).status_code == 409
    refused = client.delete(f"/api/admin/users/{owner}", headers=headers)
    assert refused.status_code == 409 and refused.get_json()["projects"] == ["Film"]

    client.post(f"/api/projects/{project}/members", headers=auth_headers(token), json={"email": "admin@example.com", "role": "owner"})
    assert client.delete(f"/api/admin/users/{owner}", headers=headers).status_code == 204
    assert client.post("/api/auth/login", json={"email": "owner@example.com", "password": "password123"}).status_code == 401
    # the removed account's token is no longer anyone
    assert client.get("/api/auth/me", headers=auth_headers(token)).status_code == 401
    assert [m["email"] for m in client.get(f"/api/projects/{project}/members", headers=headers).get_json()] == ["admin@example.com"]


def test_one_changes_ones_own_password(client):
    token, _ = register_and_login(client, "me@example.com")
    assert client.post("/api/auth/password", headers=auth_headers(token), json={"current": "wrong", "new": "password456"}).status_code == 403
    assert client.post("/api/auth/password", headers=auth_headers(token), json={"current": "password123", "new": "short"}).status_code == 400
    assert client.post("/api/auth/password", headers=auth_headers(token), json={"current": "password123", "new": "password456"}).status_code == 204
    assert client.post("/api/auth/login", json={"email": "me@example.com", "password": "password456"}).status_code == 200


def test_projects_name_their_owners(client):
    token, _ = register_and_login(client, "owner@example.com")
    register_and_login(client, "second@example.com")
    project = client.post("/api/projects", headers=auth_headers(token), json={"name": "Film"}).get_json()
    assert project["owners"] == ["owner@example.com"]
    client.post(f"/api/projects/{project['id']}/members", headers=auth_headers(token), json={"email": "second@example.com", "role": "owner"})
    assert client.get("/api/projects", headers=auth_headers(token)).get_json()[0]["owners"] == ["owner@example.com", "second@example.com"]
    assert client.get(f"/api/projects/{project['id']}", headers=auth_headers(token)).get_json()["owners"] == ["owner@example.com", "second@example.com"]


def test_make_admin_command(app, client):
    register_and_login(client, "first@example.com")
    result = app.test_cli_runner().invoke(args=["make-admin", "First@example.com"])
    assert result.exit_code == 0, result.output
    assert app.test_cli_runner().invoke(args=["make-admin", "nobody@example.com"]).exit_code != 0
    token = client.post("/api/auth/login", json={"email": "first@example.com", "password": "password123"}).get_json()["access_token"]
    assert client.get("/api/admin/users", headers=auth_headers(token)).status_code == 200
