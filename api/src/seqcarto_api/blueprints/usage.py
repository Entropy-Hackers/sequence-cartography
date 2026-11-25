"""GET /storage: what one's projects take up; tidying up."""

from __future__ import annotations

import shutil
import uuid

from flask import Blueprint, g, jsonify
from flask_jwt_extended import get_jwt_identity, jwt_required
from sqlalchemy import func, select

from ..database import get_session
from ..deletion import documents_using
from ..documents import used_ranges
from ..models import AnalysisRun, AnalysisStatus, ProjectMember, ProjectRole, Sequence, SequenceRevision, SourceAsset
from ..rbac import require_project_role
from ..storage import storage_root
from ..usage import remove_leftovers, total_of, usage_of
from .sources import _resolve_project_for_source

bp = Blueprint("usage", __name__)


@bp.get("/api/storage")
@jwt_required()
def storage():
    session = get_session()
    memberships = session.scalars(
        select(ProjectMember).where(ProjectMember.user_id == uuid.UUID(get_jwt_identity()))
    ).all()
    projects = {m.project_id: m for m in memberships}
    sources = session.scalars(select(SourceAsset).where(SourceAsset.project_id.in_(list(projects)))).all()
    usage = usage_of(session, sources)
    used = documents_using(session, [s.id for s in sources])
    shown = used_ranges(session, [s.id for s in sources])
    versions = session.execute(
        select(Sequence.id, Sequence.title, Sequence.project_id, func.count(SequenceRevision.id))
        .join(SequenceRevision, SequenceRevision.sequence_id == Sequence.id)
        .where(Sequence.project_id.in_(list(projects)))
        .group_by(Sequence.id, Sequence.title, Sequence.project_id)
    ).all()
    disk = shutil.disk_usage(storage_root())
    return jsonify(
        disk={"total": disk.total, "free": disk.free},
        total=total_of(usage.values()),
        projects=sorted(
            ({"id": str(i), "name": m.project.name, "role": m.role.value} for i, m in projects.items()),
            key=lambda p: p["name"].lower(),
        ),
        raw_sequences=[
            {
                "id": str(s.id),
                "project_id": str(s.project_id),
                "filename": s.original_filename,
                "length": s.length,
                "status": s.status.value,
                "original": usage[s.id].original,
                "pictures": usage[s.id].pictures,
                "leftovers": usage[s.id].leftovers,
                "shared": usage[s.id].shared,
                "documents": used.get(s.id, []),
                "used_ranges": shown.get(s.id, []),
            }
            for s in sources
        ],
        documents=[
            {"id": str(i), "title": title, "project_id": str(p), "versions": n}
            for i, title, p, n in sorted(versions, key=lambda v: -v[3])
        ],
    )


@bp.post("/api/sources/<source_id>/tidy")
@require_project_role(ProjectRole.EDITOR, resolve_project_id=_resolve_project_for_source)
def tidy(source_id: str):
    """Deletes the leftovers of earlier analyses and clip edits."""
    session = get_session()
    running = session.scalar(
        select(AnalysisRun.id).where(AnalysisRun.source_id == g.current_source.id, AnalysisRun.status == AnalysisStatus.RUNNING).limit(1)
    )
    if running is not None:
        return jsonify(error="an analysis of this raw sequence is running"), 409
    return jsonify(freed=remove_leftovers(session, g.current_source))
