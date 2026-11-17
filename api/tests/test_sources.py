import io

from seqcarto_api.models import DerivativeKind

from .conftest import add_derivative, auth_headers, register_and_login


def _create_project(client, token, name="Project"):
    return client.post("/api/projects", json={"name": name}, headers=auth_headers(token)).get_json()["id"]


def _upload_source(client, token, project_id, content=b"x"):
    resp = client.post(
        f"/api/projects/{project_id}/sources",
        data={"file": (io.BytesIO(content), "clip.mp4")},
        content_type="multipart/form-data",
        headers=auth_headers(token),
    )
    return resp.get_json()["id"]


def test_upload_creates_source_with_checksum(client, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    token, _ = register_and_login(client)
    project_id = _create_project(client, token)

    resp = client.post(
        f"/api/projects/{project_id}/sources",
        data={"file": (io.BytesIO(b"fake video bytes"), "clip.mp4")},
        content_type="multipart/form-data",
        headers=auth_headers(token),
    )
    assert resp.status_code == 201
    body = resp.get_json()
    assert body["status"] == "uploaded"
    assert body["original_filename"] == "clip.mp4"
    assert len(body["checksum"]) == 64  # sha256 hex


def test_upload_requires_editor_role(client, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    owner_token, _ = register_and_login(client, email="owner@example.com")
    reader_token, _ = register_and_login(client, email="reader@example.com")
    project_id = _create_project(client, owner_token)
    client.post(
        f"/api/projects/{project_id}/members",
        json={"email": "reader@example.com", "role": "reader"},
        headers=auth_headers(owner_token),
    )

    resp = client.post(
        f"/api/projects/{project_id}/sources",
        data={"file": (io.BytesIO(b"x"), "clip.mp4")},
        content_type="multipart/form-data",
        headers=auth_headers(reader_token),
    )
    assert resp.status_code == 403


def test_upload_rejects_missing_file(client, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    token, _ = register_and_login(client)
    project_id = _create_project(client, token)

    resp = client.post(
        f"/api/projects/{project_id}/sources",
        data={},
        content_type="multipart/form-data",
        headers=auth_headers(token),
    )
    assert resp.status_code == 400


def test_get_source_resolves_project_via_source_id(client, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    owner_token, _ = register_and_login(client, email="owner@example.com")
    other_token, _ = register_and_login(client, email="other@example.com")
    project_id = _create_project(client, owner_token)

    upload = client.post(
        f"/api/projects/{project_id}/sources",
        data={"file": (io.BytesIO(b"x"), "clip.mp4")},
        content_type="multipart/form-data",
        headers=auth_headers(owner_token),
    ).get_json()
    source_id = upload["id"]

    ok = client.get(f"/api/sources/{source_id}", headers=auth_headers(owner_token))
    assert ok.status_code == 200

    forbidden = client.get(f"/api/sources/{source_id}", headers=auth_headers(other_token))
    assert forbidden.status_code == 403

    missing = client.get("/api/sources/00000000-0000-0000-0000-000000000000", headers=auth_headers(owner_token))
    assert missing.status_code == 404


def test_get_source_file_streams_original_with_range_support(client, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    token, _ = register_and_login(client)
    project_id = _create_project(client, token)

    content = b"fake video bytes for range testing"
    upload = client.post(
        f"/api/projects/{project_id}/sources",
        data={"file": (io.BytesIO(content), "clip.mp4")},
        content_type="multipart/form-data",
        headers=auth_headers(token),
    ).get_json()
    source_id = upload["id"]

    full = client.get(f"/api/sources/{source_id}/file", headers=auth_headers(token))
    assert full.status_code == 200
    assert full.get_data() == content

    ranged = client.get(
        f"/api/sources/{source_id}/file", headers={**auth_headers(token), "Range": "bytes=0-3"}
    )
    assert ranged.status_code == 206
    assert ranged.get_data() == content[:4]


def test_get_source_includes_icon_derivative(client, app, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    token, _ = register_and_login(client)
    project_id = _create_project(client, token)
    source_id = _upload_source(client, token, project_id)

    derivative_id = add_derivative(app, source_id, DerivativeKind.ICON, storage_key="icon.png")

    resp = client.get(f"/api/sources/{source_id}", headers=auth_headers(token))
    assert resp.status_code == 200
    derivatives = resp.get_json()["derivatives"]
    assert len(derivatives) == 1
    assert derivatives[0]["id"] == derivative_id
    assert derivatives[0]["kind"] == "icon"
    assert derivatives[0]["url"] == f"/api/sources/{source_id}/derivatives/{derivative_id}/file"


def test_get_source_file_requires_membership(client, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    owner_token, _ = register_and_login(client, email="owner@example.com")
    other_token, _ = register_and_login(client, email="other@example.com")
    project_id = _create_project(client, owner_token)
    source_id = _upload_source(client, owner_token, project_id)

    resp = client.get(f"/api/sources/{source_id}/file", headers=auth_headers(other_token))
    assert resp.status_code == 403
