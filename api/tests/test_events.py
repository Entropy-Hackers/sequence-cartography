import json

import seqcarto_api.blueprints.events as events_module

from .conftest import auth_headers, register_and_login


class _FakePubSub:
    def __init__(self, messages):
        self._messages = messages
        self.closed = False

    def listen(self):
        yield {"type": "subscribe", "data": 1}
        for msg in self._messages:
            yield {"type": "message", "data": msg}

    def close(self):
        self.closed = True


def test_events_requires_auth(client):
    resp = client.get("/api/events")
    assert resp.status_code == 401


def test_events_stream_relays_messages_and_ignores_subscribe_frames(client, monkeypatch):
    token, _ = register_and_login(client)
    project_id = client.post("/api/projects", json={"name": "p"}, headers=auth_headers(token)).get_json()["id"]
    message = {"entityType": "analysis_run", "event": "updated", "payload": {}, "projectId": project_id}
    fake = _FakePubSub([json.dumps(message).encode()])
    monkeypatch.setattr(events_module, "subscribe", lambda: fake)

    resp = client.get(f"/api/events?token={token}")
    assert resp.status_code == 200
    assert resp.mimetype == "text/event-stream"
    body = resp.get_data(as_text=True)
    assert "analysis_run" in body
    assert fake.closed
