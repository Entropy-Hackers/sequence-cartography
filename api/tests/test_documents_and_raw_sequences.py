"""Documents refer to raw sequences; a raw sequence nothing refers to can
go, with its files -- and only then (docs/konzept-rohsequenzen.md)."""

import io

import pytest

from seqcarto_api.deletion import _folder_of, remove_unused_folders
from seqcarto_api.models import DerivativeKind, SourceAsset, SourceDerivative

from .conftest import add_derivative, auth_headers, mark_source_ready, register_and_login
from .test_roles import World, world  # noqa: F401  (the fixture)


class Api:
    def __init__(self, client, app):
        self.client, self.app = client, app
        self.token, _ = register_and_login(client)
        self.project = self.post("/api/projects", {"name": "Filme"})["id"]

    def call(self, method, url, body=None):
        return self.client.open(url, method=method, json=body, headers=auth_headers(self.token))

    def get(self, url):
        return self.call("GET", url).get_json()

    def post(self, url, body):
        response = self.call("POST", url, body)
        assert response.status_code in (200, 201), response.get_json()
        return response.get_json()

    def upload(self, name="film.mp4", project=None):
        source = self.client.post(
            f"/api/projects/{project or self.project}/sources", data={"file": (io.BytesIO(b"film"), name)},
            content_type="multipart/form-data", headers=auth_headers(self.token),
        ).get_json()["id"]
        mark_source_ready(self.app, source, length=10_000)
        return source

    def document(self, source, title="Dokument"):
        return self.post(f"/api/projects/{self.project}/sequences", {"title": title, "source_id": source})

    def add_tag(self, document, at, **tag):
        return self.post(f"/api/sequences/{document['id']}/tags", {"expected_revision_id": document["current_revision_id"], "at": at, **tag})

    def documents(self):
        return self.get(f"/api/projects/{self.project}/sequences")

    def sources(self):
        return {s["id"]: s for s in self.get(f"/api/projects/{self.project}/sources")}


@pytest.fixture
def api(client, app, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    api = Api(client, app)
    api.storage = tmp_path
    return api


def files(api):
    return sorted(str(p.relative_to(api.storage)) for p in api.storage.rglob("*") if p.is_file())


# ---- raw sequences ----


def test_a_raw_sequence_goes_once_no_document_refers_to_it(api):
    source = api.upload()
    first, second = api.document(source, "Beta"), api.document(source, "alpha")
    assert [d["title"] for d in api.sources()[source]["documents"]] == ["alpha", "Beta"]

    refused = api.call("DELETE", f"/api/sources/{source}")
    assert refused.status_code == 409
    assert [d["id"] for d in refused.get_json()["documents"]] == [second["id"], first["id"]]

    assert api.call("DELETE", f"/api/sequences/{first['id']}").status_code == 204
    assert api.call("DELETE", f"/api/sources/{source}").status_code == 409
    assert api.call("DELETE", f"/api/sequences/{second['id']}").status_code == 204
    assert api.sources()[source]["documents"] == []
    assert files(api) != []
    assert api.call("DELETE", f"/api/sources/{source}").status_code == 204
    assert api.sources() == {} and files(api) == []


def test_an_older_revision_still_counts(api, app):
    """Undo can bring it back, so a document that once showed it needs it."""
    import uuid

    from seqcarto_api.models import Placement, SequenceRevision

    old, new = api.upload("alt.mp4"), api.upload("neu.mp4")
    document = api.document(old)
    document = api.add_tag(document, 500, title="x")
    with app.app_context():
        session = app.extensions["db_sessionmaker"]()
        current = session.get(SequenceRevision, uuid.UUID(document["current_revision_id"]))
        session.query(Placement).filter_by(revision_id=current.id).update({"source_id": uuid.UUID(new)})
        session.commit()
        session.close()
    assert api.documents()[0]["source_ids"] == [new]
    assert api.call("DELETE", f"/api/sources/{old}").status_code == 409
    assert api.call("DELETE", f"/api/sequences/{document['id']}").status_code == 204
    assert api.call("DELETE", f"/api/sources/{old}").status_code == 204


def test_not_while_it_is_analysed(api, app):
    import uuid

    from seqcarto_api.models import AnalysisRun, AnalysisStatus

    source = api.upload()
    with app.app_context():
        session = app.extensions["db_sessionmaker"]()
        run = AnalysisRun(source_id=uuid.UUID(source), kind="video_analysis", status=AnalysisStatus.RUNNING)
        session.add(run)
        session.commit()
        assert api.call("DELETE", f"/api/sources/{source}").status_code == 409
        run.status = AnalysisStatus.READY
        session.commit()
        session.close()
    assert api.call("DELETE", f"/api/sources/{source}").status_code == 204


def test_files_another_raw_sequence_uses_stay(api, app):
    """Two rows with the same files (a copied row): the first one to go
    must not take them from the other, whichever it is."""
    import uuid

    source = api.upload()
    with app.app_context():
        session = app.extensions["db_sessionmaker"]()
        original = session.get(SourceAsset, uuid.UUID(source))
        folder = original.storage_key.rsplit("/", 1)[0]
        (api.storage / folder / "analysis").mkdir()
        (api.storage / folder / "analysis" / "om.jpg").write_bytes(b"x")
        twin = SourceAsset(project_id=original.project_id, profile=original.profile, original_filename="twin", storage_key=original.storage_key)
        session.add(twin)
        session.flush()
        session.add(SourceDerivative(source_id=twin.id, kind=DerivativeKind.OM_TILE, storage_key=f"{folder}/analysis/om.jpg", extra={}))
        session.commit()
        twin_id = str(twin.id)
        session.close()
    before = files(api)
    assert api.call("DELETE", f"/api/sources/{source}").status_code == 204
    assert files(api) == before
    assert api.call("DELETE", f"/api/sources/{twin_id}").status_code == 204
    assert files(api) == []


def test_only_folders_of_sources_are_ever_removed(api, app, tmp_path):
    other = api.upload("bleibt.mp4")
    (tmp_path / "sources" / "keep").mkdir()
    (tmp_path / "sources" / "keep" / "x").write_bytes(b"x")
    outside = tmp_path.parent / "outside"
    outside.mkdir()
    (outside / "x").write_bytes(b"x")
    (tmp_path / "sources" / "p").mkdir()
    (tmp_path / "sources" / "p" / "link").symlink_to(outside)
    before = files(api)
    with app.app_context():
        session = app.extensions["db_sessionmaker"]()
        bad = {"", ".", "..", "/", "sources", "sources/keep", "sources/../..", "sources/p/..", "sources/p/link", "../outside/x", "elsewhere/a/b"}
        assert remove_unused_folders(session, bad) == []
        session.close()
    assert files(api) == before and (outside / "x").exists()
    assert other in api.sources()


@pytest.mark.parametrize(
    ("key", "folder"),
    [("sources/p/u/original", "sources/p/u"), ("sources/p/s/analysis/r/om/x.jpg", "sources/p/s"), ("sources/p/original", None),
     ("icon.png", None), ("sources/p/../x/y", None), ("other/p/u/x", None), ("", None), ("/sources/p/u/x", None)],
)
def test_folder_of(key, folder):
    assert _folder_of(key) == folder


def test_names_with_wildcards_are_no_patterns(api, app):
    """LIKE's % and _ in a folder name must not match other folders."""
    import uuid

    a = api.upload("a.mp4")
    with app.app_context():
        session = app.extensions["db_sessionmaker"]()
        row = session.get(SourceAsset, uuid.UUID(a))
        (api.storage / "sources" / "p" / "xxx").mkdir(parents=True)
        (api.storage / "sources" / "p" / "xxx" / "original").write_bytes(b"x")
        (api.storage / "sources" / "p" / "x_x").mkdir()
        row.storage_key = "sources/p/xxx/original"
        session.commit()
        assert remove_unused_folders(session, {"sources/p/x_x"}) == ["sources/p/x_x"]
        assert remove_unused_folders(session, {"sources/p/xxx"}) == []
        session.close()


# ---- documents ----


def _content(document):
    """Everything a reader sees, without ids: styles by name."""
    styles = {s["id"]: s for s in document["styles"]}
    name = lambda i: styles[i]["name"] + "/" + styles[i]["target"] if i else None  # noqa: E731
    revision = document["current_revision"]
    return {
        "page": document["page"], "levels": document["hierarchy_profile"],
        "styles": sorted(
            (s["target"], s["name"], sorted((k, name(v) if k == "charStyleId" else v) for k, v in s["attributes"].items())) for s in styles.values()
        ),
        "features": sorted((f["type"], f["start"], f["end"], str(f["properties"]), name(f["style_id"])) for f in document["features"]),
        "placements": [(p["source_id"], p["source_start"], p["source_end"]) for p in revision["placements"]],
        "tags": sorted(
            (t["at"], t["ordinal"], t["level"], t["title"], str(t["style"]), str(t["runs"]), name(t["style_id"]), name(t["char_style_id"]))
            for t in revision["tags"]
        ),
        "outline": [(s["address"], s["title"], s["level_name"]) for s in revision["hierarchy"]],
    }


def _rich_document(api):
    document = api.document(api.upload(), "Original")
    h1 = next(s for s in document["styles"] if s["name"] == "H1" and s["target"] == "paragraph")
    clip = next(s for s in document["styles"] if s["name"] == "Clip klein")
    document = api.add_tag(document, 2000, title="Akt I", style_id=h1["id"], runs=[{"start": 0, "end": 3, "style": {"bold": True}}])
    document = api.add_tag(document, 2000, title="zwischen", level=2, style={"italic": True})
    api.post(f"/api/sequences/{document['id']}/features", {"type": "clip_style", "start": 0, "end": 5000, "properties": {"clipSize": 24}, "style_id": clip["id"]})
    assert api.call("PATCH", f"/api/sequences/{document['id']}", {"page": {"format": "A5"}, "hierarchy_profile": {"1": "Akt"}}).status_code == 200
    return api.get(f"/api/sequences/{document['id']}")


def test_a_copy_has_the_same_content(api):
    original = _rich_document(api)
    copy = api.post(f"/api/sequences/{original['id']}/copy", {})
    assert copy["title"] == "Original (Kopie)"
    assert _content(copy) == _content(original)
    assert copy["current_revision"]["hierarchy"][0]["level_name"] == "Akt"
    assert copy["current_revision"]["parent_revision_id"] is None  # a history of its own
    assert _content(api.get(f"/api/sequences/{copy['id']}")) == _content(original)


def test_nothing_of_a_copy_is_shared(api):
    original = _rich_document(api)
    copy = api.post(f"/api/sequences/{original['id']}/copy", {"title": "  Zweite  "})
    assert copy["title"] == "Zweite"
    for part in ("styles", "features"):
        assert not {x["id"] for x in original[part]} & {x["id"] for x in copy[part]}
    before = _content(original)
    for style in copy["styles"]:
        assert api.call("PATCH", f"/api/sequences/{copy['id']}/styles/{style['id']}", {"name": "anders"}).status_code == 200
    copy = api.add_tag(copy, 7000, title="nur hier")
    assert api.call("PATCH", f"/api/sequences/{copy['id']}", {"page": {"format": "A3"}}).status_code == 200
    assert _content(api.get(f"/api/sequences/{original['id']}")) == before
    # and the original can go without it
    assert api.call("DELETE", f"/api/sequences/{original['id']}").status_code == 204
    assert api.get(f"/api/sequences/{copy['id']}")["current_revision"]["tags"] != []


@pytest.mark.parametrize("title", ["", "   ", 5, None, []])
def test_a_copy_needs_a_title(api, title):
    document = api.document(api.upload())
    assert api.call("POST", f"/api/sequences/{document['id']}/copy", {"title": title}).status_code == 400
    assert len(api.documents()) == 1


def test_deleting_a_document_takes_its_history_and_nothing_else(world):  # noqa: F811
    sequence = f"/api/sequences/{world.mine['sequence_id']}"
    revision = world.mine["revision_id"]
    for at in (3000, 4000):
        body = {"expected_revision_id": revision, "at": at, "level": 1, "title": "x"}
        revision = world.call("owner", "POST", f"{sequence}/tags", body).get_json()["current_revision_id"]
    world.call("owner", "POST", f"{sequence}/revert", {"expected_revision_id": revision, "revision_id": world.mine["revision_id"]})
    before = world.snapshot()
    assert world.call("owner", "DELETE", sequence).status_code == 204
    after = world.snapshot()
    gone = {name: len(before[name]) - len(after[name]) for name in before if before[name] != after[name]}
    assert gone == {"sequences": 1, "sequence_revisions": 4, "structure_tags": 7, "placements": 4, "paragraph_styles": 1, "features": 1}
    assert all(set(after[name]) <= set(before[name]) for name in after)
    assert world.call("owner", "GET", sequence).status_code == 404


def test_the_overview(api):
    first = api.document(api.upload("a.mp4"), "Erstes")
    second = api.document(api.upload("b.mp4"), "Zweites")
    h1 = next(s for s in first["styles"] if s["name"] == "H1" and s["target"] == "paragraph")
    api.add_tag(first, 4000, title="Akt", style_id=h1["id"])
    overview = {d["title"]: d for d in api.documents()}
    assert set(overview["Erstes"]) == {"id", "project_id", "title", "profile", "length", "changed_at", "source_ids", "paragraphs", "hierarchy"}
    full = api.get(f"/api/sequences/{first['id']}")
    assert overview["Erstes"]["hierarchy"] == full["current_revision"]["hierarchy"] != []
    assert overview["Erstes"]["paragraphs"] == [0, 4000]
    assert (overview["Zweites"]["length"], overview["Zweites"]["id"]) == (10_000, second["id"])
    assert overview["Zweites"]["changed_at"].endswith("+00:00")


def test_the_overview_asks_the_database_a_fixed_number_of_times(api, app):
    from sqlalchemy import event

    source = api.upload()
    counts = []
    for _ in range(2):
        for _ in range(4):
            api.document(source)
        asked = []
        listener = lambda *a: asked.append(a[2])  # noqa: E731
        event.listen(app.extensions["db_engine"], "before_cursor_execute", listener)
        api.documents()
        api.sources()
        event.remove(app.extensions["db_engine"], "before_cursor_execute", listener)
        counts.append(len(asked))
    assert counts[0] == counts[1]


def test_the_list_of_raw_sequences_carries_only_the_preview(api, app):
    source = api.upload()
    for kind in (DerivativeKind.OM_TILE, DerivativeKind.STRIPE_TILE, DerivativeKind.ICON):
        add_derivative(app, source, kind)
    assert [d["kind"] for d in api.sources()[source]["derivatives"]] == ["icon"]
    assert len(api.get(f"/api/sources/{source}")["derivatives"]) == 3


# ---- projects ----


def test_only_an_empty_project_can_be_deleted(api):
    source = api.upload()
    document = api.document(source)
    (project,) = api.get("/api/projects")
    assert (project["role"], project["documents"], project["raw_sequences"]) == ("owner", 1, 1)
    url = f"/api/projects/{api.project}"
    for documents, raw, step in ((1, 1, f"/api/sequences/{document['id']}"), (0, 1, f"/api/sources/{source}")):
        refused = api.call("DELETE", url)
        assert refused.status_code == 409
        assert (refused.get_json()["documents"], refused.get_json()["raw_sequences"]) == (documents, raw)
        assert api.call("DELETE", step).status_code == 204
    assert api.call("DELETE", url).status_code == 204
    assert api.get("/api/projects") == []


def test_projects_are_listed_by_name_with_ones_role(world):  # noqa: F811
    for actor in ("owner", "editor", "reader"):
        listed = world.call(actor, "GET", "/api/projects").get_json()
        assert [(p["name"], p["role"], p["documents"], p["raw_sequences"]) for p in listed] == [("mine", actor, 1, 2), ("mine, empty", actor, 0, 0)]
        one = world.call(actor, "GET", f"/api/projects/{world.mine['project_id']}").get_json()
        assert (one["role"], one["documents"]) == (actor, 1)
