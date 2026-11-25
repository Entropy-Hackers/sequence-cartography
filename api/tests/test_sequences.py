import io

from .conftest import auth_headers, create_analysis_run_with_suggestions, mark_source_ready, register_and_login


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


def test_create_sequence_from_ready_source(client, app, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    token, _ = register_and_login(client)
    project_id = _create_project(client, token)
    source_id = _upload_source(client, token, project_id)
    mark_source_ready(app, source_id, length=24000)

    resp = client.post(
        f"/api/projects/{project_id}/sequences",
        json={"title": "My Sequence", "source_id": source_id},
        headers=auth_headers(token),
    )
    assert resp.status_code == 201
    body = resp.get_json()
    assert body["title"] == "My Sequence"
    assert body["profile"] == "video"
    revision = body["current_revision"]
    assert revision["length"] == 24000
    assert len(revision["placements"]) == 1
    assert revision["placements"][0] == {
        "id": revision["placements"][0]["id"],
        "source_id": source_id,
        "source_start": 0,
        "source_end": 24000, "cuts": []}
    # every sequence starts with one real, blank, un-styled paragraph at
    # position 0 -- without it the leading stretch of tiles would have no
    # editable title at all (found live: the very start of a sequence
    # wasn't editable).
    assert len(revision["tags"]) == 1
    assert revision["tags"][0]["at"] == 0
    assert revision["tags"][0]["level"] == 1
    assert revision["tags"][0]["title"] == ""
    # body text, not a heading: no section yet
    assert revision["hierarchy"] == []


def test_create_sequence_rejects_not_ready_source(client, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    token, _ = register_and_login(client)
    project_id = _create_project(client, token)
    source_id = _upload_source(client, token, project_id)

    resp = client.post(
        f"/api/projects/{project_id}/sequences",
        json={"title": "Too Early", "source_id": source_id},
        headers=auth_headers(token),
    )
    assert resp.status_code == 409


def test_update_sequence_title(client, app, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    token, _ = register_and_login(client)
    project_id = _create_project(client, token)
    source_id = _upload_source(client, token, project_id)
    mark_source_ready(app, source_id, length=24000)
    sequence_id = client.post(
        f"/api/projects/{project_id}/sequences",
        json={"title": "Original Title", "source_id": source_id},
        headers=auth_headers(token),
    ).get_json()["id"]

    resp = client.patch(
        f"/api/sequences/{sequence_id}",
        json={"title": "Renamed In Place"},
        headers=auth_headers(token),
    )
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["title"] == "Renamed In Place"
    # full sequence payload, same shape as GET -- a caller must be able to
    # replace its whole sequence snapshot with this response without losing
    # the current revision's tags/placements.
    assert body["current_revision"]["id"]
    assert len(body["current_revision"]["tags"]) == 1

    get_resp = client.get(f"/api/sequences/{sequence_id}", headers=auth_headers(token))
    assert get_resp.get_json()["title"] == "Renamed In Place"


def test_update_sequence_page_layout(client, app, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    token, _ = register_and_login(client)
    project_id = _create_project(client, token)
    source_id = _upload_source(client, token, project_id)
    mark_source_ready(app, source_id, length=24000)
    created = client.post(
        f"/api/projects/{project_id}/sequences",
        json={"title": "Paged", "source_id": source_id},
        headers=auth_headers(token),
    ).get_json()
    assert created["page"] == {}
    url = f"/api/sequences/{created['id']}"

    resp = client.patch(url, json={"page": {"format": "A5", "marginTop": 30}}, headers=auth_headers(token))
    assert resp.status_code == 200
    assert resp.get_json()["page"] == {"format": "A5", "marginTop": 30}

    # merge: other keys stay, null clears one back to the default
    resp = client.patch(url, json={"page": {"orientation": "landscape", "marginTop": None}}, headers=auth_headers(token))
    assert resp.get_json()["page"] == {"format": "A5", "orientation": "landscape"}
    assert client.get(url, headers=auth_headers(token)).get_json()["page"] == {"format": "A5", "orientation": "landscape"}

    for bad in ({"format": "B7"}, {"orientation": "sideways"}, {"marginLeft": -1}, {"marginLeft": 250}, {"gutter": 5}):
        assert client.patch(url, json={"page": bad}, headers=auth_headers(token)).status_code == 400


def test_update_sequence_title_rejects_empty(client, app, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    token, _ = register_and_login(client)
    project_id = _create_project(client, token)
    source_id = _upload_source(client, token, project_id)
    mark_source_ready(app, source_id, length=24000)
    sequence_id = client.post(
        f"/api/projects/{project_id}/sequences",
        json={"title": "Original Title", "source_id": source_id},
        headers=auth_headers(token),
    ).get_json()["id"]

    resp = client.patch(
        f"/api/sequences/{sequence_id}",
        json={"title": "   "},
        headers=auth_headers(token),
    )
    assert resp.status_code == 400


def test_get_sequence_includes_hierarchy_from_tags(client, app, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    token, _ = register_and_login(client)
    project_id = _create_project(client, token)
    source_id = _upload_source(client, token, project_id)
    mark_source_ready(app, source_id, length=24000)

    sequence_id = client.post(
        f"/api/projects/{project_id}/sequences",
        json={"title": "Tagged", "source_id": source_id},
        headers=auth_headers(token),
    ).get_json()["id"]

    import uuid

    from seqcarto_api.models import SequenceRevision, StructureTag

    with app.app_context():
        session = app.extensions["db_sessionmaker"]()
        from seqcarto_api.models import Sequence

        sequence = session.get(Sequence, uuid.UUID(sequence_id))
        # The sequence already has its own default tag at position 0 (see
        # create_sequence) -- reuse it as "Part A" instead of inserting a
        # second, conflicting tag at the same position.
        default_tag = session.query(StructureTag).filter_by(
            revision_id=sequence.current_revision_id, at=0
        ).one()
        default_tag.title = "Part A"
        default_tag.style = {"outlineLevel": 1}
        session.add(StructureTag(revision_id=sequence.current_revision_id, at=12000, level=1, title="Part B",
                                 style={"outlineLevel": 1}))
        # a body paragraph opens no section
        session.add(StructureTag(revision_id=sequence.current_revision_id, at=6000, level=1, title="Body"))
        session.commit()
        session.close()

    resp = client.get(f"/api/sequences/{sequence_id}", headers=auth_headers(token))
    assert resp.status_code == 200
    hierarchy = resp.get_json()["current_revision"]["hierarchy"]
    assert [h["title"] for h in hierarchy] == ["Part A", "Part B"]
    assert hierarchy[0]["start"] == 0 and hierarchy[0]["end"] == 12000
    assert hierarchy[1]["start"] == 12000 and hierarchy[1]["end"] == 24000
    assert [h["address"] for h in hierarchy] == ["1", "2"]


def test_non_member_cannot_read_sequence(client, app, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    owner_token, _ = register_and_login(client, email="owner@example.com")
    other_token, _ = register_and_login(client, email="other@example.com")
    project_id = _create_project(client, owner_token)
    source_id = _upload_source(client, owner_token, project_id)
    mark_source_ready(app, source_id, length=24000)

    sequence_id = client.post(
        f"/api/projects/{project_id}/sequences",
        json={"title": "Private", "source_id": source_id},
        headers=auth_headers(owner_token),
    ).get_json()["id"]

    resp = client.get(f"/api/sequences/{sequence_id}", headers=auth_headers(other_token))
    assert resp.status_code == 403


def _create_ready_sequence(client, app, token, project_id, length=24000):
    source_id = _upload_source(client, token, project_id)
    mark_source_ready(app, source_id, length=length)
    sequence = client.post(
        f"/api/projects/{project_id}/sequences",
        json={"title": "Seq", "source_id": source_id},
        headers=auth_headers(token),
    ).get_json()
    return sequence, source_id


def test_add_tag_creates_new_revision_and_hierarchy(client, app, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    token, _ = register_and_login(client)
    project_id = _create_project(client, token)
    sequence, _ = _create_ready_sequence(client, app, token, project_id)

    resp = client.post(
        f"/api/sequences/{sequence['id']}/tags",
        json={
            "expected_revision_id": sequence["current_revision_id"], "at": 12000, "level": 1, "title": "Teil B",
            "style": {"outlineLevel": 1},
        },
        headers=auth_headers(token),
    )
    assert resp.status_code == 201
    body = resp.get_json()
    assert body["current_revision_id"] != sequence["current_revision_id"]
    revision = body["current_revision"]
    assert revision["parent_revision_id"] == sequence["current_revision_id"]
    # the default tag at position 0 (see create_sequence) is still there
    # alongside the one just added
    assert sorted(t["title"] for t in revision["tags"]) == ["", "Teil B"]
    # only the heading opens a section; the blank default paragraph is body text
    assert len(revision["hierarchy"]) == 1
    teil_b_tag = next(t for t in revision["tags"] if t["title"] == "Teil B")
    teil_b_section = next(h for h in revision["hierarchy"] if h["title"] == "Teil B")
    assert teil_b_section == {
        "tag_id": teil_b_tag["id"],
        "level": 1,
        "level_name": None,
        "address": "1",
        "title": "Teil B",
        "start": 12000,
        "end": 24000,
        "parent_index": None,
    }
    # the placement is cloned onto the new revision, not shared/mutated
    assert len(revision["placements"]) == 1


def test_add_tag_rejects_stale_revision(client, app, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    token, _ = register_and_login(client)
    project_id = _create_project(client, token)
    sequence, _ = _create_ready_sequence(client, app, token, project_id)

    resp = client.post(
        f"/api/sequences/{sequence['id']}/tags",
        json={"expected_revision_id": "00000000-0000-0000-0000-000000000000", "at": 1000, "level": 1, "title": "X"},
        headers=auth_headers(token),
    )
    assert resp.status_code == 409


def test_add_tag_requires_editor_role(client, app, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    owner_token, _ = register_and_login(client, email="owner@example.com")
    reader_token, _ = register_and_login(client, email="reader@example.com")
    project_id = _create_project(client, owner_token)
    client.post(
        f"/api/projects/{project_id}/members",
        json={"email": "reader@example.com", "role": "reader"},
        headers=auth_headers(owner_token),
    )
    sequence, _ = _create_ready_sequence(client, app, owner_token, project_id)

    resp = client.post(
        f"/api/sequences/{sequence['id']}/tags",
        json={"expected_revision_id": sequence["current_revision_id"], "at": 1000, "level": 1, "title": "X"},
        headers=auth_headers(reader_token),
    )
    assert resp.status_code == 403


def test_delete_tag(client, app, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    token, _ = register_and_login(client)
    project_id = _create_project(client, token)
    sequence, _ = _create_ready_sequence(client, app, token, project_id)

    added = client.post(
        f"/api/sequences/{sequence['id']}/tags",
        json={"expected_revision_id": sequence["current_revision_id"], "at": 12000, "level": 1, "title": "Teil B"},
        headers=auth_headers(token),
    ).get_json()
    tag_id = next(t["id"] for t in added["current_revision"]["tags"] if t["title"] == "Teil B")

    resp = client.delete(
        f"/api/sequences/{sequence['id']}/tags/{tag_id}",
        json={"expected_revision_id": added["current_revision_id"]},
        headers=auth_headers(token),
    )
    assert resp.status_code == 200
    # the default tag at position 0 (see create_sequence) is still there
    remaining = resp.get_json()["current_revision"]["tags"]
    assert len(remaining) == 1
    assert remaining[0]["title"] == ""


def test_delete_tag_missing_returns_404(client, app, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    token, _ = register_and_login(client)
    project_id = _create_project(client, token)
    sequence, _ = _create_ready_sequence(client, app, token, project_id)

    resp = client.delete(
        f"/api/sequences/{sequence['id']}/tags/00000000-0000-0000-0000-000000000000",
        json={"expected_revision_id": sequence["current_revision_id"]},
        headers=auth_headers(token),
    )
    assert resp.status_code == 404


def test_adopt_suggestions_remaps_positions_and_dedupes(client, app, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    token, _ = register_and_login(client)
    project_id = _create_project(client, token)
    sequence, source_id = _create_ready_sequence(client, app, token, project_id, length=24000)
    run_id = create_analysis_run_with_suggestions(app, source_id, [6000, 12000, 18000])

    resp = client.post(
        f"/api/sequences/{sequence['id']}/tags/from-suggestions",
        json={"expected_revision_id": sequence["current_revision_id"], "analysis_run_id": run_id},
        headers=auth_headers(token),
    )
    assert resp.status_code == 201
    body = resp.get_json()
    assert body["adopted_count"] == 3
    # the default tag at position 0 (see create_sequence) has origin
    # "manual" -- filter to the adopted ones specifically.
    tags = sorted(
        (t for t in body["current_revision"]["tags"] if t["origin"] == "suggestion"), key=lambda t: t["at"]
    )
    assert [t["at"] for t in tags] == [6000, 12000, 18000]
    # each adopted cut is a heading paragraph at outline level 2 (a scene);
    # the default blank paragraph before them is body text
    assert all(t["level"] == 1 and t["style"] == {"outlineLevel": 2} for t in tags)
    hierarchy = body["current_revision"]["hierarchy"]
    assert [(h["address"], h["level"], h["start"], h["end"]) for h in hierarchy] == [
        ("1", 2, 6000, 12000),
        ("2", 2, 12000, 18000),
        ("3", 2, 18000, 24000),
    ]

    # adopting the same run again must not duplicate tags at the same position
    again = client.post(
        f"/api/sequences/{sequence['id']}/tags/from-suggestions",
        json={"expected_revision_id": body["current_revision_id"], "analysis_run_id": run_id},
        headers=auth_headers(token),
    )
    assert again.status_code == 201
    assert again.get_json()["adopted_count"] == 0
    # 3 adopted + the default tag at position 0
    assert len(again.get_json()["current_revision"]["tags"]) == 4


def test_move_tag_repositions_without_losing_title(client, app, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    token, _ = register_and_login(client)
    project_id = _create_project(client, token)
    sequence, _ = _create_ready_sequence(client, app, token, project_id)

    added = client.post(
        f"/api/sequences/{sequence['id']}/tags",
        json={"expected_revision_id": sequence["current_revision_id"], "at": 12000, "level": 1, "title": "Teil B"},
        headers=auth_headers(token),
    ).get_json()
    tag_id = next(t["id"] for t in added["current_revision"]["tags"] if t["title"] == "Teil B")

    moved = client.patch(
        f"/api/sequences/{sequence['id']}/tags/{tag_id}",
        json={"expected_revision_id": added["current_revision_id"], "at": 15000},
        headers=auth_headers(token),
    )
    assert moved.status_code == 200
    # the move forks a new revision, so every tag (including the default
    # one at position 0) gets a brand-new id -- find the moved one by
    # title, which this patch didn't touch, not by its old id.
    tags = moved.get_json()["current_revision"]["tags"]
    assert len(tags) == 2
    moved_tag = next(t for t in tags if t["title"] == "Teil B")
    assert moved_tag["at"] == 15000


def test_move_tag_missing_returns_404(client, app, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    token, _ = register_and_login(client)
    project_id = _create_project(client, token)
    sequence, _ = _create_ready_sequence(client, app, token, project_id)

    resp = client.patch(
        f"/api/sequences/{sequence['id']}/tags/00000000-0000-0000-0000-000000000000",
        json={"expected_revision_id": sequence["current_revision_id"], "at": 1000},
        headers=auth_headers(token),
    )
    assert resp.status_code == 404


def _add_tag(client, token, sequence, revision_id, **tag_kwargs):
    # Every sequence already starts with one default tag at position 0
    # (see create_sequence) -- tags[0] is not necessarily the one just
    # added, so find it by the position it was created at instead.
    body = {"expected_revision_id": revision_id, "at": 12000, "level": 1, "title": "Teil B"}
    body.update(tag_kwargs)
    added = client.post(
        f"/api/sequences/{sequence['id']}/tags",
        json=body,
        headers=auth_headers(token),
    ).get_json()
    tag = next(t for t in added["current_revision"]["tags"] if t["at"] == body["at"])
    return tag["id"], added["current_revision_id"]


def test_update_tag_title_only_keeps_at_and_level(client, app, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    token, _ = register_and_login(client)
    project_id = _create_project(client, token)
    sequence, _ = _create_ready_sequence(client, app, token, project_id)
    tag_id, revision_id = _add_tag(client, token, sequence, sequence["current_revision_id"])

    resp = client.patch(
        f"/api/sequences/{sequence['id']}/tags/{tag_id}",
        json={"expected_revision_id": revision_id, "title": "Umbenannt"},
        headers=auth_headers(token),
    )
    assert resp.status_code == 200
    # tags[0] is not necessarily the patched tag (the default tag at
    # position 0 is also still in the list) -- find it by its unchanged
    # position instead.
    tag = next(t for t in resp.get_json()["current_revision"]["tags"] if t["at"] == 12000)
    assert tag["title"] == "Umbenannt"
    assert tag["at"] == 12000
    assert tag["level"] == 1


def test_update_tag_level_only_keeps_at_and_title(client, app, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    token, _ = register_and_login(client)
    project_id = _create_project(client, token)
    sequence, _ = _create_ready_sequence(client, app, token, project_id)
    tag_id, revision_id = _add_tag(client, token, sequence, sequence["current_revision_id"])

    resp = client.patch(
        f"/api/sequences/{sequence['id']}/tags/{tag_id}",
        json={"expected_revision_id": revision_id, "level": 3},
        headers=auth_headers(token),
    )
    assert resp.status_code == 200
    tag = next(t for t in resp.get_json()["current_revision"]["tags"] if t["at"] == 12000)
    assert tag["level"] == 3
    assert tag["at"] == 12000
    assert tag["title"] == "Teil B"


def test_update_tag_at_and_title_together(client, app, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    token, _ = register_and_login(client)
    project_id = _create_project(client, token)
    sequence, _ = _create_ready_sequence(client, app, token, project_id)
    tag_id, revision_id = _add_tag(client, token, sequence, sequence["current_revision_id"])

    resp = client.patch(
        f"/api/sequences/{sequence['id']}/tags/{tag_id}",
        json={"expected_revision_id": revision_id, "at": 20000, "title": "Neu"},
        headers=auth_headers(token),
    )
    assert resp.status_code == 200
    tag = next(t for t in resp.get_json()["current_revision"]["tags"] if t["title"] == "Neu")
    assert tag["at"] == 20000
    assert tag["title"] == "Neu"
    assert tag["level"] == 1


def test_new_tag_has_empty_style_by_default(client, app, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    token, _ = register_and_login(client)
    project_id = _create_project(client, token)
    sequence, _ = _create_ready_sequence(client, app, token, project_id)
    _tag_id, revision_id = _add_tag(client, token, sequence, sequence["current_revision_id"])

    resp = client.get(f"/api/sequences/{sequence['id']}", headers=auth_headers(token))
    assert resp.get_json()["current_revision"]["tags"][0]["style"] == {}


def test_update_tag_style_merges_shallowly(client, app, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    token, _ = register_and_login(client)
    project_id = _create_project(client, token)
    sequence, _ = _create_ready_sequence(client, app, token, project_id)
    tag_id, revision_id = _add_tag(client, token, sequence, sequence["current_revision_id"])

    first = client.patch(
        f"/api/sequences/{sequence['id']}/tags/{tag_id}",
        json={"expected_revision_id": revision_id, "style": {"color": "#ff0000", "bold": True}},
        headers=auth_headers(token),
    )
    assert first.status_code == 200
    body = first.get_json()
    # tags[0] is not necessarily the patched tag (the default tag at
    # position 0 is still in the list too) -- find it by its unchanged
    # position instead.
    tag = next(t for t in body["current_revision"]["tags"] if t["at"] == 12000)
    assert tag["style"] == {"color": "#ff0000", "bold": True}

    # every structure edit forks a new revision with freshly-created tag
    # rows (new ids) -- the second patch must target THIS tag's new id,
    # not the one from before the first patch.
    second = client.patch(
        f"/api/sequences/{sequence['id']}/tags/{tag['id']}",
        json={"expected_revision_id": body["current_revision_id"], "style": {"color": "#00ff00"}},
        headers=auth_headers(token),
    )
    assert second.status_code == 200
    tag = next(t for t in second.get_json()["current_revision"]["tags"] if t["at"] == 12000)
    assert tag["style"] == {"color": "#00ff00", "bold": True}


def test_update_tag_style_null_value_clears_key(client, app, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    token, _ = register_and_login(client)
    project_id = _create_project(client, token)
    sequence, _ = _create_ready_sequence(client, app, token, project_id)
    tag_id, revision_id = _add_tag(client, token, sequence, sequence["current_revision_id"])

    first = client.patch(
        f"/api/sequences/{sequence['id']}/tags/{tag_id}",
        json={"expected_revision_id": revision_id, "style": {"color": "#ff0000", "bold": True}},
        headers=auth_headers(token),
    )
    body = first.get_json()
    new_tag_id = next(t for t in body["current_revision"]["tags"] if t["at"] == 12000)["id"]

    second = client.patch(
        f"/api/sequences/{sequence['id']}/tags/{new_tag_id}",
        json={"expected_revision_id": body["current_revision_id"], "style": {"bold": None}},
        headers=auth_headers(token),
    )
    tag = next(t for t in second.get_json()["current_revision"]["tags"] if t["at"] == 12000)
    assert tag["style"] == {"color": "#ff0000"}


def test_update_tag_style_must_be_object(client, app, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    token, _ = register_and_login(client)
    project_id = _create_project(client, token)
    sequence, _ = _create_ready_sequence(client, app, token, project_id)
    tag_id, revision_id = _add_tag(client, token, sequence, sequence["current_revision_id"])

    resp = client.patch(
        f"/api/sequences/{sequence['id']}/tags/{tag_id}",
        json={"expected_revision_id": revision_id, "style": "not-an-object"},
        headers=auth_headers(token),
    )
    assert resp.status_code == 400


def test_update_tag_with_no_fields_returns_400(client, app, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    token, _ = register_and_login(client)
    project_id = _create_project(client, token)
    sequence, _ = _create_ready_sequence(client, app, token, project_id)
    tag_id, revision_id = _add_tag(client, token, sequence, sequence["current_revision_id"])

    resp = client.patch(
        f"/api/sequences/{sequence['id']}/tags/{tag_id}",
        json={"expected_revision_id": revision_id},
        headers=auth_headers(token),
    )
    assert resp.status_code == 400


def test_update_tag_invalid_level_returns_400(client, app, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    token, _ = register_and_login(client)
    project_id = _create_project(client, token)
    sequence, _ = _create_ready_sequence(client, app, token, project_id)
    tag_id, revision_id = _add_tag(client, token, sequence, sequence["current_revision_id"])

    resp = client.patch(
        f"/api/sequences/{sequence['id']}/tags/{tag_id}",
        json={"expected_revision_id": revision_id, "level": 0},
        headers=auth_headers(token),
    )
    assert resp.status_code == 400


def _create_style(client, token, sequence, target="paragraph", name="Heading 1", attributes=None):
    resp = client.post(
        f"/api/sequences/{sequence['id']}/styles",
        json={"target": target, "name": name, "attributes": attributes or {"bold": True, "size": 24}},
        headers=auth_headers(token),
    )
    return resp.get_json()


def test_create_and_list_styles(client, app, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    token, _ = register_and_login(client)
    project_id = _create_project(client, token)
    sequence, _ = _create_ready_sequence(client, app, token, project_id)

    created = _create_style(client, token, sequence, target="paragraph", name="Heading 1")
    assert created["target"] == "paragraph"
    assert created["name"] == "Heading 1"
    assert created["attributes"] == {"bold": True, "size": 24}

    clip_style = _create_style(
        client, token, sequence, target="character", name="Betont", attributes={"clipSize": 60}
    )
    assert clip_style["target"] == "character"

    # every sequence already starts with its own seeded default styles
    # (see create_sequence) -- check the two just created are *among*
    # them, not that they're the only ones.
    listed = client.get(f"/api/sequences/{sequence['id']}/styles", headers=auth_headers(token)).get_json()
    assert {created["id"], clip_style["id"]} <= {s["id"] for s in listed}

    text_only = client.get(
        f"/api/sequences/{sequence['id']}/styles?target=paragraph", headers=auth_headers(token)
    ).get_json()
    assert all(s["target"] == "paragraph" for s in text_only)
    assert created["id"] in {s["id"] for s in text_only}
    assert clip_style["id"] not in {s["id"] for s in text_only}

    # GET /sequences/<id> embeds the sequence's own styles too.
    seq_body = client.get(f"/api/sequences/{sequence['id']}", headers=auth_headers(token)).get_json()
    assert {created["id"], clip_style["id"]} <= {s["id"] for s in seq_body["styles"]}


def test_create_style_requires_valid_target(client, app, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    token, _ = register_and_login(client)
    project_id = _create_project(client, token)
    sequence, _ = _create_ready_sequence(client, app, token, project_id)

    resp = client.post(
        f"/api/sequences/{sequence['id']}/styles",
        json={"target": "text", "name": "Bad"},
        headers=auth_headers(token),
    )
    assert resp.status_code == 400


def test_update_style_merges_attributes_and_propagates(client, app, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    token, _ = register_and_login(client)
    project_id = _create_project(client, token)
    sequence, _ = _create_ready_sequence(client, app, token, project_id)
    style = _create_style(client, token, sequence, attributes={"bold": True, "size": 24})

    # "apply current formatting to the style": PATCH the style itself.
    resp = client.patch(
        f"/api/sequences/{sequence['id']}/styles/{style['id']}",
        json={"attributes": {"color": "#ff0000", "bold": None}},
        headers=auth_headers(token),
    )
    assert resp.status_code == 200
    updated = resp.get_json()
    assert updated["attributes"] == {"size": 24, "color": "#ff0000"}

    # A tag referencing the style sees the propagated change immediately
    # -- no revision fork needed, styles aren't part of a revision.
    tag_id, revision_id = _add_tag(client, token, sequence, sequence["current_revision_id"], style_id=style["id"])
    tag = client.get(f"/api/sequences/{sequence['id']}", headers=auth_headers(token)).get_json()
    tag_out = next(t for t in tag["current_revision"]["tags"] if t["id"] == tag_id)
    assert tag_out["style_id"] == style["id"]


def test_delete_style_clears_references(client, app, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    token, _ = register_and_login(client)
    project_id = _create_project(client, token)
    sequence, _ = _create_ready_sequence(client, app, token, project_id)
    style = _create_style(client, token, sequence)
    tag_id, revision_id = _add_tag(client, token, sequence, sequence["current_revision_id"], style_id=style["id"])

    resp = client.delete(f"/api/sequences/{sequence['id']}/styles/{style['id']}", headers=auth_headers(token))
    assert resp.status_code == 204

    seq_body = client.get(f"/api/sequences/{sequence['id']}", headers=auth_headers(token)).get_json()
    # the sequence's own seeded default styles are still there -- only the
    # just-deleted one is gone.
    assert style["id"] not in {s["id"] for s in seq_body["styles"]}
    assert all(t["style_id"] is None for t in seq_body["current_revision"]["tags"])


def test_add_tag_rejects_style_id_from_another_sequence(client, app, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    token, _ = register_and_login(client)
    project_id = _create_project(client, token)
    sequence_a, _ = _create_ready_sequence(client, app, token, project_id)
    sequence_b, _ = _create_ready_sequence(client, app, token, project_id)
    style_on_b = _create_style(client, token, sequence_b)

    resp = client.post(
        f"/api/sequences/{sequence_a['id']}/tags",
        json={
            "expected_revision_id": sequence_a["current_revision_id"],
            "at": 12000, "level": 1, "title": "Teil B", "style_id": style_on_b["id"],
        },
        headers=auth_headers(token),
    )
    assert resp.status_code == 404


def test_update_tag_style_id_sets_and_clears(client, app, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    token, _ = register_and_login(client)
    project_id = _create_project(client, token)
    sequence, _ = _create_ready_sequence(client, app, token, project_id)
    style = _create_style(client, token, sequence)
    tag_id, revision_id = _add_tag(client, token, sequence, sequence["current_revision_id"])

    first = client.patch(
        f"/api/sequences/{sequence['id']}/tags/{tag_id}",
        json={"expected_revision_id": revision_id, "style_id": style["id"]},
        headers=auth_headers(token),
    )
    assert first.status_code == 200
    body = first.get_json()
    tag = next(t for t in body["current_revision"]["tags"] if t["at"] == 12000)
    assert tag["style_id"] == style["id"]

    second = client.patch(
        f"/api/sequences/{sequence['id']}/tags/{tag['id']}",
        json={"expected_revision_id": body["current_revision_id"], "style_id": None},
        headers=auth_headers(token),
    )
    assert second.status_code == 200
    tag = next(t for t in second.get_json()["current_revision"]["tags"] if t["at"] == 12000)
    assert tag["style_id"] is None


def test_create_and_list_features(client, app, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    token, _ = register_and_login(client)
    project_id = _create_project(client, token)
    sequence, _ = _create_ready_sequence(client, app, token, project_id)

    resp = client.post(
        f"/api/sequences/{sequence['id']}/features",
        json={"type": "clip_style", "start": 1000, "end": 5000, "properties": {"scale": 1.5}},
        headers=auth_headers(token),
    )
    assert resp.status_code == 201
    feature = resp.get_json()
    assert feature["type"] == "clip_style"
    assert feature["start"] == 1000
    assert feature["end"] == 5000
    assert feature["properties"] == {"scale": 1.5}
    assert feature["style_id"] is None

    listed = client.get(f"/api/sequences/{sequence['id']}/features", headers=auth_headers(token)).get_json()
    assert [f["id"] for f in listed] == [feature["id"]]

    # GET /sequences/<id> embeds the sequence's own clip features too.
    seq_body = client.get(f"/api/sequences/{sequence['id']}", headers=auth_headers(token)).get_json()
    assert [f["id"] for f in seq_body["features"]] == [feature["id"]]


def test_create_feature_requires_type_and_start(client, app, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    token, _ = register_and_login(client)
    project_id = _create_project(client, token)
    sequence, _ = _create_ready_sequence(client, app, token, project_id)

    resp = client.post(
        f"/api/sequences/{sequence['id']}/features",
        json={"start": 1000},
        headers=auth_headers(token),
    )
    assert resp.status_code == 400


def test_update_feature_merges_properties_and_sets_style(client, app, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    token, _ = register_and_login(client)
    project_id = _create_project(client, token)
    sequence, _ = _create_ready_sequence(client, app, token, project_id)
    style = _create_style(client, token, sequence, target="character", name="Tiny Clip", attributes={"clipSize": 24})

    created = client.post(
        f"/api/sequences/{sequence['id']}/features",
        json={"type": "clip_style", "start": 1000, "end": 5000, "properties": {"scale": 1.5, "indent": 10}},
        headers=auth_headers(token),
    ).get_json()

    resp = client.patch(
        f"/api/sequences/{sequence['id']}/features/{created['id']}",
        json={"properties": {"scale": None}, "style_id": style["id"]},
        headers=auth_headers(token),
    )
    assert resp.status_code == 200
    updated = resp.get_json()
    assert updated["properties"] == {"indent": 10}
    assert updated["style_id"] == style["id"]


def test_create_feature_rejects_style_id_with_wrong_target(client, app, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    token, _ = register_and_login(client)
    project_id = _create_project(client, token)
    sequence, _ = _create_ready_sequence(client, app, token, project_id)
    text_style = _create_style(client, token, sequence, target="paragraph")

    resp = client.post(
        f"/api/sequences/{sequence['id']}/features",
        json={"type": "clip_style", "start": 0, "end": 1000, "style_id": text_style["id"]},
        headers=auth_headers(token),
    )
    assert resp.status_code == 404


def test_delete_feature(client, app, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    token, _ = register_and_login(client)
    project_id = _create_project(client, token)
    sequence, _ = _create_ready_sequence(client, app, token, project_id)
    created = client.post(
        f"/api/sequences/{sequence['id']}/features",
        json={"type": "clip_style", "start": 0, "end": 1000},
        headers=auth_headers(token),
    ).get_json()

    resp = client.delete(f"/api/sequences/{sequence['id']}/features/{created['id']}", headers=auth_headers(token))
    assert resp.status_code == 204

    listed = client.get(f"/api/sequences/{sequence['id']}/features", headers=auth_headers(token)).get_json()
    assert listed == []


def _post_tag(client, token, sequence_id, revision_id, **fields):
    return client.post(
        f"/api/sequences/{sequence_id}/tags",
        json={"expected_revision_id": revision_id, **fields},
        headers=auth_headers(token),
    )


def test_several_empty_paragraphs_at_one_position(client, app, tmp_path, monkeypatch):
    """Return three times in a row: three paragraphs at one position,
    kept apart by ordinal -- inserting at an ordinal shifts the rest."""
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    token, _ = register_and_login(client)
    project_id = _create_project(client, token)
    sequence, _ = _create_ready_sequence(client, app, token, project_id)

    rev = sequence["current_revision_id"]
    for title in ("c", "b"):
        resp = _post_tag(client, token, sequence["id"], rev, at=12000, level=1, title=title, ordinal=0)
        assert resp.status_code == 201
        rev = resp.get_json()["current_revision_id"]
    resp = _post_tag(client, token, sequence["id"], rev, at=12000, level=1, title="a", ordinal=0)
    revision = resp.get_json()["current_revision"]

    at_12000 = sorted((t["ordinal"], t["title"]) for t in revision["tags"] if t["at"] == 12000)
    assert at_12000 == [(0, "a"), (1, "b"), (2, "c")]
    # body paragraphs: no sections
    assert revision["hierarchy"] == []


def test_tag_without_ordinal_goes_last_at_its_position(client, app, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    token, _ = register_and_login(client)
    project_id = _create_project(client, token)
    sequence, _ = _create_ready_sequence(client, app, token, project_id)

    resp = _post_tag(client, token, sequence["id"], sequence["current_revision_id"], at=0, level=1, title="second")
    revision = resp.get_json()["current_revision"]
    assert sorted((t["ordinal"], t["title"]) for t in revision["tags"]) == [(0, ""), (1, "second")]


def test_empty_paragraph_at_the_sequence_end(client, app, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    token, _ = register_and_login(client)
    project_id = _create_project(client, token)
    sequence, _ = _create_ready_sequence(client, app, token, project_id)

    resp = _post_tag(
        client, token, sequence["id"], sequence["current_revision_id"], at=24000, level=1, title="",
        style={"outlineLevel": 1},
    )
    assert resp.status_code == 201
    revision = resp.get_json()["current_revision"]
    assert revision["hierarchy"][-1]["start"] == revision["hierarchy"][-1]["end"] == 24000
    # and the sequence stays readable
    assert client.get(f"/api/sequences/{sequence['id']}", headers=auth_headers(token)).status_code == 200


def test_tag_past_the_sequence_end_is_rejected_not_stored(client, app, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    token, _ = register_and_login(client)
    project_id = _create_project(client, token)
    sequence, _ = _create_ready_sequence(client, app, token, project_id)

    resp = _post_tag(client, token, sequence["id"], sequence["current_revision_id"], at=24001, level=1, title="")
    assert resp.status_code == 400
    assert client.get(f"/api/sequences/{sequence['id']}", headers=auth_headers(token)).status_code == 200


def test_paragraph_text_has_no_length_limit():
    # Found live: paragraphs longer than 255 characters failed to save
    # (structure_tags.title was VARCHAR(255) in Postgres).
    from sqlalchemy import Text

    from seqcarto_api.models import StructureTag

    assert isinstance(StructureTag.__table__.c.title.type, Text)
    assert getattr(StructureTag.__table__.c.title.type, "length", None) is None


def test_new_sequence_seeds_linked_character_and_paragraph_styles(client, app, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    token, _ = register_and_login(client)
    project_id = _create_project(client, token)
    sequence, _ = _create_ready_sequence(client, app, token, project_id)
    styles = sequence["styles"]
    chars = {s["name"]: s for s in styles if s["target"] == "character"}
    paras = {s["name"]: s for s in styles if s["target"] == "paragraph"}
    assert {"Title", "H1", "H2", "H3", "H4", "Text", "Clip", "Clip klein", "Clip groß"} == set(chars)
    assert {"Title", "H1", "H2", "H3", "H4", "Text"} == set(paras)
    assert paras["H1"]["attributes"]["charStyleId"] == chars["H1"]["id"]
    assert chars["Clip"]["attributes"] == {"clipView": "om", "clipSize": 42}


def test_tag_takes_paragraph_and_character_style(client, app, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    token, _ = register_and_login(client)
    project_id = _create_project(client, token)
    sequence, _ = _create_ready_sequence(client, app, token, project_id)
    para = _create_style(client, token, sequence, target="paragraph", name="Zitat", attributes={"indent": 32})
    char = _create_style(client, token, sequence, target="character", name="Kursiv", attributes={"italic": True})
    tag = sequence["current_revision"]["tags"][0]

    resp = client.patch(
        f"/api/sequences/{sequence['id']}/tags/{tag['id']}",
        json={"expected_revision_id": sequence["current_revision_id"], "style_id": para["id"], "char_style_id": char["id"]},
        headers=auth_headers(token),
    )
    assert resp.status_code == 200
    body = resp.get_json()
    new_tag = body["current_revision"]["tags"][0]
    assert (new_tag["style_id"], new_tag["char_style_id"]) == (para["id"], char["id"])

    # kinds are not interchangeable
    resp = client.patch(
        f"/api/sequences/{sequence['id']}/tags/{new_tag['id']}",
        json={"expected_revision_id": body["current_revision_id"], "char_style_id": para["id"]},
        headers=auth_headers(token),
    )
    assert resp.status_code == 404

    # a structure edit (fork) keeps both
    resp = client.patch(
        f"/api/sequences/{sequence['id']}/tags/{new_tag['id']}",
        json={"expected_revision_id": body["current_revision_id"], "title": "Hallo"},
        headers=auth_headers(token),
    )
    forked = resp.get_json()["current_revision"]["tags"][0]
    assert (forked["style_id"], forked["char_style_id"]) == (para["id"], char["id"])

    # deleting the character style unlinks it everywhere
    client.delete(f"/api/sequences/{sequence['id']}/styles/{char['id']}", headers=auth_headers(token))
    seq_body = client.get(f"/api/sequences/{sequence['id']}", headers=auth_headers(token)).get_json()
    assert seq_body["current_revision"]["tags"][0]["char_style_id"] is None


def test_paragraph_style_links_only_a_character_style(client, app, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    token, _ = register_and_login(client)
    project_id = _create_project(client, token)
    sequence, _ = _create_ready_sequence(client, app, token, project_id)
    char = _create_style(client, token, sequence, target="character", name="Fett", attributes={"bold": True})
    para = _create_style(client, token, sequence, target="paragraph", name="Absatz", attributes={})
    url = f"/api/sequences/{sequence['id']}/styles/{para['id']}"

    resp = client.patch(url, json={"attributes": {"charStyleId": char["id"]}}, headers=auth_headers(token))
    assert resp.status_code == 200
    assert resp.get_json()["attributes"]["charStyleId"] == char["id"]
    assert client.patch(url, json={"attributes": {"charStyleId": para["id"]}}, headers=auth_headers(token)).status_code == 404

    client.delete(f"/api/sequences/{sequence['id']}/styles/{char['id']}", headers=auth_headers(token))
    styles = client.get(f"/api/sequences/{sequence['id']}/styles", headers=auth_headers(token)).get_json()
    assert "charStyleId" not in next(s for s in styles if s["id"] == para["id"])["attributes"]


def test_tag_runs_set_kept_across_forks_and_clamped(client, app, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    token, _ = register_and_login(client)
    project_id = _create_project(client, token)
    sequence, _ = _create_ready_sequence(client, app, token, project_id)
    tag_id, revision_id = _add_tag(
        client, token, sequence, sequence["current_revision_id"],
        title="Hallo Welt", runs=[{"start": 0, "end": 5, "style": {"bold": True}}],
    )
    body = client.get(f"/api/sequences/{sequence['id']}", headers=auth_headers(token)).get_json()
    tag = next(t for t in body["current_revision"]["tags"] if t["at"] == 12000)
    assert tag["runs"] == [{"start": 0, "end": 5, "style": {"bold": True}}]

    # another tag's edit forks the revision: the runs come along
    default_tag = next(t for t in body["current_revision"]["tags"] if t["at"] == 0)
    body = client.patch(
        f"/api/sequences/{sequence['id']}/tags/{default_tag['id']}",
        json={"expected_revision_id": revision_id, "title": "Anfang"},
        headers=auth_headers(token),
    ).get_json()
    tag = next(t for t in body["current_revision"]["tags"] if t["at"] == 12000)
    assert tag["runs"] == [{"start": 0, "end": 5, "style": {"bold": True}}]

    # a shorter text clamps them; a run without style or range goes
    resp = client.patch(
        f"/api/sequences/{sequence['id']}/tags/{tag['id']}",
        json={
            "expected_revision_id": body["current_revision_id"],
            "title": "Hal",
            "runs": [{"start": 1, "end": 9, "style": {"italic": True}}, {"start": 2, "end": 2, "style": {"bold": True}}],
        },
        headers=auth_headers(token),
    )
    assert resp.status_code == 200
    tag = next(t for t in resp.get_json()["current_revision"]["tags"] if t["at"] == 12000)
    assert tag["runs"] == [{"start": 1, "end": 3, "style": {"italic": True}}]

    bad = client.patch(
        f"/api/sequences/{sequence['id']}/tags/{tag['id']}",
        json={"expected_revision_id": resp.get_json()["current_revision_id"], "runs": "bold"},
        headers=auth_headers(token),
    )
    assert bad.status_code == 400


def test_tag_runs_count_utf16_units(client, app, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    token, _ = register_and_login(client)
    project_id = _create_project(client, token)
    sequence, _ = _create_ready_sequence(client, app, token, project_id)
    # "a😀b" is 4 UTF-16 units in the browser: a run over "b" is [3, 4)
    _add_tag(
        client, token, sequence, sequence["current_revision_id"],
        title="a\U0001F600b", runs=[{"start": 3, "end": 4, "style": {"bold": True}}],
    )
    body = client.get(f"/api/sequences/{sequence['id']}", headers=auth_headers(token)).get_json()
    tag = next(t for t in body["current_revision"]["tags"] if t["at"] == 12000)
    assert tag["runs"] == [{"start": 3, "end": 4, "style": {"bold": True}}]
