"""GET /events: one SSE stream per connection, relaying the messages on the
shared Redis channel (seqcarto_api.events) that are about a project the
listener is a member of. Messages that name no project reach nobody."""

from __future__ import annotations

import json
import uuid

from flask import Blueprint, Response, current_app, stream_with_context
from flask_jwt_extended import get_jwt_identity, jwt_required
from sqlalchemy import select

from ..events import subscribe
from ..models import ProjectMember

bp = Blueprint("events", __name__)


def _format_message(data) -> str:
    if isinstance(data, bytes):
        data = data.decode("utf-8")
    return f"data: {data}\n\n"


def _project_of(data) -> uuid.UUID | None:
    try:
        return uuid.UUID(json.loads(data)["projectId"])
    except (KeyError, TypeError, ValueError, AttributeError):
        return None


def _is_member(user_id: uuid.UUID, project_id: uuid.UUID) -> bool:
    """Asked anew for every message, so a removed member is out at once --
    in a session of its own: a stream stays open for hours and must not
    keep a database connection that long."""
    with current_app.extensions["db_sessionmaker"]() as session:
        return session.scalar(
            select(ProjectMember.id).where(ProjectMember.project_id == project_id, ProjectMember.user_id == user_id)
        ) is not None


def _stream(user_id: uuid.UUID):
    pubsub = subscribe()
    try:
        yield ": connected\n\n"
        for message in pubsub.listen():
            if message["type"] != "message":
                continue
            project_id = _project_of(message["data"])
            if project_id is not None and _is_member(user_id, project_id):
                yield _format_message(message["data"])
    finally:
        pubsub.close()


@bp.get("/api/events")
@jwt_required()
def stream_events():
    user_id = uuid.UUID(get_jwt_identity())
    return Response(stream_with_context(_stream(user_id)), mimetype="text/event-stream")
