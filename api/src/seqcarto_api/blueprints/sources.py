from __future__ import annotations

import mimetypes
import uuid

from flask import Blueprint, g, jsonify, request, send_file
from flask_jwt_extended import get_jwt_identity

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from ..database import get_session
from ..documents import used_ranges
from ..deletion import delete_raw_sequence, documents_using, remove_unused_folders
from ..models import (
    AnalysisRun,
    AnalysisStatus,
    DerivativeKind,
    Placement,
    ProjectMember,
    Sequence,
    ProjectRole,
    SourceAsset,
    SourceDerivative,
    SourcePart,
    SourceProfile,
    SourceStatus,
)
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
        "kind": source.kind,
        "status": source.status.value,
        "original_filename": source.original_filename,
        "length": source.length,
        "frame_rate": source.frame_rate,
        "checksum": source.checksum,
    }
    body["parts"] = [
        {"title": p.title, "original_filename": p.original_filename, "start": p.start, "end": p.end} for p in source.parts
    ]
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


def _resolve_project_for_reading_source(session, **kwargs) -> uuid.UUID:
    """For reading: the raw sequence's own project -- or, for someone who is
    no member there, a project of theirs with a document showing it (a
    document may mix raw sequences of other projects; docs/konzept-
    sequenzarten.md). Showing a part of it there shares it there."""
    own = _resolve_project_for_source(session, **kwargs)
    user = uuid.UUID(get_jwt_identity())
    if session.scalar(select(ProjectMember.id).where(ProjectMember.project_id == own, ProjectMember.user_id == user)) is not None:
        return own
    shown_in = session.scalar(
        select(Sequence.project_id)
        .join(Placement, Placement.revision_id == Sequence.current_revision_id)
        .join(ProjectMember, ProjectMember.project_id == Sequence.project_id)
        .where(Placement.source_id == g.current_source.id, ProjectMember.user_id == user)
        .limit(1)
    )
    return shown_in or own


@bp.post("/api/projects/<project_id>/sources")
@require_project_role(ProjectRole.EDITOR)
def upload_source(project_id: str):
    upload = request.files.get("file")
    if upload is None or not upload.filename:
        return jsonify(error="a 'file' part is required"), 400
    if g.current_project.kind != "movie":
        # other kinds come in through their own import (docs/konzept-sequenzarten.md)
        return jsonify(error="only films can be uploaded here"), 400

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
    source.parts.append(SourcePart(ordinal=0, title="", original_filename=upload.filename, storage_key=storage_key, start=0, end=0, checksum=checksum))
    session.add(source)
    session.commit()
    return jsonify(_source_dict(source)), 201


@bp.get("/api/projects/<project_id>/sources")
@require_project_role(ProjectRole.READER)
def list_sources(project_id: str):
    """For an overview: of the derivatives only the preview picture (a long
    film has thousands), and which documents refer to each."""
    session = get_session()
    sources = session.scalars(
        select(SourceAsset).where(SourceAsset.project_id == g.current_project.id).order_by(SourceAsset.created_at)
    ).all()
    ids = [s.id for s in sources]
    previews = session.scalars(
        select(SourceDerivative).where(SourceDerivative.source_id.in_(ids), SourceDerivative.kind == DerivativeKind.ICON)
    ).all()
    used = documents_using(session, ids)
    shown = used_ranges(session, ids)
    return jsonify([
        {
            **_source_dict(s, include_derivatives=False),
            "derivatives": [_derivative_dict(d) for d in previews if d.source_id == s.id],
            "documents": used.get(s.id, []),
            "used_ranges": shown.get(s.id, []),
        }
        for s in sources
    ])


@bp.delete("/api/sources/<source_id>")
@require_project_role(ProjectRole.EDITOR, resolve_project_id=_resolve_project_for_source)
def delete_source(source_id: str):
    """A raw sequence nothing refers to any more, with its files."""
    session = get_session()
    source = g.current_source
    used = documents_using(session, [source.id]).get(source.id)
    if used:
        return jsonify(error="documents refer to this raw sequence", documents=used), 409
    running = session.scalar(
        select(AnalysisRun.id).where(AnalysisRun.source_id == source.id, AnalysisRun.status == AnalysisStatus.RUNNING).limit(1)
    )
    if running is not None:
        return jsonify(error="an analysis of this raw sequence is running"), 409
    try:
        folders = delete_raw_sequence(session, source)
        session.commit()
    except IntegrityError:
        # a document took it up in this very moment
        session.rollback()
        return jsonify(error="documents refer to this raw sequence"), 409
    remove_unused_folders(session, folders)
    return "", 204


@bp.get("/api/sources/<source_id>")
@require_project_role(ProjectRole.READER, resolve_project_id=_resolve_project_for_reading_source)
def get_source(source_id: str):
    return jsonify(_source_dict(g.current_source))


# not every image knows them (the slim Python one has no mime.types)
MEDIA_TYPES = {".m4a": "audio/mp4", ".mp4": "video/mp4", ".m4v": "video/mp4", ".mov": "video/quicktime", ".webm": "video/webm",
               ".mkv": "video/x-matroska", ".mp3": "audio/mpeg", ".wav": "audio/wav", ".ogg": "audio/ogg", ".flac": "audio/flac"}


def _media_type(name: str) -> str | None:
    suffix = name[name.rfind("."):].lower() if "." in name else ""
    return MEDIA_TYPES.get(suffix) or mimetypes.guess_type(name)[0]


@bp.get("/api/sources/<source_id>/file")
@require_project_role(ProjectRole.READER, resolve_project_id=_resolve_project_for_reading_source)
def get_source_file(source_id: str):
    source = g.current_source
    # conditional=True: send_file handles Range requests itself, so the
    # browser's <video> element can scrub without downloading the whole
    # file first -- no extra plumbing needed for this milestone's local
    # disk storage.
    # the type from the stored file's name, else the uploaded one's: an
    # imported recording is sound.m4a under a title without an extension,
    # and Safari plays no sound sent as application/octet-stream
    mimetype = _media_type(source.storage_key) or _media_type(source.original_filename)
    return send_file(resolve_storage_key(source.storage_key), conditional=True, download_name=source.original_filename, mimetype=mimetype)


@bp.get("/api/sources/<source_id>/derivatives/<derivative_id>/file")
@require_project_role(ProjectRole.READER, resolve_project_id=_resolve_project_for_reading_source)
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
