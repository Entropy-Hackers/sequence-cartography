"""The video profile's single analysis task: probe, detect scene cuts,
and render OM-images/stripe tiles in one pass over the file, then
persist everything as SourceDerivative/Suggestion rows.

Kept as one task rather than a literal probe/proxy/detect/om-tiles
chain: detect_scenes and render() each read the whole video once, and
splitting them into separate Celery tasks would mean reading the file
from disk twice for no benefit at this scale. A real transcoded replay
proxy (for in-browser scrubbing independent of the original container)
is deliberately out of scope for this slice -- see the plan's M2 notes.
"""

from __future__ import annotations

import logging
import os
import uuid

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from seqcarto_api.events import publish
from seqcarto_api.models import (
    AnalysisRun,
    AnalysisStatus,
    DerivativeKind,
    SourceAsset,
    SourceDerivative,
    SourceStatus,
    Suggestion,
)
from seqcarto_api.storage import resolve as resolve_storage_key
from seqcarto_api.storage import storage_root

from .celery_app import celery_app
from .detect import DEFAULT_MIN_SCENE_LEN, DEFAULT_THRESHOLD, detect_scenes
from .icon import GEOMETRY, write_spiral
from .omimage import STRIPE_TILE_WIDTH, render, render_ranges, video_fps

log = logging.getLogger(__name__)

_engine = None
_session_factory = None


def _make_session() -> Session:
    global _engine, _session_factory
    if _session_factory is None:
        _engine = create_engine(os.environ["DATABASE_URL"], pool_pre_ping=True)
        _session_factory = sessionmaker(bind=_engine, expire_on_commit=False)
    return _session_factory()


def _frame_to_ms(frame: int, fps: float) -> int:
    return round(frame / fps * 1000)


def _publish_run(run: AnalysisRun) -> None:
    publish(
        "analysis_run",
        "updated",
        {
            "id": str(run.id),
            "source_id": str(run.source_id),
            "status": run.status.value,
            "progress": run.progress,
            "error": run.error,
        },
    )


@celery_app.task(name="seqcarto_video.analyze_source", bind=True)
def analyze_source(self, source_id: str, analysis_run_id: str) -> None:
    session = _make_session()
    run_uuid = uuid.UUID(analysis_run_id)
    try:
        run = session.get(AnalysisRun, run_uuid)
        source = session.get(SourceAsset, uuid.UUID(source_id))
        if run is None or source is None:
            log.warning("analysis run %s or source %s vanished before analysis started", analysis_run_id, source_id)
            return

        run.status = AnalysisStatus.RUNNING
        run.progress = 0.0
        session.commit()
        _publish_run(run)

        video_path = resolve_storage_key(source.storage_key)
        threshold = run.params.get("threshold", DEFAULT_THRESHOLD)
        min_scene_len = run.params.get("min_scene_len", DEFAULT_MIN_SCENE_LEN)

        scenes, info = detect_scenes(video_path, threshold=threshold, min_scene_len=min_scene_len)
        run.progress = 0.4
        session.commit()
        _publish_run(run)

        out_dir = storage_root() / "sources" / str(source.project_id) / str(source.id) / "analysis" / str(run.id)
        result = render(video_path, scenes, info.fps, out_dir)

        # Re-analyzing a source is meant to be safe to repeat: without this,
        # every re-run just appends a second (third, ...) full set of
        # derivatives alongside the old ones, since scene detection is
        # deterministic and produces the same scene_index/start_ms/end_ms
        # again -- om_tile lookups would then return two tiles per scene.
        stale_kinds = (DerivativeKind.OM_TILE, DerivativeKind.STRIPE_TILE, DerivativeKind.ICON)
        for stale in list(source.derivatives):
            if stale.kind in stale_kinds:
                session.delete(stale)
        session.flush()

        for plan, img_path in zip(result.scenes, result.omimages, strict=True):
            session.add(
                SourceDerivative(
                    source_id=source.id,
                    kind=DerivativeKind.OM_TILE,
                    storage_key=img_path.relative_to(storage_root()).as_posix(),
                    extra={
                        "scene_index": plan.index,
                        "start_ms": _frame_to_ms(plan.start, info.fps),
                        "end_ms": _frame_to_ms(plan.end, info.fps),
                        "keyframes_ms": [_frame_to_ms(f, info.fps) for f in plan.keyframes],
                        "thumbnails_ms": [_frame_to_ms(f, info.fps) for f in plan.thumbnails],
                    },
                )
            )

        for tile_index, tile_path in enumerate(result.stripe_tiles):
            frame_start = tile_index * STRIPE_TILE_WIDTH
            frame_end = min(result.frames_read, frame_start + STRIPE_TILE_WIDTH)
            session.add(
                SourceDerivative(
                    source_id=source.id,
                    kind=DerivativeKind.STRIPE_TILE,
                    storage_key=tile_path.relative_to(storage_root()).as_posix(),
                    extra={
                        "tile_index": tile_index,
                        "start_ms": _frame_to_ms(frame_start, info.fps),
                        "end_ms": _frame_to_ms(frame_end, info.fps),
                    },
                )
            )

        spiral_path = write_spiral(result.stripe_tiles, out_dir / "spiral.webp")
        session.add(
            SourceDerivative(
                source_id=source.id,
                kind=DerivativeKind.ICON,
                storage_key=spiral_path.relative_to(storage_root()).as_posix(),
                extra={"geometry": GEOMETRY},
            )
        )

        # A cut candidate is the boundary *between* scenes -- scene 0's
        # own start (position 0) is the sequence start, not a cut.
        for plan in result.scenes[1:]:
            session.add(
                Suggestion(
                    analysis_run_id=run.id,
                    kind="cut_candidate",
                    position=_frame_to_ms(plan.start, info.fps),
                )
            )

        source.length = _frame_to_ms(result.frames_read, info.fps)
        source.status = SourceStatus.READY
        run.status = AnalysisStatus.READY
        run.progress = 1.0
        session.commit()
        _publish_run(run)
    except Exception as exc:
        session.rollback()
        run = session.get(AnalysisRun, run_uuid)
        if run is not None:
            run.status = AnalysisStatus.FAILED
            run.error = str(exc)[:2000]
            session.commit()
            _publish_run(run)
        log.exception("analysis run %s failed", analysis_run_id)
        raise
    finally:
        session.close()


def _ms_to_frame(ms: int, fps: float) -> int:
    return round(ms * fps / 1000)


def _om_tile_extra(index: int, start_ms: int, end_ms: int, plan, fps: float) -> dict:
    return {
        "scene_index": index,
        "start_ms": start_ms,
        "end_ms": end_ms,
        "keyframes_ms": [_frame_to_ms(f, fps) for f in plan.keyframes],
        "thumbnails_ms": [_frame_to_ms(f, fps) for f in plan.thumbnails],
    }


@celery_app.task(name="seqcarto_video.edit_clips", bind=True)
def edit_clips(self, analysis_run_id: str) -> None:
    """Splits one clip in two at a position, or joins the two clips meeting
    at a boundary into one -- the clip boundaries come from scene detection
    but are editable ("Clip teilen" / "Clips verbinden" in the editor). The
    affected clips get freshly rendered OM images; their outer boundaries
    keep their exact stored positions so neighbours and structure tags
    stay aligned."""
    session = _make_session()
    run_uuid = uuid.UUID(analysis_run_id)
    try:
        run = session.get(AnalysisRun, run_uuid)
        if run is None:
            log.warning("clip edit run %s vanished", analysis_run_id)
            return
        source = run.source
        run.status = AnalysisStatus.RUNNING
        session.commit()
        _publish_run(run)

        at_ms = int(run.params["at_ms"])
        video_path = resolve_storage_key(source.storage_key)
        fps = video_fps(video_path)
        tiles = sorted(
            (d for d in source.derivatives if d.kind == DerivativeKind.OM_TILE), key=lambda d: d.extra["start_ms"]
        )
        out_dir = storage_root() / "sources" / str(source.project_id) / str(source.id) / "clips" / str(run.id)

        if run.kind == "clip_split":
            tile = next(t for t in tiles if t.extra["start_ms"] < at_ms < t.extra["end_ms"])
            start_ms, end_ms = tile.extra["start_ms"], tile.extra["end_ms"]
            cut = _ms_to_frame(at_ms, fps)
            start_f, end_f = _ms_to_frame(start_ms, fps), _ms_to_frame(end_ms, fps)
            if not start_f < cut < end_f:
                raise ValueError("split position does not fall inside the clip")
            cut_ms = _frame_to_ms(cut, fps)
            paths = [out_dir / "a.jpg", out_dir / "b.jpg"]
            plans = render_ranges(video_path, [(start_f, cut), (cut, end_f)], fps, paths)
            replaced = [tile]
            new_spans = [(start_ms, cut_ms), (cut_ms, end_ms)]
        elif run.kind == "clip_join":
            left = next(t for t in tiles if t.extra["end_ms"] == at_ms)
            right = next(t for t in tiles if t.extra["start_ms"] == at_ms)
            start_ms, end_ms = left.extra["start_ms"], right.extra["end_ms"]
            paths = [out_dir / "joined.jpg"]
            plans = render_ranges(video_path, [(_ms_to_frame(start_ms, fps), _ms_to_frame(end_ms, fps))], fps, paths)
            replaced = [left, right]
            new_spans = [(start_ms, end_ms)]
        else:
            raise ValueError(f"unknown clip edit {run.kind!r}")

        for old in replaced:
            session.delete(old)
        for (span_start, span_end), plan, path in zip(new_spans, plans, paths, strict=True):
            session.add(
                SourceDerivative(
                    source_id=source.id,
                    kind=DerivativeKind.OM_TILE,
                    storage_key=path.relative_to(storage_root()).as_posix(),
                    extra=_om_tile_extra(0, span_start, span_end, plan, fps),
                )
            )
        session.flush()
        session.refresh(source)
        ordered = sorted(
            (d for d in source.derivatives if d.kind == DerivativeKind.OM_TILE), key=lambda d: d.extra["start_ms"]
        )
        for index, derivative in enumerate(ordered):
            if derivative.extra.get("scene_index") != index:
                derivative.extra = {**derivative.extra, "scene_index": index}

        run.status = AnalysisStatus.READY
        run.progress = 1.0
        session.commit()
        _publish_run(run)
    except Exception as exc:
        session.rollback()
        run = session.get(AnalysisRun, run_uuid)
        if run is not None:
            run.status = AnalysisStatus.FAILED
            run.error = str(exc)[:2000]
            session.commit()
            _publish_run(run)
        log.exception("clip edit run %s failed", analysis_run_id)
        raise
    finally:
        session.close()
