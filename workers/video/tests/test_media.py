"""The whole way from a film to what is stored, with a real one."""

import uuid
from datetime import timedelta

import cv2
import numpy as np
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from seqcarto_api.models import (
    AnalysisRun,
    AnalysisStatus,
    Base,
    DerivativeKind,
    Project,
    SourceAsset,
    SourceProfile,
    SourceStatus,
    Suggestion,
)
from seqcarto_video import tasks
from seqcarto_video.detect import detect_scenes
from seqcarto_video.icon import GEOMETRY
from seqcarto_video.omimage import BIG_WIDTH, Geometry, render, video_fps

from .conftest import CUTS, FPS, FRAMES

pytestmark = pytest.mark.media
SCENES = list(zip([0, *CUTS], [*CUTS, FRAMES]))


def test_exactly_the_cuts_are_found(testclip):
    scenes, info = detect_scenes(testclip)
    assert scenes == SCENES
    assert (info.fps, info.width, info.height, info.frames) == (FPS, 320, 180, FRAMES)
    assert video_fps(testclip) == FPS


def test_rendered_images(testclip, tmp_path):
    result = render(testclip, SCENES, FPS, tmp_path)
    geo = Geometry.for_video(320, 180)
    assert result.frames_read == FRAMES
    assert [cv2.imread(str(p)).shape for p in result.omimages] == [(geo.total_h, BIG_WIDTH, 3)] * 4  # 6 s: one keyframe
    (stripe,) = [cv2.imread(str(p)) for p in result.stripe_tiles]
    assert stripe.shape == (geo.stripe_h, FRAMES, 3)  # one column per frame
    # the picture changes at the cuts and (bars, colour bars) stands still in between
    change = np.abs(np.diff(stripe.astype(int), axis=1)).mean(axis=(0, 2))
    assert all(change[cut - 1] > 20 for cut in CUTS)
    assert change[160:290].max() < 3 and change[460:590].max() < 3


def test_a_film_shorter_than_planned(testclip, tmp_path):
    result = render(testclip, [(0, 300), (300, 900)], FPS, tmp_path)
    assert result.frames_read == FRAMES
    assert [(p.start, p.end) for p in result.scenes] == [(0, 300), (300, FRAMES)]


def test_not_a_film(tmp_path):
    (tmp_path / "x.mp4").write_bytes(b"not a film")
    with pytest.raises(OSError):
        render(tmp_path / "x.mp4", [(0, 10)], 25.0, tmp_path / "out")


@pytest.fixture
def stored(testclip, tmp_path, monkeypatch):
    """The uploaded clip in a database; returns (session factory, source id, published)."""
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(tasks, "_session_factory", factory)
    published = []
    monkeypatch.setattr(tasks, "publish", lambda *a, project_id: published.append((a[2]["status"], project_id)))
    (tmp_path / "sources").mkdir()
    (tmp_path / "sources" / "film").symlink_to(testclip)
    with factory() as session:
        project = Project(name="p")
        session.add(project)
        session.flush()
        source = SourceAsset(project_id=project.id, profile=SourceProfile.VIDEO, original_filename="f.mp4", storage_key="sources/film")
        session.add(source)
        session.commit()
        yield factory, source.id, published
    engine.dispose()


def _run(factory, source_id, kind="video_analysis", **params) -> uuid.UUID:
    with factory() as session:
        run = AnalysisRun(source_id=source_id, kind=kind, params=params, status=AnalysisStatus.WAITING)
        session.add(run)
        session.commit()
        return run.id


def _derivatives(factory, source_id, kind):
    with factory() as session:
        found = [d for d in session.get(SourceAsset, source_id).derivatives if d.kind == kind]
        return sorted(((d.extra, d.storage_key) for d in found), key=lambda x: x[0].get("start_ms", 0))


def _spans(factory, source_id):
    return [(e["start_ms"], e["end_ms"]) for e, _ in _derivatives(factory, source_id, DerivativeKind.OM_TILE)]


SPANS = [(s * 40, e * 40) for s, e in SCENES]


def test_analysis_stores_everything_and_can_be_repeated(stored, tmp_path):
    factory, source_id, published = stored
    for _ in range(2):  # a second analysis replaces, never doubles
        run_id = _run(factory, source_id)
        tasks.analyze_source.apply(args=(str(source_id), str(run_id)), throw=True)
        with factory() as session:
            source, run = session.get(SourceAsset, source_id), session.get(AnalysisRun, run_id)
            assert (source.status, source.length, source.frame_rate, run.status, run.progress) == (SourceStatus.READY, FRAMES * 40, 25.0, AnalysisStatus.READY, 1.0)
            cuts = session.scalars(select(Suggestion.position).where(Suggestion.analysis_run_id == run_id)).all()
            assert sorted(cuts) == [c * 40 for c in CUTS]
            assert {p for _, p in published} == {source.project_id}
        assert _spans(factory, source_id) == SPANS
        # two spirals: six windings as before, and one by the length (respiral.py)
        icons = sorted((extra for extra, _ in _derivatives(factory, source_id, DerivativeKind.ICON)), key=lambda e: "by_length" in e["geometry"])
        assert icons[0] == {"geometry": GEOMETRY}
        assert icons[1]["geometry"]["by_length"] and icons[1]["geometry"]["outerRadius"] == GEOMETRY["outerRadius"]
        for kind in (DerivativeKind.OM_TILE, DerivativeKind.STRIPE_TILE, DerivativeKind.ICON):
            assert all((tmp_path / key).stat().st_size > 0 for _, key in _derivatives(factory, source_id, kind))
    assert published[0][0] == "running" and published[-1][0] == "ready"


def _render(factory, source_id, *ranges):
    run_id = _run(factory, source_id, "clip_render", ranges=[list(r) for r in ranges])
    tasks.render_clips.apply(args=(str(run_id),), throw=True)
    return run_id


def _document(factory, source_id):
    from seqcarto_api.documents import create_document

    with factory() as session:
        sequence = create_document(session, session.get(SourceAsset, source_id), "d")
        session.commit()
        return sequence.id


def _cuts(factory):
    from seqcarto_api.models import Placement

    with factory() as session:
        return [p.cuts for p in session.scalars(select(Placement))]


def test_clips_are_drawn_where_they_are_missing_and_only_there(stored, tmp_path):
    factory, source_id, _ = stored
    tasks.analyze_source.apply(args=(str(source_id), str(_run(factory, source_id))), throw=True)
    _render(factory, source_id, (6000, 8000), (8000, 12_000), SPANS[0], (13_000, 13_040))
    assert sorted(_spans(factory, source_id)) == sorted([*SPANS, (6000, 8000), (8000, 12_000), (13_000, 13_040)])
    drawn = {(e["start_ms"], e["end_ms"]) for e, _ in _derivatives(factory, source_id, DerivativeKind.OM_TILE) if e.get("on_demand")}
    assert drawn == {(6000, 8000), (8000, 12_000), (13_000, 13_040)}
    assert all(cv2.imread(str(tmp_path / key)) is not None for _, key in _derivatives(factory, source_id, DerivativeKind.OM_TILE))
    _render(factory, source_id, (6000, 8000))  # already there
    assert len(_spans(factory, source_id)) == 7


def test_a_drawn_clip_shows_its_own_frames(stored, tmp_path):
    """render_ranges seeks: what it shows must be the frames asked for."""
    factory, source_id, _ = stored
    tasks.analyze_source.apply(args=(str(source_id), str(_run(factory, source_id))), throw=True)
    ranges = [(1000, 3000), (3000, 5000), (14_000, 16_000)]
    _render(factory, source_id, *ranges)
    ((_, stripe_key),) = _derivatives(factory, source_id, DerivativeKind.STRIPE_TILE)
    stripe = cv2.imread(str(tmp_path / stripe_key))
    geo = Geometry.for_video(320, 180)
    keys = {(e["start_ms"], e["end_ms"]): key for e, key in _derivatives(factory, source_id, DerivativeKind.OM_TILE)}
    for start, end in ranges:
        lower = cv2.imread(str(tmp_path / keys[start, end]))[-geo.stripe_h:]
        expected = cv2.resize(stripe[:, start // 40 : end // 40], (lower.shape[1], geo.stripe_h), interpolation=cv2.INTER_AREA)
        assert np.abs(lower.astype(int) - expected.astype(int)).mean() < 6


def test_analysing_again_keeps_the_pictures_documents_show(stored, monkeypatch):
    factory, source_id, _ = stored
    tasks.analyze_source.apply(args=(str(source_id), str(_run(factory, source_id))), throw=True)
    _document(factory, source_id)
    _render(factory, source_id, (6000, 8000))  # drawn, but no document shows it any more
    with factory() as session:  # SQLite's clock only knows seconds
        for run in session.scalars(select(AnalysisRun)):
            run.created_at = run.created_at - timedelta(minutes=1)
        session.commit()
    # now the analysis cuts differently: scenes 1 and 2 are one
    merged = [SCENES[0], (150, 450), SCENES[3]]
    monkeypatch.setattr(tasks, "detect_scenes", lambda *a, **k: (merged, detect_scenes(a[0])[1]))
    tasks.analyze_source.apply(args=(str(source_id), str(_run(factory, source_id))), throw=True)
    tiles = {(e["start_ms"], e["end_ms"]): bool(e.get("on_demand")) for e, _ in _derivatives(factory, source_id, DerivativeKind.OM_TILE)}
    assert tiles == {SPANS[0]: False, (6000, 18_000): False, SPANS[3]: False, SPANS[1]: True, SPANS[2]: True}
    # the document is as it was, a new one follows the new analysis
    _document(factory, source_id)
    assert _cuts(factory) == [[6000, 12_000, 18_000], [6000, 18_000]]


def test_the_default_document_after_the_first_analysis(stored):
    from seqcarto_api.models import Sequence

    factory, source_id, _ = stored
    tasks.analyze_source.apply(args=(str(source_id), str(_run(factory, source_id, create_document=True))), throw=True)
    assert _cuts(factory) == [[6000, 12_000, 18_000]]
    with factory() as session:
        assert session.scalars(select(Sequence.title)).all() == ["f"]
    # without the wish: none
    tasks.analyze_source.apply(args=(str(source_id), str(_run(factory, source_id))), throw=True)
    assert len(_cuts(factory)) == 1


def test_a_failed_drawing_says_why(stored, monkeypatch):
    factory, source_id, published = stored
    tasks.analyze_source.apply(args=(str(source_id), str(_run(factory, source_id))), throw=True)
    monkeypatch.setattr(tasks, "render_ranges", lambda *a: (_ for _ in ()).throw(RuntimeError("disk full")))
    run_id = _run(factory, source_id, "clip_render", ranges=[[0, 1000]])
    assert tasks.render_clips.apply(args=(str(run_id),)).failed()
    assert _spans(factory, source_id) == SPANS
    with factory() as session:
        run = session.get(AnalysisRun, run_id)
        assert (run.status, run.error) == (AnalysisStatus.FAILED, "disk full")
    assert published[-1][0] == "failed"


def test_a_failed_analysis_keeps_what_was_there(stored, monkeypatch):
    factory, source_id, _ = stored
    tasks.analyze_source.apply(args=(str(source_id), str(_run(factory, source_id))), throw=True)
    monkeypatch.setattr(tasks, "write_spiral", lambda *a: (_ for _ in ()).throw(RuntimeError("disk full")))
    run_id = _run(factory, source_id)
    assert tasks.analyze_source.apply(args=(str(source_id), str(run_id))).failed()
    assert _spans(factory, source_id) == SPANS
    with factory() as session:
        assert session.get(AnalysisRun, run_id).error == "disk full"
        assert session.get(SourceAsset, source_id).status == SourceStatus.READY
