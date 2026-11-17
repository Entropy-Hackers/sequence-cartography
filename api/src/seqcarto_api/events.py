"""A single Redis pub/sub channel carrying {"entityType", "event",
"payload"} JSON messages (architecture.md section 8's SSE mechanism,
generalized past the legacy {storeID, operation, payload} shape).
Published by both the API (on project/sequence writes) and the video
worker (on analysis-run progress); relayed verbatim by the /events SSE
route."""

from __future__ import annotations

import json
import os

import redis

_CHANNEL = "seqcarto:events"


def _client() -> redis.Redis:
    url = os.environ.get("REDIS_URL", "redis://localhost:6379/2")
    return redis.Redis.from_url(url)


def publish(entity_type: str, event: str, payload: dict) -> None:
    _client().publish(_CHANNEL, json.dumps({"entityType": entity_type, "event": event, "payload": payload}))


def subscribe() -> "redis.client.PubSub":
    pubsub = _client().pubsub()
    pubsub.subscribe(_CHANNEL)
    return pubsub


def channel_name() -> str:
    return _CHANNEL
