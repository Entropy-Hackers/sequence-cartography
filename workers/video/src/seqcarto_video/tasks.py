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
from .omimage import render, render_ranges, video_fps
from .plan import cut_positions, frame_to_ms, om_tile_extra, plan_clip_edit, scene_extras, stripe_extras

log = logging.getLogger(__name__)

_engine = None
_session_factory = None


def _make_session() -> Session:
    global _engine, _session_factory
    if _session_factory is None:
        _engine = create_engine(os.environ["DATABASE_URL"], pool_pre_ping=True)
        _session_factory = sessionmaker(bind=_engine, expire_on_commit=False)
    return _session_factory()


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
        project_id=run.source.project_id,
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

        def add(kind, path, extra):
            key = path.relative_to(storage_root()).as_posix()
            session.add(SourceDerivative(source_id=source.id, kind=kind, storage_key=key, extra=extra))

        for path, extra in zip(result.omimages, scene_extras(result.scenes, info.fps), strict=True):
            add(DerivativeKind.OM_TILE, path, extra)
        stripes = stripe_extras(len(result.stripe_tiles), result.frames_read, info.fps)
        for path, extra in zip(result.stripe_tiles, stripes, strict=True):
            add(DerivativeKind.STRIPE_TILE, path, extra)
        spiral_path = write_spiral(result.stripe_tiles, out_dir / "spiral.webp")
        add(DerivativeKind.ICON, spiral_path, {"geometry": GEOMETRY})

        for position in cut_positions(result.scenes, info.fps):
            session.add(Suggestion(analysis_run_id=run.id, kind="cut_candidate", position=position))

        source.length = frame_to_ms(result.frames_read, info.fps)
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

        edit = plan_clip_edit(run.kind, [(t.extra["start_ms"], t.extra["end_ms"]) for t in tiles], at_ms, fps)
        paths = [out_dir / f"{i}.jpg" for i in range(len(edit.ranges))]
        plans = render_ranges(video_path, edit.ranges, fps, paths)

        for index in edit.replaced:
            session.delete(tiles[index])
        for (span_start, span_end), plan, path in zip(edit.spans, plans, paths, strict=True):
            session.add(
                SourceDerivative(
                    source_id=source.id,
                    kind=DerivativeKind.OM_TILE,
                    storage_key=path.relative_to(storage_root()).as_posix(),
                    extra=om_tile_extra(0, span_start, span_end, plan, fps),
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
