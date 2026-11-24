from __future__ import annotations

import uuid

from flask import Blueprint, g, jsonify, request
from sqlalchemy import select

from ..database import get_session
from ..events import publish
from ..models import AnalysisRun, AnalysisStatus, DerivativeKind, ProjectRole, Sequence, SequenceRevision, SourceAsset
from ..rbac import NotFound, require_project_role
from ..tasks_client import enqueue_clip_edit, enqueue_video_analysis

bp = Blueprint("analysis", __name__)


def _run_dict(run: AnalysisRun) -> dict:
    return {
        "id": str(run.id),
        "source_id": str(run.source_id),
        "kind": run.kind,
        "status": run.status.value,
        "progress": run.progress,
        "error": run.error,
        "suggestions": [
            {
                "id": str(s.id),
                "kind": s.kind,
                "position": s.position,
                "confidence": s.confidence,
                "confirmed": s.confirmed,
            }
            for s in run.suggestions
        ],
    }


def _resolve_project_for_source(session, **kwargs) -> uuid.UUID:
    raw = kwargs.get("source_id")
    try:
        source_id = uuid.UUID(raw)
    except (ValueError, TypeError) as exc:
        raise NotFound() from exc
    source = session.get(SourceAsset, source_id)
    if source is None:
        raise NotFound()
    g.current_source = source
    return source.project_id


def _resolve_project_for_run(session, **kwargs) -> uuid.UUID:
    raw = kwargs.get("analysis_run_id")
    try:
        run_id = uuid.UUID(raw)
    except (ValueError, TypeError) as exc:
        raise NotFound() from exc
    run = session.get(AnalysisRun, run_id)
    if run is None:
        raise NotFound()
    g.current_analysis_run = run
    return run.source.project_id


@bp.post("/api/sources/<source_id>/analyze")
@require_project_role(ProjectRole.EDITOR, resolve_project_id=_resolve_project_for_source)
def start_analysis(source_id: str):
    body = request.get_json(force=True, silent=True) or {}
    params = body.get("params") or {}
    if not isinstance(params, dict):
        return jsonify(error="params must be an object"), 400

    session = get_session()
    run = AnalysisRun(
        source_id=g.current_source.id,
        kind="video_analysis",
        params=params,
        status=AnalysisStatus.WAITING,
    )
    session.add(run)
    session.commit()

    enqueue_video_analysis(str(g.current_source.id), str(run.id))
    publish(
        "analysis_run", "created", {"id": str(run.id), "source_id": str(run.source_id)}, project_id=g.current_project.id
    )

    return jsonify(_run_dict(run)), 202


@bp.get("/api/analysis-runs/<analysis_run_id>")
@require_project_role(ProjectRole.READER, resolve_project_id=_resolve_project_for_run)
def get_analysis_run(analysis_run_id: str):
    return jsonify(_run_dict(g.current_analysis_run))


@bp.get("/api/sources/<source_id>/analysis-runs")
@require_project_role(ProjectRole.READER, resolve_project_id=_resolve_project_for_source)
def list_analysis_runs(source_id: str):
    runs = get_session().scalars(
        select(AnalysisRun).where(AnalysisRun.source_id == g.current_source.id).order_by(AnalysisRun.created_at.desc())
    )
    return jsonify([_run_dict(r) for r in runs])


# A split leaves both halves at least this long (a clip needs frames to
# show); a boundary closer than this to a clip edge isn't offered.
MIN_CLIP_MS = 200


def _clip_edit(kind: str, at_ms: int):
    """Queues a clip edit for the worker -- it renders new OM images for the
    affected clips, so this only validates and returns the run (202)."""
    source = g.current_source
    session = get_session()
    busy = session.scalars(
        select(AnalysisRun).where(
            AnalysisRun.source_id == source.id,
            AnalysisRun.kind.in_(("clip_split", "clip_join")),
            AnalysisRun.status.in_((AnalysisStatus.WAITING, AnalysisStatus.RUNNING)),
        )
    ).first()
    if busy is not None:
        return jsonify(error="another clip edit is still running"), 409
    run = AnalysisRun(source_id=source.id, kind=kind, params={"at_ms": at_ms}, status=AnalysisStatus.WAITING)
    session.add(run)
    session.commit()
    enqueue_clip_edit(str(run.id))
    publish(
        "analysis_run", "created", {"id": str(run.id), "source_id": str(run.source_id)}, project_id=g.current_project.id
    )
    return jsonify(_run_dict(run)), 202


def _om_tiles(source: SourceAsset) -> list:
    return sorted((d for d in source.derivatives if d.kind == DerivativeKind.OM_TILE), key=lambda d: d.extra["start_ms"])


def _at_ms(body: dict):
    try:
        return int(body["at_ms"]), None
    except (KeyError, TypeError, ValueError):
        return None, (jsonify(error="at_ms must be an integer"), 400)


@bp.post("/api/sources/<source_id>/clips/split")
@require_project_role(ProjectRole.EDITOR, resolve_project_id=_resolve_project_for_source)
def split_clip(source_id: str):
    """Splits the clip containing at_ms in two, exactly there."""
    at_ms, error = _at_ms(request.get_json(force=True, silent=True) or {})
    if error:
        return error
    inside = [
        t for t in _om_tiles(g.current_source)
        if t.extra["start_ms"] + MIN_CLIP_MS <= at_ms <= t.extra["end_ms"] - MIN_CLIP_MS
    ]
    if not inside:
        return jsonify(error="at_ms is not inside a clip, or too close to its edge"), 400
    return _clip_edit("clip_split", at_ms)


@bp.post("/api/sources/<source_id>/clips/join")
@require_project_role(ProjectRole.EDITOR, resolve_project_id=_resolve_project_for_source)
def join_clips(source_id: str):
    """Joins the two clips meeting at the boundary at_ms into one. Refused
    while a sequence still has a paragraph or text exactly at that boundary
    -- it would otherwise silently move behind the joined clip."""
    body = request.get_json(force=True, silent=True) or {}
    at_ms, error = _at_ms(body)
    if error:
        return error
    tiles = _om_tiles(g.current_source)
    if not any(t.extra["end_ms"] == at_ms for t in tiles) or not any(t.extra["start_ms"] == at_ms for t in tiles):
        return jsonify(error="at_ms is not a boundary between two clips"), 400
    session = get_session()
    for sequence in session.scalars(select(Sequence).where(Sequence.project_id == g.current_source.project_id)):
        revision = session.get(SequenceRevision, sequence.current_revision_id) if sequence.current_revision_id else None
        if revision is None or not any(p.source_id == g.current_source.id for p in revision.placements):
            continue
        if any(t.at == at_ms for t in revision.tags):
            return jsonify(error="a paragraph or text sits at this boundary"), 409
    return _clip_edit("clip_join", at_ms)
