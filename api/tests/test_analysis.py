import io

import seqcarto_api.blueprints.analysis as analysis_module

from .conftest import auth_headers, register_and_login


def _create_project(client, token, name="Project"):
    return client.post("/api/projects", json={"name": name}, headers=auth_headers(token)).get_json()["id"]


def _upload_source(client, token, project_id):
    resp = client.post(
        f"/api/projects/{project_id}/sources",
        data={"file": (io.BytesIO(b"fake video bytes"), "clip.mp4")},
        content_type="multipart/form-data",
        headers=auth_headers(token),
    )
    return resp.get_json()["id"]


def test_start_analysis_enqueues_task_and_returns_waiting_run(client, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    enqueued = []
    monkeypatch.setattr(analysis_module, "enqueue_video_analysis", lambda *a: enqueued.append(a))
    monkeypatch.setattr(analysis_module, "publish", lambda *a, **kw: None)

    token, _ = register_and_login(client)
    project_id = _create_project(client, token)
    source_id = _upload_source(client, token, project_id)

    resp = client.post(f"/api/sources/{source_id}/analyze", json={}, headers=auth_headers(token))
    assert resp.status_code == 202
    body = resp.get_json()
    assert body["status"] == "waiting"
    assert body["kind"] == "video_analysis"
    assert body["suggestions"] == []
    assert enqueued == [(source_id, body["id"])]


def test_start_analysis_requires_editor_role(client, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    monkeypatch.setattr(analysis_module, "enqueue_video_analysis", lambda *a: None)
    monkeypatch.setattr(analysis_module, "publish", lambda *a, **kw: None)

    owner_token, _ = register_and_login(client, email="owner@example.com")
    reader_token, _ = register_and_login(client, email="reader@example.com")
    project_id = _create_project(client, owner_token)
    client.post(
        f"/api/projects/{project_id}/members",
        json={"email": "reader@example.com", "role": "reader"},
        headers=auth_headers(owner_token),
    )
    source_id = _upload_source(client, owner_token, project_id)

    resp = client.post(f"/api/sources/{source_id}/analyze", json={}, headers=auth_headers(reader_token))
    assert resp.status_code == 403


def test_get_analysis_run_requires_membership(client, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    monkeypatch.setattr(analysis_module, "enqueue_video_analysis", lambda *a: None)
    monkeypatch.setattr(analysis_module, "publish", lambda *a, **kw: None)

    owner_token, _ = register_and_login(client, email="owner@example.com")
    other_token, _ = register_and_login(client, email="other@example.com")
    project_id = _create_project(client, owner_token)
    source_id = _upload_source(client, owner_token, project_id)

    run_id = client.post(
        f"/api/sources/{source_id}/analyze", json={}, headers=auth_headers(owner_token)
    ).get_json()["id"]

    ok = client.get(f"/api/analysis-runs/{run_id}", headers=auth_headers(owner_token))
    assert ok.status_code == 200

    forbidden = client.get(f"/api/analysis-runs/{run_id}", headers=auth_headers(other_token))
    assert forbidden.status_code == 403

    missing = client.get("/api/analysis-runs/00000000-0000-0000-0000-000000000000", headers=auth_headers(owner_token))
    assert missing.status_code == 404


def test_list_analysis_runs_for_source(client, app, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    monkeypatch.setattr(analysis_module, "enqueue_video_analysis", lambda *a: None)
    monkeypatch.setattr(analysis_module, "publish", lambda *a, **kw: None)

    token, _ = register_and_login(client)
    project_id = _create_project(client, token)
    source_id = _upload_source(client, token, project_id)

    first = client.post(f"/api/sources/{source_id}/analyze", json={}, headers=auth_headers(token)).get_json()
    second = client.post(f"/api/sources/{source_id}/analyze", json={}, headers=auth_headers(token)).get_json()

    # SQLite's CURRENT_TIMESTAMP (used for created_at's server_default) only
    # has second resolution, so two runs created in the same test can tie --
    # force a real, unambiguous order rather than relying on wall-clock gaps.
    import uuid as uuid_module
    from datetime import datetime, timedelta, timezone

    from seqcarto_api.models import AnalysisRun

    with app.app_context():
        session = app.extensions["db_sessionmaker"]()
        now = datetime.now(timezone.utc)
        session.get(AnalysisRun, uuid_module.UUID(first["id"])).created_at = now
        session.get(AnalysisRun, uuid_module.UUID(second["id"])).created_at = now + timedelta(seconds=1)
        session.commit()
        session.close()

    resp = client.get(f"/api/sources/{source_id}/analysis-runs", headers=auth_headers(token))
    assert resp.status_code == 200
    ids = [r["id"] for r in resp.get_json()]
    assert ids == [second["id"], first["id"]]
