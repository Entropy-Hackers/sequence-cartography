"""M4: outline from heading paragraphs, level names, moving a section
boundary, breaks as paragraph attributes, and undo/redo via revert."""

from .conftest import auth_headers, register_and_login
from .test_sequences import _create_project, _create_ready_sequence


def _setup(client, app, length=100_000):
    token, _ = register_and_login(client)
    project_id = _create_project(client, token)
    sequence, _ = _create_ready_sequence(client, app, token, project_id, length=length)
    return token, sequence


def _style_id(sequence, name, target="paragraph"):
    return next(s["id"] for s in sequence["styles"] if s["name"] == name and s["target"] == target)


def _add(client, token, sequence, **body):
    resp = client.post(
        f"/api/sequences/{sequence['id']}/tags",
        json={"expected_revision_id": sequence["current_revision_id"], **body},
        headers=auth_headers(token),
    )
    assert resp.status_code == 201, resp.get_json()
    return resp.get_json()


def _patch_tag(client, token, sequence, tag_id, **body):
    return client.patch(
        f"/api/sequences/{sequence['id']}/tags/{tag_id}",
        json={"expected_revision_id": sequence["current_revision_id"], **body},
        headers=auth_headers(token),
    )


def _outline(sequence):
    return [(h["address"], h["title"], h["level"], h["start"], h["end"]) for h in sequence["current_revision"]["hierarchy"]]


def _tag(sequence, title):
    return next(t for t in sequence["current_revision"]["tags"] if t["title"] == title)


def test_heading_styles_open_sections_with_addresses(client, app, tmp_path, monkeypatch):
    """Abnahme 4: several ranks at one position, a later chapter; the
    nesting comes from the paragraph styles H1/H2."""
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    token, seq = _setup(client, app)
    h1, h2 = _style_id(seq, "H1"), _style_id(seq, "H2")

    first = seq["current_revision"]["tags"][0]
    seq = _patch_tag(client, token, seq, first["id"], title="Akt I", style_id=h1).get_json()
    seq = _add(client, token, seq, at=0, level=1, title="Szene 1", style_id=h2)
    seq = _add(client, token, seq, at=30_000, level=1, title="Szene 2", style_id=h2)
    seq = _add(client, token, seq, at=50_000, level=1, title="Body text")
    seq = _add(client, token, seq, at=60_000, level=1, title="Akt II", style_id=h1)

    assert _outline(seq) == [
        ("1", "Akt I", 1, 0, 60_000),
        ("1.1", "Szene 1", 2, 0, 30_000),
        ("1.2", "Szene 2", 2, 30_000, 60_000),
        ("2", "Akt II", 1, 60_000, 100_000),
    ]

    # a direct outline level overrides the style; 0 makes a heading body text
    seq = _patch_tag(client, token, seq, _tag(seq, "Szene 2")["id"], style={"outlineLevel": 0}).get_json()
    assert [row[1] for row in _outline(seq)] == ["Akt I", "Szene 1", "Akt II"]
    assert _outline(seq)[1][4] == 60_000


def test_level_names_come_with_the_outline(client, app, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    token, seq = _setup(client, app)
    first = seq["current_revision"]["tags"][0]
    _patch_tag(client, token, seq, first["id"], title="Erster Akt", style={"outlineLevel": 1})

    resp = client.patch(
        f"/api/sequences/{seq['id']}", json={"hierarchy_profile": {"1": " Akt ", "2": "Szene"}}, headers=auth_headers(token)
    )
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["hierarchy_profile"] == {"1": "Akt", "2": "Szene"}
    assert body["current_revision"]["hierarchy"][0]["level_name"] == "Akt"

    cleared = client.patch(
        f"/api/sequences/{seq['id']}", json={"hierarchy_profile": {"2": None}}, headers=auth_headers(token)
    ).get_json()
    assert cleared["hierarchy_profile"] == {"1": "Akt"}

    for bad in ({"0": "x"}, {"10": "x"}, {"a": "x"}, {"1": 5}, ["Akt"]):
        resp = client.patch(f"/api/sequences/{seq['id']}", json={"hierarchy_profile": bad}, headers=auth_headers(token))
        assert resp.status_code == 400, bad


def test_new_paragraph_can_start_on_a_new_page(client, app, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    token, seq = _setup(client, app)
    seq = _add(client, token, seq, at=40_000, level=1, title="Neue Seite", style={"pageBreakBefore": True, "x": None})
    assert _tag(seq, "Neue Seite")["style"] == {"pageBreakBefore": True}

    resp = client.post(
        f"/api/sequences/{seq['id']}/tags",
        json={"expected_revision_id": seq["current_revision_id"], "at": 1, "title": "x", "style": "bold"},
        headers=auth_headers(token),
    )
    assert resp.status_code == 400


def test_moving_a_section_boundary_keeps_the_paragraph_order(client, app, tmp_path, monkeypatch):
    """Abnahme 6: 'verschiebe die Grenze' -- a heading moves to another
    position; there it goes after what already sits there unless an
    ordinal puts it before."""
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    token, seq = _setup(client, app)
    seq = _add(client, token, seq, at=20_000, level=2, title="text between clips")
    seq = _add(client, token, seq, at=40_000, level=1, title="Kapitel 2", style={"outlineLevel": 1})

    moved = _patch_tag(client, token, seq, _tag(seq, "Kapitel 2")["id"], at=20_000)
    assert moved.status_code == 200
    seq = moved.get_json()
    chapter = _tag(seq, "Kapitel 2")
    assert (chapter["at"], chapter["ordinal"]) == (20_000, 1)
    assert _tag(seq, "text between clips")["ordinal"] == 0

    seq = _patch_tag(client, token, seq, chapter["id"], ordinal=0).get_json()
    assert _tag(seq, "Kapitel 2")["ordinal"] == 0
    assert _tag(seq, "text between clips")["ordinal"] == 1

    assert _patch_tag(client, token, seq, _tag(seq, "Kapitel 2")["id"], ordinal="x").status_code == 400


def test_revert_restores_an_earlier_revision_as_a_new_one(client, app, tmp_path, monkeypatch):
    """Undo/redo: the content comes back on a new revision on top; the
    history stays, and a stale expected revision is a 409."""
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    token, seq = _setup(client, app)
    original = seq["current_revision_id"]
    seq = _add(client, token, seq, at=40_000, level=1, title="Kapitel 2", style={"outlineLevel": 1})
    added = seq["current_revision_id"]

    undo = client.post(
        f"/api/sequences/{seq['id']}/revert",
        json={"expected_revision_id": added, "revision_id": original},
        headers=auth_headers(token),
    )
    assert undo.status_code == 200
    undone = undo.get_json()
    assert undone["current_revision_id"] not in (original, added)
    assert undone["current_revision"]["parent_revision_id"] == added
    assert [t["title"] for t in undone["current_revision"]["tags"]] == [""]
    assert len(undone["current_revision"]["placements"]) == 1

    redo = client.post(
        f"/api/sequences/{seq['id']}/revert",
        json={"expected_revision_id": undone["current_revision_id"], "revision_id": added},
        headers=auth_headers(token),
    ).get_json()
    assert sorted(t["title"] for t in redo["current_revision"]["tags"]) == ["", "Kapitel 2"]
    assert _outline(redo) == [("1", "Kapitel 2", 1, 40_000, 100_000)]

    stale = client.post(
        f"/api/sequences/{seq['id']}/revert",
        json={"expected_revision_id": added, "revision_id": original},
        headers=auth_headers(token),
    )
    assert stale.status_code == 409


def test_revert_rejects_a_revision_of_another_sequence(client, app, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    token, seq = _setup(client, app)
    project_id = seq["project_id"]
    other, _ = _create_ready_sequence(client, app, token, project_id)
    resp = client.post(
        f"/api/sequences/{seq['id']}/revert",
        json={"expected_revision_id": seq["current_revision_id"], "revision_id": other["current_revision_id"]},
        headers=auth_headers(token),
    )
    assert resp.status_code == 404


def test_revert_drops_styles_deleted_since(client, app, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    token, seq = _setup(client, app)
    style = client.post(
        f"/api/sequences/{seq['id']}/styles", json={"target": "paragraph", "name": "Tmp"}, headers=auth_headers(token)
    ).get_json()
    first = seq["current_revision"]["tags"][0]
    styled = _patch_tag(client, token, seq, first["id"], style_id=style["id"]).get_json()
    plain = _patch_tag(client, token, styled, _tag(styled, "")["id"], style_id=None).get_json()
    client.delete(f"/api/sequences/{seq['id']}/styles/{style['id']}", headers=auth_headers(token))

    back = client.post(
        f"/api/sequences/{seq['id']}/revert",
        json={"expected_revision_id": plain["current_revision_id"], "revision_id": styled["current_revision_id"]},
        headers=auth_headers(token),
    )
    assert back.status_code == 200
    assert back.get_json()["current_revision"]["tags"][0]["style_id"] is None


def test_reader_cannot_revert(client, app, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    token, seq = _setup(client, app)
    reader_token, _ = register_and_login(client, email="reader@example.com")
    client.post(
        f"/api/projects/{seq['project_id']}/members",
        json={"email": "reader@example.com", "role": "reader"},
        headers=auth_headers(token),
    )
    resp = client.post(
        f"/api/sequences/{seq['id']}/revert",
        json={"expected_revision_id": seq["current_revision_id"], "revision_id": seq["current_revision_id"]},
        headers=auth_headers(reader_token),
    )
    assert resp.status_code == 403
