"""The whole way from a film to what is stored, with a real one."""

import uuid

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
            assert (source.status, source.length, run.status, run.progress) == (SourceStatus.READY, FRAMES * 40, AnalysisStatus.READY, 1.0)
            cuts = session.scalars(select(Suggestion.position).where(Suggestion.analysis_run_id == run_id)).all()
            assert sorted(cuts) == [c * 40 for c in CUTS]
            assert {p for _, p in published} == {source.project_id}
        assert _spans(factory, source_id) == SPANS
        ((icon, _),) = _derivatives(factory, source_id, DerivativeKind.ICON)
        assert icon == {"geometry": GEOMETRY}
        for kind in (DerivativeKind.OM_TILE, DerivativeKind.STRIPE_TILE, DerivativeKind.ICON):
            assert all((tmp_path / key).stat().st_size > 0 for _, key in _derivatives(factory, source_id, kind))
    assert published[0][0] == "running" and published[-1][0] == "ready"


def test_split_and_join_again(stored, tmp_path):
    factory, source_id, _ = stored
    tasks.analyze_source.apply(args=(str(source_id), str(_run(factory, source_id))), throw=True)
    tasks.edit_clips.apply(args=(str(_run(factory, source_id, "clip_split", at_ms=8005)),), throw=True)
    assert _spans(factory, source_id) == [SPANS[0], (6000, 8000), (8000, 12_000), *SPANS[2:]]
    tiles = _derivatives(factory, source_id, DerivativeKind.OM_TILE)
    assert [e["scene_index"] for e, _ in tiles] == list(range(5))
    assert all(cv2.imread(str(tmp_path / key)) is not None for _, key in tiles)
    tasks.edit_clips.apply(args=(str(_run(factory, source_id, "clip_join", at_ms=8000)),), throw=True)
    assert _spans(factory, source_id) == SPANS
    assert [e["scene_index"] for e, _ in _derivatives(factory, source_id, DerivativeKind.OM_TILE)] == list(range(4))


def test_a_split_clip_shows_its_own_half(stored, tmp_path):
    """render_ranges seeks: what it shows must be the frames asked for."""
    factory, source_id, _ = stored
    tasks.analyze_source.apply(args=(str(source_id), str(_run(factory, source_id))), throw=True)
    tasks.edit_clips.apply(args=(str(_run(factory, source_id, "clip_join", at_ms=6000)),), throw=True)
    tasks.edit_clips.apply(args=(str(_run(factory, source_id, "clip_split", at_ms=6000)),), throw=True)
    tiles = _derivatives(factory, source_id, DerivativeKind.OM_TILE)
    assert [(e["start_ms"], e["end_ms"]) for e, _ in tiles] == SPANS
    ((_, stripe_key),) = _derivatives(factory, source_id, DerivativeKind.STRIPE_TILE)
    stripe = cv2.imread(str(tmp_path / stripe_key))
    geo = Geometry.for_video(320, 180)
    for (start, end), (_, key) in zip(SCENES[:2], tiles):
        lower = cv2.imread(str(tmp_path / key))[-geo.stripe_h:]
        expected = cv2.resize(stripe[:, start:end], (lower.shape[1], geo.stripe_h), interpolation=cv2.INTER_AREA)
        assert np.abs(lower.astype(int) - expected.astype(int)).mean() < 6


def test_a_failed_edit_changes_nothing_and_says_why(stored):
    factory, source_id, published = stored
    tasks.analyze_source.apply(args=(str(source_id), str(_run(factory, source_id))), throw=True)
    run_id = _run(factory, source_id, "clip_join", at_ms=1234)
    assert tasks.edit_clips.apply(args=(str(run_id),)).failed()
    assert _spans(factory, source_id) == SPANS
    with factory() as session:
        run = session.get(AnalysisRun, run_id)
        assert run.status == AnalysisStatus.FAILED and "boundary" in run.error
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
