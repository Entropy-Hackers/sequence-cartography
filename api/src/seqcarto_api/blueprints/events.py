"""GET /events: one SSE stream per connection, relaying every message on
the shared Redis channel (seqcarto_api.events) verbatim. No per-project
filtering on the server side yet -- the payload always carries enough
(ids, entityType) for a client to filter client-side; narrowing this to
one Redis channel per project is a fast-follow once it matters at scale."""

from __future__ import annotations

from flask import Blueprint, Response, stream_with_context
from flask_jwt_extended import jwt_required

from ..events import subscribe

bp = Blueprint("events", __name__)


def _format_message(data) -> str:
    if isinstance(data, bytes):
        data = data.decode("utf-8")
    return f"data: {data}\n\n"


def _stream():
    pubsub = subscribe()
    try:
        yield ": connected\n\n"
        for message in pubsub.listen():
            if message["type"] != "message":
                continue
            yield _format_message(message["data"])
    finally:
        pubsub.close()


@bp.get("/api/events")
@jwt_required()
def stream_events():
    return Response(stream_with_context(_stream()), mimetype="text/event-stream")
