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
    # a film: one part, its file; how long it is the analysis says
    assert body["kind"] == "movie"
    assert body["parts"] == [{"title": "", "original_filename": "clip.mp4", "start": 0, "end": 0}]


def test_only_films_are_uploaded(client, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    token, _ = register_and_login(client)
    music = client.post("/api/projects", json={"name": "Music", "kind": "music"}, headers=auth_headers(token)).get_json()["id"]
    resp = client.post(
        f"/api/projects/{music}/sources",
        data={"file": (io.BytesIO(b"x"), "aria.mp3")},
        content_type="multipart/form-data",
        headers=auth_headers(token),
    )
    assert resp.status_code == 400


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


def _write_jpeg(path, width, height):
    from PIL import Image

    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (width, height), (120, 60, 30)).save(path, "JPEG")


def test_om_tile_scaled_to_the_requested_height(client, app, tmp_path, monkeypatch):
    """OM images are up to 40 000 px wide at 618 px high but shown ~40 px
    high: ?h= sends a copy at the next stored height up, made once."""
    from PIL import Image

    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    token, _ = register_and_login(client)
    project_id = _create_project(client, token)
    source_id = _upload_source(client, token, project_id)
    _write_jpeg(tmp_path / "om" / "scene_00000.jpg", 3000, 618)
    om_id = add_derivative(app, source_id, DerivativeKind.OM_TILE, storage_key="om/scene_00000.jpg")
    url = f"/api/sources/{source_id}/derivatives/{om_id}/file"

    original = client.get(url, headers=auth_headers(token))
    assert original.status_code == 200
    assert Image.open(io.BytesIO(original.data)).size == (3000, 618)
    assert "immutable" in original.headers["Cache-Control"]
    assert "private" in original.headers["Cache-Control"]
    assert "public" not in original.headers["Cache-Control"]

    scaled = client.get(f"{url}?h=70", headers=auth_headers(token))
    assert scaled.status_code == 200
    assert Image.open(io.BytesIO(scaled.data)).size == (round(3000 * 96 / 618), 96)
    assert len(scaled.data) < len(original.data)
    assert (tmp_path / "om" / "scene_00000.h96.jpg").exists()
    # served again from the stored copy
    assert client.get(f"{url}?h=96", headers=auth_headers(token)).data == scaled.data

    # larger than any stored size, or nonsense: the original
    assert Image.open(io.BytesIO(client.get(f"{url}?h=900", headers=auth_headers(token)).data)).size == (3000, 618)
    assert Image.open(io.BytesIO(client.get(f"{url}?h=abc", headers=auth_headers(token)).data)).size == (3000, 618)


def test_small_image_and_other_kinds_are_never_scaled(client, app, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    token, _ = register_and_login(client)
    project_id = _create_project(client, token)
    source_id = _upload_source(client, token, project_id)
    _write_jpeg(tmp_path / "small.jpg", 50, 40)
    small = add_derivative(app, source_id, DerivativeKind.OM_TILE, storage_key="small.jpg")
    _write_jpeg(tmp_path / "icon.jpg", 256, 256)
    icon = add_derivative(app, source_id, DerivativeKind.ICON, storage_key="icon.jpg")

    for derivative_id in (small, icon):
        resp = client.get(f"/api/sources/{source_id}/derivatives/{derivative_id}/file?h=48", headers=auth_headers(token))
        assert resp.status_code == 200
    assert not list(tmp_path.glob("*.h48.jpg"))


def test_derivative_file_only_through_its_own_source(client, app, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    token, _ = register_and_login(client)
    project_id = _create_project(client, token)
    source_a = _upload_source(client, token, project_id)
    source_b = _upload_source(client, token, project_id)
    _write_jpeg(tmp_path / "a.jpg", 100, 50)
    derivative_a = add_derivative(app, source_a, DerivativeKind.OM_TILE, storage_key="a.jpg")

    assert client.get(f"/api/sources/{source_a}/derivatives/{derivative_a}/file", headers=auth_headers(token)).status_code == 200
    assert client.get(f"/api/sources/{source_b}/derivatives/{derivative_a}/file", headers=auth_headers(token)).status_code == 404
    assert client.get(f"/api/sources/{source_a}/derivatives/not-a-uuid/file", headers=auth_headers(token)).status_code == 404


def test_a_recording_goes_out_as_sound(client, app, tmp_path, monkeypatch):
    """An imported recording is stored as sound.m4a under a title without an
    extension: it must still go out as audio/mp4 (Safari plays nothing sent
    as application/octet-stream)."""
    import uuid

    from sqlalchemy.orm import Session

    from seqcarto_api.models import SourceAsset

    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    token, _ = register_and_login(client)
    project_id = _create_project(client, token)
    source_id = _upload_source(client, token, project_id)
    assert client.get(f"/api/sources/{source_id}/file", headers=auth_headers(token)).mimetype == "video/mp4"
    with Session(app.extensions["db_engine"]) as session:
        source = session.get(SourceAsset, uuid.UUID(source_id))
        (tmp_path / "sound.m4a").write_bytes(b"aac")
        source.storage_key, source.original_filename = "sound.m4a", "Grieg: Morgenstimmung"
        session.commit()
    assert client.get(f"/api/sources/{source_id}/file", headers=auth_headers(token)).mimetype == "audio/mp4"
