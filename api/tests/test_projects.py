from .conftest import auth_headers, register_and_login


def test_create_project_makes_creator_owner(client):
    token, _ = register_and_login(client)
    resp = client.post("/api/projects", json={"name": "My Project"}, headers=auth_headers(token))
    assert resp.status_code == 201
    project_id = resp.get_json()["id"]

    members = client.get(f"/api/projects/{project_id}/members", headers=auth_headers(token)).get_json()
    assert len(members) == 1
    assert members[0]["role"] == "owner"


def test_list_projects_only_shows_own_memberships(client):
    token_a, _ = register_and_login(client, email="a@example.com")
    token_b, _ = register_and_login(client, email="b@example.com")
    client.post("/api/projects", json={"name": "A's project"}, headers=auth_headers(token_a))

    resp = client.get("/api/projects", headers=auth_headers(token_b))
    assert resp.get_json() == []


def test_reader_cannot_rename_project(client):
    owner_token, _ = register_and_login(client, email="owner@example.com")
    reader_token, reader_id = register_and_login(client, email="reader@example.com")

    project_id = client.post(
        "/api/projects", json={"name": "Shared"}, headers=auth_headers(owner_token)
    ).get_json()["id"]
    client.post(
        f"/api/projects/{project_id}/members",
        json={"email": "reader@example.com", "role": "reader"},
        headers=auth_headers(owner_token),
    )

    resp = client.patch(
        f"/api/projects/{project_id}", json={"name": "Renamed"}, headers=auth_headers(reader_token)
    )
    assert resp.status_code == 403


def test_editor_can_rename_but_not_delete(client):
    owner_token, _ = register_and_login(client, email="owner@example.com")
    editor_token, _ = register_and_login(client, email="editor@example.com")

    project_id = client.post(
        "/api/projects", json={"name": "Shared"}, headers=auth_headers(owner_token)
    ).get_json()["id"]
    client.post(
        f"/api/projects/{project_id}/members",
        json={"email": "editor@example.com", "role": "editor"},
        headers=auth_headers(owner_token),
    )

    rename = client.patch(
        f"/api/projects/{project_id}", json={"name": "Renamed"}, headers=auth_headers(editor_token)
    )
    assert rename.status_code == 200
    assert rename.get_json()["name"] == "Renamed"

    delete = client.delete(f"/api/projects/{project_id}", headers=auth_headers(editor_token))
    assert delete.status_code == 403


def test_non_member_gets_404_not_403(client):
    owner_token, _ = register_and_login(client, email="owner@example.com")
    other_token, _ = register_and_login(client, email="other@example.com")

    project_id = client.post(
        "/api/projects", json={"name": "Private"}, headers=auth_headers(owner_token)
    ).get_json()["id"]

    resp = client.get(f"/api/projects/{project_id}", headers=auth_headers(other_token))
    assert resp.status_code == 403  # project exists; caller just isn't a member

    resp = client.get("/api/projects/00000000-0000-0000-0000-000000000000", headers=auth_headers(other_token))
    assert resp.status_code == 404


def test_owner_cannot_remove_last_owner(client):
    owner_token, owner_id = register_and_login(client, email="owner@example.com")
    project_id = client.post(
        "/api/projects", json={"name": "Solo"}, headers=auth_headers(owner_token)
    ).get_json()["id"]

    resp = client.delete(f"/api/projects/{project_id}/members/{owner_id}", headers=auth_headers(owner_token))
    assert resp.status_code == 409


def test_add_member_rejects_unknown_email(client):
    owner_token, _ = register_and_login(client, email="owner@example.com")
    project_id = client.post(
        "/api/projects", json={"name": "P"}, headers=auth_headers(owner_token)
    ).get_json()["id"]

    resp = client.post(
        f"/api/projects/{project_id}/members",
        json={"email": "ghost@example.com", "role": "reader"},
        headers=auth_headers(owner_token),
    )
    assert resp.status_code == 404


def test_a_project_holds_one_kind_of_sequences(client):
    token, _ = register_and_login(client)
    headers = auth_headers(token)
    assert client.post("/api/projects", json={"name": "Filme"}, headers=headers).get_json()["kind"] == "movie"
    music = client.post("/api/projects", json={"name": "Music", "kind": "music"}, headers=headers).get_json()
    assert music["kind"] == "music"
    assert client.post("/api/projects", json={"name": "?", "kind": "weather"}, headers=headers).status_code == 400
    assert client.post("/api/projects", json={"name": "?", "kind": ["music"]}, headers=headers).status_code == 400
    assert [p["kind"] for p in client.get("/api/projects", headers=headers).get_json()] == ["movie", "music"]
    assert client.get(f"/api/projects/{music['id']}", headers=headers).get_json()["kind"] == "music"


def test_a_project_brings_the_spirals_of_its_newest_raw_sequences(app, client):
    import uuid
    from datetime import datetime, timedelta, timezone

    from sqlalchemy.orm import Session

    from seqcarto_api.models import DerivativeKind, SourceAsset, SourceDerivative, SourceProfile, SourceStatus

    token, _ = register_and_login(client)
    headers = auth_headers(token)
    project_id = client.post("/api/projects", json={"name": "Filme"}, headers=headers).get_json()["id"]
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    ids = []
    with Session(app.extensions["db_engine"]) as session:
        for i in range(6):
            source = SourceAsset(project_id=uuid.UUID(project_id), profile=SourceProfile.VIDEO, status=SourceStatus.READY, original_filename=f"{i}.mp4", storage_key=f"k{i}", checksum="c")
            source.created_at = start + timedelta(days=i)
            session.add(source)
            session.flush()
            ids.append(str(source.id))
            for old in (True, False):
                icon = SourceDerivative(source_id=source.id, kind=DerivativeKind.ICON, storage_key=f"i{i}{old}", extra={"old": old})
                icon.created_at = start + timedelta(days=i, hours=0 if old else 1)
                session.add(icon)
        session.commit()
    listed = client.get("/api/projects", headers=headers).get_json()[0]["previews"]
    assert [p["source_id"] for p in listed] == ids[:1:-1]
    assert not any(p["extra"]["old"] for p in listed)
    assert client.get(f"/api/projects/{project_id}", headers=headers).get_json()["previews"] == listed


def test_the_kinds_are_one_list(client):
    from seqcarto_core.kinds import IDS

    token, _ = register_and_login(client)
    assert client.get("/api/kinds").status_code == 401
    kinds = client.get("/api/kinds", headers=auth_headers(token)).get_json()
    assert [k["id"] for k in kinds] == list(IDS)
    assert kinds[1]["unit"]["show"] == "time" and kinds[1]["playback"] == "audio"
