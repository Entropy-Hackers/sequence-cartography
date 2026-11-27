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

import hashlib
import logging
import os
import uuid

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from seqcarto_api.documents import create_document, free_title, ranges_ever_shown
from seqcarto_api.events import publish
from seqcarto_api.models import (
    AnalysisRun,
    AnalysisStatus,
    DerivativeKind,
    SourceAsset,
    SourceDerivative,
    SourcePart,
    SourceStatus,
    Suggestion,
)
from seqcarto_api.storage import resolve as resolve_storage_key
from seqcarto_api.storage import storage_root

from .celery_app import celery_app
from .compose import Word, compose
from .detect import DEFAULT_MIN_SCENE_LEN, DEFAULT_THRESHOLD, detect_scenes
from .icon import GEOMETRY, geometry_for, write_spiral
from seqcarto_core.kinds import BY_ID, spiral_turns
from .omimage import render, render_ranges, video_fps
from .plan import adjoining, cut_positions, frame_ranges, frame_to_ms, om_tile_extra, scene_extras, stripe_extras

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

        # Re-analyzing a source is meant to be safe to repeat: what an earlier
        # run produced goes, or every re-run would append a second set --
        # except pictures of clips documents show (in any revision), which
        # an analysis cutting differently doesn't draw again.
        new_scenes = scene_extras(result.scenes, info.fps)
        redrawn = {(e["start_ms"], e["end_ms"]) for e in new_scenes}
        shown = ranges_ever_shown(session, source.id)
        for stale in list(source.derivatives):
            span = (stale.extra.get("start_ms"), stale.extra.get("end_ms"))
            if stale.kind == DerivativeKind.OM_TILE and span in shown and span not in redrawn:
                stale.extra = {**stale.extra, "on_demand": True}
            elif stale.kind in (DerivativeKind.OM_TILE, DerivativeKind.STRIPE_TILE, DerivativeKind.ICON):
                session.delete(stale)
        session.flush()

        def add(kind, path, extra):
            key = path.relative_to(storage_root()).as_posix()
            session.add(SourceDerivative(source_id=source.id, kind=kind, storage_key=key, extra=extra))

        for path, extra in zip(result.omimages, new_scenes, strict=True):
            add(DerivativeKind.OM_TILE, path, extra)
        stripes = stripe_extras(len(result.stripe_tiles), result.frames_read, info.fps)
        for path, extra in zip(result.stripe_tiles, stripes, strict=True):
            add(DerivativeKind.STRIPE_TILE, path, extra)
        spiral_path = write_spiral(result.stripe_tiles, out_dir / "spiral.webp")
        add(DerivativeKind.ICON, spiral_path, {"geometry": GEOMETRY})
        by_length = geometry_for(spiral_turns(BY_ID.get(source.kind) or BY_ID["movie"], frame_to_ms(result.frames_read, info.fps)))
        add(DerivativeKind.ICON, write_spiral(result.stripe_tiles, out_dir / "spiral-by-length.webp", by_length), {"geometry": by_length})

        cuts = cut_positions(result.scenes, info.fps)
        for position in cuts:
            session.add(Suggestion(analysis_run_id=run.id, kind="cut_candidate", position=position))

        source.length = frame_to_ms(result.frames_read, info.fps)
        source.frame_rate = info.fps
        if not source.parts:  # uploaded before raw sequences had parts
            source.parts.append(SourcePart(ordinal=0, title="", original_filename=source.original_filename, storage_key=source.storage_key, start=0, end=0, checksum=source.checksum))
        if len(source.parts) == 1:
            source.parts[0].end = source.length
        source.status = SourceStatus.READY
        if run.params.get("create_document"):
            title = free_title(session, source.project_id, source.original_filename)
            create_document(session, source, title, cuts=cuts, title_paragraph=True)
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


@celery_app.task(name="seqcarto_video.render_clips", bind=True)
def render_clips(self, analysis_run_id: str) -> None:
    """Draws the OM images of the ranges a document's clips show and that
    have none yet (cut or joined in the editor). They are added to the raw
    sequence's pictures: every document showing the same range uses them."""
    session = _make_session()
    run_uuid = uuid.UUID(analysis_run_id)
    try:
        run = session.get(AnalysisRun, run_uuid)
        if run is None:
            log.warning("clip render run %s vanished", analysis_run_id)
            return
        source = run.source
        run.status = AnalysisStatus.RUNNING
        session.commit()
        _publish_run(run)

        there = {
            (d.extra["start_ms"], d.extra["end_ms"]) for d in source.derivatives if d.kind == DerivativeKind.OM_TILE and not d.extra.get("variant")
        }
        wanted = [(a, b) for a, b in map(tuple, run.params["ranges"]) if (a, b) not in there]
        out_dir = storage_root() / "sources" / str(source.project_id) / str(source.id) / "clips" / str(run.id)
        if source.kind != "movie":
            # other kinds: put together from the pictures their analysis drew per word
            words = [
                Word(
                    d.extra["start_ms"], d.extra["end_ms"], resolve_storage_key(d.storage_key), tuple(d.extra["breaks"]),
                    tuple((key.split("-", 1)[0], key.split("-", 1)[1], resolve_storage_key(path)) for key, path in (d.extra.get("bands") or {}).items()),
                )
                for d in source.derivatives
                if d.kind == DerivativeKind.OM_TILE and d.extra.get("base")
            ]
            there = {(d.extra.get("start_ms"), d.extra.get("end_ms"), d.extra.get("variant") or "") for d in source.derivatives if d.kind == DerivativeKind.OM_TILE}
            asked = [(a, b, "") for a, b in wanted] + [tuple(v) for v in run.params.get("variants", [])]
            for a, b, variant in asked:
                if (a, b, variant) in there:
                    continue
                path = out_dir / (f"{a}-{b}-{hashlib.sha1(variant.encode()).hexdigest()[:10]}.webp" if variant else f"{a}-{b}.webp")
                extra = compose(words, a, b, path, variant)
                session.add(SourceDerivative(source_id=source.id, kind=DerivativeKind.OM_TILE, storage_key=path.relative_to(storage_root()).as_posix(), extra={**extra, "on_demand": True}))
                there.add((a, b, variant))
            wanted = []
        video_path = resolve_storage_key(source.storage_key) if wanted else None
        fps = video_fps(video_path) if wanted else 0
        for group in adjoining(wanted):
            paths = [out_dir / f"{a}-{b}.jpg" for a, b in group]
            plans = render_ranges(video_path, frame_ranges(group, fps), fps, paths)
            for (a, b), plan, path in zip(group, plans, paths, strict=True):
                session.add(
                    SourceDerivative(
                        source_id=source.id,
                        kind=DerivativeKind.OM_TILE,
                        storage_key=path.relative_to(storage_root()).as_posix(),
                        extra={**om_tile_extra(0, a, b, plan, fps), "on_demand": True},
                    )
                )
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
        log.exception("clip render run %s failed", analysis_run_id)
        raise
    finally:
        session.close()


@celery_app.task(name="seqcarto_video.respiral", bind=True)
def respiral_source(self, source_id: str) -> None:
    """The spiral by length of one raw sequence (respiral.py), e.g. after an import."""
    from .respiral import respiral

    session = _make_session()
    try:
        source = session.get(SourceAsset, uuid.UUID(source_id))
        if source is not None:
            log.info("respiral %s: %s", source_id, respiral(session, source))
            session.commit()
    finally:
        session.close()
