"""A single Redis pub/sub channel carrying {"entityType", "event",
"payload", "projectId"} JSON messages (architecture.md section 8's SSE
mechanism, generalized past the legacy {storeID, operation, payload}
shape). Published by both the API (on project/sequence writes) and the
video worker (on analysis-run progress); relayed by the /events SSE route
to the members of the project they are about."""

from __future__ import annotations

import json
import os
import uuid

import redis

_CHANNEL = "seqcarto:events"


def _client() -> redis.Redis:
    url = os.environ.get("REDIS_URL", "redis://localhost:6379/2")
    return redis.Redis.from_url(url)


def publish(entity_type: str, event: str, payload: dict, *, project_id: uuid.UUID | str) -> None:
    """Every event names its project: without one nobody could be told."""
    message = {"entityType": entity_type, "event": event, "payload": payload, "projectId": str(project_id)}
    _client().publish(_CHANNEL, json.dumps(message))


def subscribe() -> "redis.client.PubSub":
    pubsub = _client().pubsub()
    pubsub.subscribe(_CHANNEL)
    return pubsub


def channel_name() -> str:
    return _CHANNEL
