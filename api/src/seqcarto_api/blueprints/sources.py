from __future__ import annotations

import uuid

from flask import Blueprint, g, jsonify, request, send_file

from ..database import get_session
from ..models import DerivativeKind, ProjectRole, SourceAsset, SourceDerivative, SourceProfile, SourceStatus
from ..rbac import NotFound, require_project_role
from ..storage import resolve as resolve_storage_key
from ..storage import save_upload, scaled_height, scaled_image

bp = Blueprint("sources", __name__)

SCALABLE_KINDS = {DerivativeKind.OM_TILE}
IMMUTABLE_MAX_AGE = 365 * 24 * 3600


def _source_dict(source: SourceAsset, *, include_derivatives: bool = True) -> dict:
    body = {
        "id": str(source.id),
        "project_id": str(source.project_id),
        "profile": source.profile.value,
        "status": source.status.value,
        "original_filename": source.original_filename,
        "length": source.length,
        "checksum": source.checksum,
    }
    if include_derivatives:
        body["derivatives"] = [_derivative_dict(d) for d in source.derivatives]
    return body


def _derivative_dict(derivative) -> dict:
    return {
        "id": str(derivative.id),
        "kind": derivative.kind.value,
        "url": f"/api/sources/{derivative.source_id}/derivatives/{derivative.id}/file",
        "extra": derivative.extra,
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


@bp.post("/api/projects/<project_id>/sources")
@require_project_role(ProjectRole.EDITOR)
def upload_source(project_id: str):
    upload = request.files.get("file")
    if upload is None or not upload.filename:
        return jsonify(error="a 'file' part is required"), 400

    storage_key, checksum = save_upload(upload, project_id=g.current_project.id)

    session = get_session()
    source = SourceAsset(
        project_id=g.current_project.id,
        profile=SourceProfile.VIDEO,
        status=SourceStatus.UPLOADED,
        original_filename=upload.filename,
        storage_key=storage_key,
        checksum=checksum,
    )
    session.add(source)
    session.commit()
    return jsonify(_source_dict(source)), 201


@bp.get("/api/projects/<project_id>/sources")
@require_project_role(ProjectRole.READER)
def list_sources(project_id: str):
    return jsonify([_source_dict(s) for s in g.current_project.source_assets])


@bp.get("/api/sources/<source_id>")
@require_project_role(ProjectRole.READER, resolve_project_id=_resolve_project_for_source)
def get_source(source_id: str):
    return jsonify(_source_dict(g.current_source))


@bp.get("/api/sources/<source_id>/file")
@require_project_role(ProjectRole.READER, resolve_project_id=_resolve_project_for_source)
def get_source_file(source_id: str):
    source = g.current_source
    # conditional=True: send_file handles Range requests itself, so the
    # browser's <video> element can scrub without downloading the whole
    # file first -- no extra plumbing needed for this milestone's local
    # disk storage.
    return send_file(resolve_storage_key(source.storage_key), conditional=True, download_name=source.original_filename)


@bp.get("/api/sources/<source_id>/derivatives/<derivative_id>/file")
@require_project_role(ProjectRole.READER, resolve_project_id=_resolve_project_for_source)
def get_derivative_file(source_id: str, derivative_id: str):
    """The derivative's file. `?h=<px>` asks for an image shown that high
    (OM images): a scaled copy is sent instead of the original when one
    is smaller. A derivative never changes (a new analysis makes new
    ones), so the browser may keep it for good."""
    try:
        derivative = get_session().get(SourceDerivative, uuid.UUID(derivative_id))
    except ValueError:
        derivative = None
    if derivative is None or derivative.source_id != g.current_source.id:
        return jsonify(error="not found"), 404
    path = resolve_storage_key(derivative.storage_key)
    requested = request.args.get("h", type=int)
    if requested and requested > 0 and derivative.kind in SCALABLE_KINDS:
        height = scaled_height(requested)
        if height is not None:
            path = scaled_image(path, height)
    response = send_file(path, conditional=True, max_age=IMMUTABLE_MAX_AGE)
    # behind a login: browser cache only, never a shared one
    response.cache_control.public = False
    response.cache_control.private = True
    response.cache_control.immutable = True
    return response
