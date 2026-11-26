from __future__ import annotations

import uuid

from flask import Blueprint, g, jsonify, request
from sqlalchemy import select

from ..database import get_session
from ..events import publish
from ..models import AnalysisRun, AnalysisStatus, ProjectRole, SourceAsset
from ..rbac import NotFound, require_project_role
from ..tasks_client import enqueue_video_analysis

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
    # as the raw sequence: also for a member of a project whose document shows it
    from .sources import _resolve_project_for_reading_source

    return _resolve_project_for_reading_source(session, source_id=str(run.source_id))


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
