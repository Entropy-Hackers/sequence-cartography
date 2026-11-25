"""Clips belong to the document (docs/konzept-rohsequenzen.md, stage 1):
cutting and joining is a revision of this one, nothing of it is shared,
and their pictures are drawn when they are missing."""

import uuid
from datetime import datetime, timedelta, timezone

import pytest

from seqcarto_api.models import AnalysisRun, AnalysisStatus, DerivativeKind, SourceAsset, SourceDerivative, SourceStatus, Suggestion

from .conftest import add_derivative, create_analysis_run_with_suggestions
from .test_documents_and_raw_sequences import api, files  # noqa: F401  (fixtures)
from .test_usage import put

CUTS = [3000, 7000]
RANGES = [(0, 3000), (3000, 7000), (7000, 10_000)]


def tile(api, app, source, start, end, **extra):  # noqa: F811
    return add_derivative(app, source, DerivativeKind.OM_TILE, storage_key=f"t{start}-{end}.jpg", extra={"start_ms": start, "end_ms": end, **extra})


@pytest.fixture
def film(api, app):  # noqa: F811
    """A raw sequence of 10 s, analysed: cuts at 3 and 7 s, with pictures."""
    source = api.upload()
    create_analysis_run_with_suggestions(app, source, CUTS)
    for a, b in RANGES:
        tile(api, app, source, a, b)
    api.source = source
    return api


def in_db(app, action):
    with app.app_context():
        session = app.extensions["db_sessionmaker"]()
        result = action(session)
        session.commit()
        session.close()
        return result


def cuts(document):
    return [p["cuts"] for p in document["current_revision"]["placements"]]


def edit(api, document, what, at):  # noqa: F811
    return api.call("POST", f"/api/sequences/{document['id']}/clips/{what}", {"expected_revision_id": document["current_revision_id"], "at": at})


def test_a_new_document_is_cut_as_the_analysis_cuts_the_film(film, queue):
    document = film.document(film.source)
    assert cuts(document) == [CUTS]
    assert document["picture_runs"] == [] and queue == []
    assert cuts(film.get(f"/api/sequences/{document['id']}")) == [CUTS]


def test_cutting_and_joining_is_a_revision(film):
    document = film.document(film.source)
    cut = edit(film, document, "split", 5000).get_json()
    assert cuts(cut) == [[3000, 5000, 7000]]
    assert cut["current_revision"]["parent_revision_id"] == document["current_revision_id"]
    joined = edit(film, cut, "join", 3000).get_json()
    assert cuts(joined) == [[5000, 7000]]
    # and undone like any other change
    back = film.post(f"/api/sequences/{document['id']}/revert", {"expected_revision_id": joined["current_revision_id"], "revision_id": document["current_revision_id"]})
    assert cuts(back) == [CUTS]


def test_another_document_of_the_same_film_is_not_touched(film):
    one, other = film.document(film.source, "Eins"), film.document(film.source, "Zwei")
    edit(film, one, "split", 5000)
    assert cuts(film.get(f"/api/sequences/{other['id']}")) == [CUTS]
    assert film.get(f"/api/sequences/{other['id']}")["current_revision_id"] == other["current_revision_id"]


def test_other_changes_and_copies_keep_the_cuts(film):
    document = edit(film, film.document(film.source), "split", 5000).get_json()
    document = film.add_tag(document, 4000, title="x")
    assert cuts(document) == [[3000, 5000, 7000]]
    assert cuts(film.post(f"/api/sequences/{document['id']}/copy", {})) == [[3000, 5000, 7000]]


@pytest.mark.parametrize("at", [0, 3000, 10_000, -5, 99_999, 3100, 2900, 9900, "5000", 5000.5, None, True])
def test_no_cut_there(film, at):
    document = film.document(film.source)
    assert edit(film, document, "split", at).status_code == 400
    assert film.get(f"/api/sequences/{document['id']}")["current_revision_id"] == document["current_revision_id"]


@pytest.mark.parametrize(("at", "status"), [(0, 409), (5000, 400), (10_000, 400), ("3000", 400), (None, 400)])
def test_no_join_there(film, at, status):
    """(at 0 there is always the first paragraph)"""
    assert edit(film, film.document(film.source), "join", at).status_code == status


@pytest.mark.parametrize("level", [1, 2])
def test_no_join_where_a_text_sits(film, level):
    document = film.add_tag(film.document(film.source), 3000, level=level)
    assert edit(film, document, "join", 3000).status_code == 409


def test_an_outdated_revision_is_refused(film):
    document = film.document(film.source)
    film.add_tag(document, 1000)
    assert edit(film, document, "split", 5000).status_code == 409


# ---- pictures ----


def test_missing_pictures_are_ordered_once(film, app, queue):
    document = film.document(film.source)
    cut = edit(film, document, "split", 5000).get_json()
    (kind, run), = queue
    assert kind == "clip_render" and cut["picture_runs"] == [run]
    assert in_db(app, lambda s: s.get(AnalysisRun, uuid.UUID(run)).params) == {"ranges": [[3000, 5000], [5000, 7000]]}
    # asked again, or by another document: the same run
    assert film.post(f"/api/sequences/{document['id']}/clips/pictures", {})["picture_runs"] == [run]
    other = edit(film, film.document(film.source, "Zwei"), "split", 5000).get_json()
    assert other["picture_runs"] == [run] and len(queue) == 1
    # something else as well: only what is new
    edit(film, other, "split", 1500)
    assert in_db(app, lambda s: s.get(AnalysisRun, uuid.UUID(queue[1][1])).params) == {"ranges": [[0, 1500], [1500, 3000]]}


def test_a_run_that_never_ended_does_not_block(film, app, queue):
    document = edit(film, film.document(film.source), "split", 5000).get_json()

    def age(session):
        session.get(AnalysisRun, uuid.UUID(queue[0][1])).created_at = datetime.now(timezone.utc) - timedelta(hours=1)

    in_db(app, age)
    again = film.post(f"/api/sequences/{document['id']}/clips/pictures", {})["picture_runs"]
    assert len(queue) == 2 and again == [queue[1][1]]


def test_no_order_once_they_are_there(film, app, queue):
    document = edit(film, film.document(film.source), "split", 5000).get_json()
    for a, b in ((3000, 5000), (5000, 7000)):
        tile(film, app, film.source, a, b, on_demand=True)
    assert film.post(f"/api/sequences/{document['id']}/clips/pictures", {}) == {"picture_runs": []}
    assert len(queue) == 1


def test_tidying_takes_pictures_of_clips_no_revision_shows(film, app, queue):
    document = film.document(film.source)
    cut = edit(film, document, "split", 5000).get_json()
    for a, b in ((3000, 5000), (5000, 7000), (1000, 2000)):
        put(film, f"sources/p/u/clips/{a}.jpg", 100)
        add_derivative(app, film.source, DerivativeKind.OM_TILE, storage_key=f"sources/p/u/clips/{a}.jpg", extra={"start_ms": a, "end_ms": b, "on_demand": True})
    joined = edit(film, cut, "join", 5000).get_json()
    assert cuts(joined) == [CUTS]
    # the cut is undone, but an older revision shows its clips
    assert film.post(f"/api/sources/{film.source}/tidy", {}) == {"freed": 100}
    assert [f for f in files(film) if "clips" in f] == ["sources/p/u/clips/3000.jpg", "sources/p/u/clips/5000.jpg"]
    assert len([d for d in film.get(f"/api/sources/{film.source}")["derivatives"] if d["extra"].get("on_demand")]) == 2
    # the analysis' own pictures always stay
    assert len(film.get(f"/api/sources/{film.source}")["derivatives"]) == 5
    assert film.call("DELETE", f"/api/sequences/{document['id']}").status_code == 204
    assert film.post(f"/api/sources/{film.source}/tidy", {}) == {"freed": 200}


# ---- the default document ----


def default(api):  # noqa: F811
    return api.call("POST", f"/api/sources/{api.source}/default-document", {})


def test_the_default_document(film, queue):
    response = default(film)
    assert response.status_code == 201
    document = response.get_json()
    assert document["title"] == "film" and cuts(document) == [CUTS]
    styles = {s["id"]: s["name"] for s in document["styles"]}
    tags = sorted(document["current_revision"]["tags"], key=lambda t: t["ordinal"])
    assert [(t["at"], t["title"], styles.get(t["style_id"])) for t in tags] == [(0, "film", "Title"), (0, "", None)]
    assert document["current_revision"]["hierarchy"] == [] and queue == []
    assert [default(film).get_json()["title"] for _ in range(2)] == ["film 2", "film 3"]


def test_it_follows_the_analysis_not_what_documents_made_of_it(film, app, queue):
    document = film.document(film.source)
    edit(film, edit(film, document, "split", 5000).get_json(), "join", 3000)
    tile(film, app, film.source, 5000, 7000, on_demand=True)
    assert cuts(default(film).get_json()) == [CUTS]
    # the latest finished analysis
    create_analysis_run_with_suggestions(app, film.source, [1000, 9000, 0, 10_000])

    def later(session):
        runs = session.query(AnalysisRun).filter_by(kind="video_analysis").all()
        newest = next(r for r in runs if {s.position for s in r.suggestions} != set(CUTS))
        newest.created_at = datetime.now(timezone.utc) + timedelta(minutes=1)

    in_db(app, later)
    queue.clear()
    fresh = default(film).get_json()
    assert cuts(fresh) == [[1000, 9000]]
    assert fresh["picture_runs"] == [queue[0][1]]  # none of its clips had a picture


def test_without_a_stored_analysis_its_pictures_say_where(api, app):  # noqa: F811
    api.source = api.upload()
    for a, b in RANGES:
        tile(api, app, api.source, a, b)
    tile(api, app, api.source, 5000, 7000, on_demand=True)
    assert cuts(default(api).get_json()) == [CUTS]


def test_not_analysed_yet_it_is_analysed_first(film, app, queue):
    def fresh(session):
        source = session.get(SourceAsset, uuid.UUID(film.source))
        source.status, source.length = SourceStatus.UPLOADED, None

    in_db(app, fresh)
    response = default(film)
    assert response.status_code == 202
    ((kind, run),) = queue
    assert (kind, run) == ("video_analysis", response.get_json()["analysis_run_id"])
    assert in_db(app, lambda s: s.get(AnalysisRun, uuid.UUID(run)).params) == {"create_document": True}
    assert film.documents() == []


# ---- how much is used ----


def test_how_much_of_a_raw_sequence_is_used(film, app):
    assert film.sources()[film.source]["used_ranges"] == []
    document = film.document(film.source)
    assert film.sources()[film.source]["used_ranges"] == [[0, 10_000]]
    from seqcarto_api.models import Placement

    def parts(session):
        row = session.query(Placement).one()
        row.source_start, row.source_end, row.cuts = 1000, 2000, []
        for i, (a, b) in enumerate([(1500, 3000), (3000, 4000), (8000, 9000)], start=1):
            session.add(Placement(revision_id=row.revision_id, order_index=i, source_id=row.source_id, source_start=a, source_end=b))

    in_db(app, parts)
    assert film.sources()[film.source]["used_ranges"] == [[1000, 4000], [8000, 9000]]
    usage = next(r for r in film.get("/api/storage")["raw_sequences"] if r["id"] == film.source)
    assert usage["used_ranges"] == [[1000, 4000], [8000, 9000]]
    # what documents show today, not what they once did
    film.call("DELETE", f"/api/sequences/{document['id']}")
    assert film.sources()[film.source]["used_ranges"] == []


def test_only_the_current_version_counts_as_used(film, app):
    from seqcarto_api.models import Placement

    document = film.add_tag(film.document(film.source), 500, title="x")

    def shorter(session):
        row = session.query(Placement).filter_by(revision_id=uuid.UUID(document["current_revision_id"])).one()
        row.source_end, row.cuts = 4000, [3000]

    in_db(app, shorter)
    assert film.sources()[film.source]["used_ranges"] == [[0, 4000]]
    # but the older one still needs it
    assert film.call("DELETE", f"/api/sources/{film.source}").status_code == 409
