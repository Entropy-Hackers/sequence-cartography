"""What raw sequences take up, and that tidying up only takes what nothing
refers to."""

import os
import time
import uuid

import pytest

from seqcarto_api.models import AnalysisRun, AnalysisStatus, DerivativeKind, SourceAsset, SourceDerivative

from .test_documents_and_raw_sequences import api, files  # noqa: F401  (the fixture)
from .test_roles import world  # noqa: F401

OLD = time.time() - 7200


def put(api, key, size, age=OLD):  # noqa: F811
    path = api.storage / key
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)
    os.utime(path, (age, age))
    return key


@pytest.fixture
def filled(api, app):  # noqa: F811
    """A raw sequence with an original (4 bytes), pictures and leftovers."""
    source = api.upload()
    with app.app_context():
        session = app.extensions["db_sessionmaker"]()
        row = session.get(SourceAsset, uuid.UUID(source))
        own = f"sources/{row.project_id}/{row.id}"
        put(api, f"{own}/analysis/new/om/scene_0.jpg", 100)
        put(api, f"{own}/analysis/new/om/scene_0.h96.jpg", 10)
        put(api, f"{own}/analysis/new/spiral.webp", 20)
        session.add_all([
            SourceDerivative(source_id=row.id, kind=DerivativeKind.OM_TILE, storage_key=f"{own}/analysis/new/om/scene_0.jpg", extra={}),
            SourceDerivative(source_id=row.id, kind=DerivativeKind.ICON, storage_key=f"{own}/analysis/new/spiral.webp", extra={}),
        ])
        session.commit()
        session.close()
    put(api, f"{own}/analysis/old/om/scene_0.jpg", 1000)
    put(api, f"{own}/analysis/old/om/scene_0.h96.jpg", 500)
    put(api, f"{own}/analysis/old/stripe.tmp", 7)
    api.source, api.own = source, own
    return api


def entry(api, source=None):  # noqa: F811
    return next(r for r in api.get("/api/storage")["raw_sequences"] if r["id"] == (source or api.source))


def sizes(api):  # noqa: F811
    e = entry(api)
    return e["original"], e["pictures"], e["leftovers"]


def test_what_takes_up_how_much(filled):
    assert sizes(filled) == (4, 130, 1507)
    e = entry(filled)
    assert (e["filename"], e["shared"], e["documents"]) == ("film.mp4", False, [])
    disk = filled.get("/api/storage")["disk"]
    assert 0 < disk["free"] <= disk["total"]


def test_tidying_takes_the_leftovers_and_nothing_else(filled):
    kept = [f for f in files(filled) if "/old/" not in f]
    assert filled.post(f"/api/sources/{filled.source}/tidy", {}) == {"freed": 1507}
    assert files(filled) == kept
    assert not (filled.storage / filled.own / "analysis" / "old").exists()
    assert sizes(filled) == (4, 130, 0)
    assert filled.post(f"/api/sources/{filled.source}/tidy", {}) == {"freed": 0}


def test_what_is_just_being_written_stays(filled):
    """An analysis under way writes its files before the database knows them."""
    key = put(filled, f"{filled.own}/analysis/running/om/scene_0.jpg", 50, age=time.time())
    filled.post(f"/api/sources/{filled.source}/tidy", {})
    assert (filled.storage / key).exists()


def test_not_during_an_analysis(filled, app):
    with app.app_context():
        session = app.extensions["db_sessionmaker"]()
        session.add(AnalysisRun(source_id=uuid.UUID(filled.source), kind="video_analysis", status=AnalysisStatus.RUNNING))
        session.commit()
        session.close()
    before = files(filled)
    assert filled.call("POST", f"/api/sources/{filled.source}/tidy", {}).status_code == 409
    assert files(filled) == before


def test_what_another_raw_sequence_refers_to_is_no_leftover(filled, app):
    with app.app_context():
        session = app.extensions["db_sessionmaker"]()
        row = session.get(SourceAsset, uuid.UUID(filled.source))
        twin = SourceAsset(project_id=row.project_id, profile=row.profile, original_filename="twin", storage_key=row.storage_key)
        session.add(twin)
        session.flush()
        session.add(SourceDerivative(source_id=twin.id, kind=DerivativeKind.OM_TILE, storage_key=f"{filled.own}/analysis/old/om/scene_0.jpg", extra={}))
        session.commit()
        twin_id = str(twin.id)
        session.close()
    assert entry(filled)["shared"] and entry(filled, twin_id)["shared"]
    assert filled.get("/api/storage")["total"] == 4 + 130 + 1507  # counted once
    assert filled.post(f"/api/sources/{filled.source}/tidy", {}) == {"freed": 7}
    assert (filled.storage / filled.own / "analysis/old/om/scene_0.h96.jpg").exists()


def test_links_are_not_followed(filled):
    outside = filled.storage.parent / "outside2"
    outside.mkdir()
    (outside / "x").write_bytes(b"x" * 9999)
    (filled.storage / filled.own / "link").symlink_to(outside)
    (filled.storage / filled.own / "linked-file").symlink_to(outside / "x")
    assert sizes(filled) == (4, 130, 1507)
    filled.post(f"/api/sources/{filled.source}/tidy", {})
    assert (outside / "x").exists()


def test_a_film_whose_files_are_gone(filled):
    import shutil

    shutil.rmtree(filled.storage / "sources")
    assert sizes(filled) == (0, 0, 0)
    assert filled.post(f"/api/sources/{filled.source}/tidy", {}) == {"freed": 0}


def test_documents_with_their_versions(api):  # noqa: F811
    source = api.upload()
    one, many = api.document(source, "Eins"), api.document(source, "Viele")
    for at in (100, 200):
        many = api.add_tag(many, at)
    assert [(d["title"], d["versions"]) for d in api.get("/api/storage")["documents"]] == [("Viele", 3), ("Eins", 1)]
    assert [d["title"] for d in entry(api, source)["documents"]] == ["Eins", "Viele"]


def test_only_ones_own_projects(world):  # noqa: F811
    seen = world.call("outsider", "GET", "/api/storage").get_json()
    assert [p["name"] for p in seen["projects"]] == ["theirs", "theirs, empty"]
    assert {r["project_id"] for r in seen["raw_sequences"]} == {world.theirs["project_id"]}
    assert [d["title"] for d in seen["documents"]] == ["theirs"]
    nobody = world.call("guest", "GET", "/api/storage").get_json()
    assert (nobody["projects"], nobody["raw_sequences"], nobody["documents"]) == ([], [], [])
