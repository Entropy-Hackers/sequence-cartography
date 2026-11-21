"""The shared test vectors (spec/fixtures/) through the real endpoints:
what the API stores must be what the editor computes from the same input."""

import json
from pathlib import Path

from .conftest import auth_headers, register_and_login
from .test_sequences import _add_tag, _create_project, _create_ready_sequence

FIXTURES = Path(__file__).resolve().parents[2] / "spec" / "fixtures"


def _canonical(value):
    # json keeps true and 1 apart, which == on dicts does not
    return json.dumps(value, sort_keys=True)


def test_runs_are_stored_normalized_in_utf16_units(client, app, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    token, _ = register_and_login(client)
    project_id = _create_project(client, token)
    sequence, _ = _create_ready_sequence(client, app, token, project_id)
    tag_id, revision_id = _add_tag(client, token, sequence, sequence["current_revision_id"])

    cases = json.loads((FIXTURES / "runs-utf16.json").read_text())["cases"]
    failures = []
    for case in cases:
        resp = client.patch(
            f"/api/sequences/{sequence['id']}/tags/{tag_id}",
            json={"expected_revision_id": revision_id, "title": case["title"], "runs": case["runs"]},
            headers=auth_headers(token),
        )
        assert resp.status_code == 200, (case["name"], resp.get_json())
        body = resp.get_json()
        revision_id = body["current_revision_id"]
        tag = next(t for t in body["current_revision"]["tags"] if t["at"] == 12000)
        tag_id = tag["id"]  # every write forks the revision with new tag ids
        if _canonical(tag["runs"]) != _canonical(case["expect"]):
            failures.append((case["name"], tag["runs"]))
    assert failures == []
