"""Stretches of a document go into another (docs/konzept-rohsequenzen.md
section 5): clips with their cuts, texts, styles, clip formats -- and out
of one, by revision, so what was cut stays pasteable."""

import uuid

from sqlalchemy.orm import Session

from seqcarto_api.importer import import_work
from seqcarto_api.models import Project, Sequence

from .conftest import auth_headers, register_and_login
from .test_importer import _work


def _setup(app, client, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path / "storage"))
    token, _ = register_and_login(client, email="a@example.com")
    reader, _ = register_and_login(client, email="b@example.com")
    stranger, _ = register_and_login(client, email="c@example.com")
    first = client.post("/api/projects", json={"name": "Genetics", "kind": "genetics"}, headers=auth_headers(token)).get_json()["id"]
    second = client.post("/api/projects", json={"name": "Andere", "kind": "genetics"}, headers=auth_headers(token)).get_json()["id"]
    client.post(f"/api/projects/{second}/members", json={"email": "b@example.com", "role": "reader"}, headers=auth_headers(token))
    folder, data = _work(tmp_path)
    with Session(app.extensions["db_engine"]) as session:
        genome = import_work(session, session.get(Project, uuid.UUID(first)), folder, [data])
        host = import_work(session, session.get(Project, uuid.UUID(second)), folder, [data])
        session.commit()
        docs = {p: session.query(Sequence).filter_by(project_id=uuid.UUID(p)).one() for p in (first, second)}
        ids = {p: (str(d.id), str(d.current_revision_id)) for p, d in docs.items()}
        genome_id, host_id = str(genome.id), str(host.id)
    return token, reader, stranger, ids[first], ids[second], genome_id, host_id


def _get(client, token, doc):
    return client.get(f"/api/sequences/{doc}", headers=auth_headers(token)).get_json()


def test_a_stretch_goes_into_a_document_of_another_project(app, client, tmp_path, monkeypatch):
    token, reader, stranger, (src, src_rev), (dst, dst_rev), genome, host = _setup(app, client, tmp_path, monkeypatch)
    origin = _get(client, token, src)
    at_90 = [t for t in origin["current_revision"]["tags"] if t["at"] == 90]
    assert [t["title"] for t in sorted(at_90, key=lambda t: t["ordinal"])] == ["Ende", "zweites Gen"]
    feature = client.post(f"/api/sequences/{src}/features", json={"type": "clip_style", "start": 90, "end": 150, "properties": {"clipSize": 80}},
                          headers=auth_headers(token))
    assert feature.status_code == 201
    stretch = {"sequence_id": src, "revision_id": src_rev, "start": 90, "end": 150, "tags": [t["id"] for t in at_90]}
    paste = lambda who, body: client.post(f"/api/sequences/{dst}/range/paste", json=body, headers=auth_headers(who))  # noqa: E731

    assert paste(token, {"expected_revision_id": dst_rev, "at": 45, "ordinal": 0, "from": stretch}).status_code == 400  # not a boundary
    assert paste(token, {"expected_revision_id": dst_rev, "at": 90, "ordinal": 0, "from": {**stretch, "start": 30}}).status_code == 400
    assert paste(reader, {"expected_revision_id": dst_rev, "at": 90, "ordinal": 0, "from": stretch}).status_code == 403
    assert paste(token, {"expected_revision_id": dst_rev, "at": 90, "ordinal": 0, "from": {**stretch, "sequence_id": str(uuid.uuid4())}}).status_code == 404
    answer = paste(token, {"expected_revision_id": dst_rev, "at": 90, "ordinal": 0, "from": stretch})
    assert answer.status_code == 200, answer.get_json()
    revision = answer.get_json()["current_revision"]
    assert [(p["source_id"], p["source_start"], p["source_end"], p["cuts"]) for p in revision["placements"]] == [
        (host, 0, 90, []), (genome, 90, 150, []), (host, 90, 150, []),
    ]
    tags = sorted((t["at"], t["ordinal"], t["title"]) for t in revision["tags"])
    assert [(a, t) for a, _, t in tags if a >= 90] == [(90, "Ende"), (90, "zweites Gen"), (150, "Ende"), (150, "zweites Gen")]
    styles = {s["id"]: s["name"] for s in client.get(f"/api/sequences/{dst}/styles", headers=auth_headers(token)).get_json()}
    pasted = next(t for t in revision["tags"] if t["at"] == 90 and t["title"] == "Ende")
    assert styles.get(pasted["style_id"]) == "H1"  # the target's own H1
    formats = client.get(f"/api/sequences/{dst}/features", headers=auth_headers(token)).get_json()
    assert [(f["start"], f["end"], f["properties"]) for f in formats] == [(90, 150, {"clipSize": 80})]
    # the reader of the target project now sees the genome; a stranger cannot take from the origin
    assert client.get(f"/api/sources/{genome}", headers=auth_headers(reader)).status_code == 200
    with_stranger = client.post(f"/api/sequences/{src}/range/paste", headers=auth_headers(stranger),
                                json={"expected_revision_id": src_rev, "at": 0, "ordinal": 0, "from": stretch})
    assert with_stranger.status_code in (403, 404)


def test_a_cut_stretch_stays_pasteable(app, client, tmp_path, monkeypatch):
    token, _, _, (src, src_rev), _, genome, _ = _setup(app, client, tmp_path, monkeypatch)
    tags = _get(client, token, src)["current_revision"]["tags"]
    at_90 = [t["id"] for t in tags if t["at"] == 90]
    delete = lambda body: client.post(f"/api/sequences/{src}/range/delete", json=body, headers=auth_headers(token))  # noqa: E731
    assert delete({"expected_revision_id": src_rev, "start": 0, "end": 150, "tags": []}).status_code == 409  # nothing would be left
    assert delete({"expected_revision_id": src_rev, "start": 10, "end": 150, "tags": []}).status_code == 400
    answer = delete({"expected_revision_id": src_rev, "start": 90, "end": 150, "tags": at_90})
    assert answer.status_code == 200
    revision = answer.get_json()["current_revision"]
    assert [(p["source_start"], p["source_end"]) for p in revision["placements"]] == [(0, 90)]
    assert all(t["at"] < 90 for t in revision["tags"])
    # the clipboard points at the old revision: pasting puts it back
    after = len([t for t in revision["tags"] if t["at"] == 90])
    back = client.post(f"/api/sequences/{src}/range/paste", headers=auth_headers(token), json={
        "expected_revision_id": revision["id"], "at": 90, "ordinal": after,
        "from": {"sequence_id": src, "revision_id": src_rev, "start": 90, "end": 150, "tags": at_90},
    })
    assert back.status_code == 200
    restored = back.get_json()["current_revision"]
    assert [(p["source_start"], p["source_end"], p["cuts"]) for p in restored["placements"]] == [(0, 90, []), (90, 150, [])]
    assert sorted((t["at"], t["title"], t["style_id"]) for t in restored["tags"]) == sorted((t["at"], t["title"], t["style_id"]) for t in tags)


def test_texts_inside_a_stretch_that_were_not_named_stay(app, client, tmp_path, monkeypatch):
    token, _, _, (src, src_rev), _, _, _ = _setup(app, client, tmp_path, monkeypatch)
    split = client.post(f"/api/sequences/{src}/clips/split", json={"expected_revision_id": src_rev, "at": 120}, headers=auth_headers(token)).get_json()
    tags = split["current_revision"]["tags"]
    answer = client.post(f"/api/sequences/{src}/range/delete", headers=auth_headers(token), json={
        "expected_revision_id": split["current_revision_id"], "start": 90, "end": 120, "tags": [],
    })
    assert answer.status_code == 200
    revision = answer.get_json()["current_revision"]
    assert [(p["source_start"], p["source_end"]) for p in revision["placements"]] == [(0, 90), (120, 150)]
    assert sorted(t["title"] for t in revision["tags"]) == sorted(t["title"] for t in tags)


def _formats(client, token, doc):
    return sorted((f["start"], f["end"], f["properties"]) for f in client.get(f"/api/sequences/{doc}/features", headers=auth_headers(token)).get_json())


def test_pasting_within_a_document_takes_its_formats_as_they_were(app, client, tmp_path, monkeypatch):
    token, _, _, (src, src_rev), _, _, _ = _setup(app, client, tmp_path, monkeypatch)
    client.post(f"/api/sequences/{src}/features", json={"type": "clip_style", "start": 90, "end": 150, "properties": {"clipSize": 80}}, headers=auth_headers(token))
    at_0 = len([t for t in _get(client, token, src)["current_revision"]["tags"] if t["at"] == 0])
    answer = client.post(f"/api/sequences/{src}/range/paste", headers=auth_headers(token), json={
        "expected_revision_id": src_rev, "at": 0, "ordinal": at_0, "from": {"sequence_id": src, "revision_id": src_rev, "start": 90, "end": 150, "tags": []},
    })
    assert answer.status_code == 200, answer.get_json()
    assert _formats(client, token, src) == [(0, 60, {"clipSize": 80}), (150, 210, {"clipSize": 80})]


def test_formats_of_a_cut_stretch_come_back_with_it(app, client, tmp_path, monkeypatch):
    token, _, _, (src, src_rev), _, _, _ = _setup(app, client, tmp_path, monkeypatch)
    client.post(f"/api/sequences/{src}/features", json={"type": "clip_style", "start": 90, "end": 150, "properties": {"clipSize": 80}}, headers=auth_headers(token))
    cut = client.post(f"/api/sequences/{src}/range/delete", json={"expected_revision_id": src_rev, "start": 90, "end": 150, "tags": []}, headers=auth_headers(token))
    assert _formats(client, token, src) == []
    stretch = {"sequence_id": src, "revision_id": src_rev, "start": 90, "end": 150, "tags": [],
               "features": [{"type": "clip_style", "start": 90, "end": 150, "properties": {"clipSize": 80}, "style_id": None}]}
    paste = lambda body: client.post(f"/api/sequences/{src}/range/paste", json=body, headers=auth_headers(token))  # noqa: E731
    rev = cut.get_json()["current_revision_id"]
    assert paste({"expected_revision_id": rev, "at": 90, "from": {**stretch, "features": "x"}}).status_code == 400
    assert paste({"expected_revision_id": rev, "at": 90, "from": {**stretch, "features": [{"type": "", "start": 0}]}}).status_code == 400
    assert paste({"expected_revision_id": rev, "at": 90, "from": stretch}).status_code == 200
    assert _formats(client, token, src) == [(90, 150, {"clipSize": 80})]


def test_a_raw_sequence_goes_in_after_the_texts_before_the_caret(app, client, tmp_path, monkeypatch):
    token, _, _, (src, src_rev), _, genome, _ = _setup(app, client, tmp_path, monkeypatch)
    client.post(f"/api/sequences/{src}/features", json={"type": "clip_style", "start": 0, "end": 150, "properties": {"clipSize": 80}}, headers=auth_headers(token))
    put = lambda body: client.post(f"/api/sequences/{src}/placements", json=body, headers=auth_headers(token))  # noqa: E731
    assert put({"expected_revision_id": src_rev, "at": 45, "source_id": genome}).status_code == 400  # inside a clip
    answer = put({"expected_revision_id": src_rev, "at": 90, "ordinal": 1, "source_id": genome})
    assert answer.status_code == 200, answer.get_json()
    tags = answer.get_json()["current_revision"]["tags"]
    assert {t["title"]: t["at"] for t in tags if t["title"] in ("Ende", "zweites Gen")} == {"Ende": 90, "zweites Gen": 240}
    # the format over 90 is parted there: the raw sequence put in keeps its own look
    assert _formats(client, token, src) == [(0, 90, {"clipSize": 80}), (240, 300, {"clipSize": 80})]
