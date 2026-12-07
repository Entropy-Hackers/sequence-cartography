"""Who may do what, for every route there is (Bauauftrag section 10,
"Rollenprüfung"). The routes come from app.url_map: a new one without an
entry in ROUTES fails, so none can be added unchecked.

Every permitted call is made with a valid body and must succeed -- a 400
would prove nothing about access. Every refused one must leave the
database exactly as it was."""

import uuid

import pytest
from flask_jwt_extended import create_access_token
from sqlalchemy import select
from werkzeug.security import generate_password_hash

from seqcarto_api.models import (
    AnalysisRun,
    AnalysisStatus,
    Base,
    DerivativeKind,
    Feature,
    ParagraphStyle,
    Placement,
    Project,
    ProjectMember,
    ProjectRole,
    Sequence,
    SequenceRevision,
    SourceAsset,
    SourceDerivative,
    SourceProfile,
    SourceStatus,
    StructureTag,
    Suggestion,
    User,
)

PUBLIC, USER, READER, EDITOR, OWNER, ADMIN = "public", "user", "reader", "editor", "owner", "admin"
# the admin is in no project: administering accounts opens none of them
ACTORS = ("owner", "editor", "reader", "outsider", "admin", "anonymous")
PASSWORD = "password123"
HASH = generate_password_hash(PASSWORD)  # once: hashing per test adds up

# (method, rule) -> who may. USER: anybody logged in (sees only their own).
ROUTES = {
    ("GET", "/api/healthz"): PUBLIC,
    ("POST", "/api/auth/register"): PUBLIC,
    ("POST", "/api/auth/login"): PUBLIC,
    ("GET", "/api/auth/me"): USER,
    ("POST", "/api/auth/password"): USER,
    ("GET", "/api/admin/users"): ADMIN,
    ("POST", "/api/admin/users"): ADMIN,
    ("PATCH", "/api/admin/users/<user_id>"): ADMIN,
    ("DELETE", "/api/admin/users/<user_id>"): ADMIN,
    ("GET", "/api/events"): USER,
    ("POST", "/api/projects"): USER,
    ("GET", "/api/projects"): USER,
    ("GET", "/api/storage"): USER,
    ("GET", "/api/kinds"): USER,
    ("GET", "/api/projects/<project_id>"): READER,
    ("PATCH", "/api/projects/<project_id>"): EDITOR,
    ("DELETE", "/api/projects/<project_id>"): OWNER,
    ("GET", "/api/projects/<project_id>/members"): READER,
    ("POST", "/api/projects/<project_id>/members"): OWNER,
    ("PATCH", "/api/projects/<project_id>/members/<member_user_id>"): OWNER,
    ("DELETE", "/api/projects/<project_id>/members/<member_user_id>"): OWNER,
    ("POST", "/api/projects/<project_id>/sequences"): EDITOR,
    ("GET", "/api/projects/<project_id>/sequences"): READER,
    ("POST", "/api/projects/<project_id>/sources"): EDITOR,
    ("GET", "/api/projects/<project_id>/sources"): READER,
    ("GET", "/api/sources/<source_id>"): READER,
    ("DELETE", "/api/sources/<source_id>"): EDITOR,
    ("GET", "/api/sources/<source_id>/file"): READER,
    ("GET", "/api/sources/<source_id>/derivatives/<derivative_id>/file"): READER,
    ("GET", "/api/sources/<source_id>/analysis-runs"): READER,
    ("POST", "/api/sources/<source_id>/analyze"): EDITOR,
    ("POST", "/api/sources/<source_id>/tidy"): EDITOR,
    ("POST", "/api/sources/<source_id>/default-document"): EDITOR,
    ("GET", "/api/analysis-runs/<analysis_run_id>"): READER,
    ("GET", "/api/sequences/<sequence_id>"): READER,
    ("PATCH", "/api/sequences/<sequence_id>"): EDITOR,
    ("DELETE", "/api/sequences/<sequence_id>"): EDITOR,
    ("POST", "/api/sequences/<sequence_id>/copy"): EDITOR,
    ("POST", "/api/sequences/<sequence_id>/tags"): EDITOR,
    ("PATCH", "/api/sequences/<sequence_id>/tags/<tag_id>"): EDITOR,
    ("DELETE", "/api/sequences/<sequence_id>/tags/<tag_id>"): EDITOR,
    ("POST", "/api/sequences/<sequence_id>/tags/from-suggestions"): EDITOR,
    ("POST", "/api/sequences/<sequence_id>/revert"): EDITOR,
    ("POST", "/api/sequences/<sequence_id>/clips/split"): EDITOR,
    ("POST", "/api/sequences/<sequence_id>/placements"): EDITOR,
    ("POST", "/api/sequences/<sequence_id>/range/paste"): EDITOR,
    ("POST", "/api/sequences/<sequence_id>/range/delete"): EDITOR,
    ("POST", "/api/sequences/<sequence_id>/clips/join"): EDITOR,
    ("POST", "/api/sequences/<sequence_id>/clips/pictures"): EDITOR,
    ("GET", "/api/sequences/<sequence_id>/styles"): READER,
    ("POST", "/api/sequences/<sequence_id>/styles"): EDITOR,
    ("PATCH", "/api/sequences/<sequence_id>/styles/<style_id>"): EDITOR,
    ("DELETE", "/api/sequences/<sequence_id>/styles/<style_id>"): EDITOR,
    ("GET", "/api/sequences/<sequence_id>/features"): READER,
    ("POST", "/api/sequences/<sequence_id>/features"): EDITOR,
    ("PATCH", "/api/sequences/<sequence_id>/features/<feature_id>"): EDITOR,
    ("DELETE", "/api/sequences/<sequence_id>/features/<feature_id>"): EDITOR,
}
RANK = {READER: 0, EDITOR: 1, OWNER: 2}


def _fill_project(session, storage, name, members):
    """A project with one of everything; returns its ids."""
    project = Project(name=name)
    session.add(project)
    session.flush()
    for user, role in members:
        session.add(ProjectMember(project_id=project.id, user_id=user.id, role=role))
    key = f"{name}/original"
    (storage / name).mkdir()
    (storage / key).write_bytes(b"film")
    (storage / name / "om.jpg").write_bytes(b"picture")
    source = SourceAsset(
        project_id=project.id, profile=SourceProfile.VIDEO, status=SourceStatus.READY,
        original_filename="film.mp4", length=10_000, storage_key=key,
    )
    unused = SourceAsset(
        project_id=project.id, profile=SourceProfile.VIDEO, original_filename="unused.mp4", storage_key=f"{name}/unused",
    )
    empty = Project(name=f"{name}, empty")
    session.add_all([source, unused, empty])
    session.flush()
    for user, role in members:
        session.add(ProjectMember(project_id=empty.id, user_id=user.id, role=role))
    tiles = [
        SourceDerivative(source_id=source.id, kind=DerivativeKind.OM_TILE, storage_key=f"{name}/om.jpg",
                         extra={"scene_index": i, "start_ms": i * 5000, "end_ms": (i + 1) * 5000})
        for i in range(2)
    ]
    run = AnalysisRun(source_id=source.id, kind="video_analysis", status=AnalysisStatus.READY, progress=1.0)
    session.add_all([*tiles, run])
    session.flush()
    session.add(Suggestion(analysis_run_id=run.id, kind="cut_candidate", position=5000))
    sequence = Sequence(project_id=project.id, title=name, profile=SourceProfile.VIDEO, hierarchy_profile={})
    session.add(sequence)
    session.flush()
    revision = SequenceRevision(sequence_id=sequence.id)
    style = ParagraphStyle(sequence_id=sequence.id, target="paragraph", name="Eigener", attributes={})
    feature = Feature(sequence_id=sequence.id, type="clip_style", start=0, end=5000, properties={})
    session.add_all([revision, style, feature])
    session.flush()
    tag = StructureTag(revision_id=revision.id, at=2000, level=1, title="Absatz")
    session.add_all([tag, Placement(revision_id=revision.id, order_index=0, source_id=source.id, source_start=0, source_end=10_000, cuts=[5000])])
    sequence.current_revision_id = revision.id
    session.flush()
    return {
        "project_id": str(project.id), "source_id": str(source.id), "derivative_id": str(tiles[0].id),
        "analysis_run_id": str(run.id), "sequence_id": str(sequence.id), "revision_id": str(revision.id),
        "tag_id": str(tag.id), "style_id": str(style.id), "feature_id": str(feature.id),
        "unused_source_id": str(unused.id), "empty_project_id": str(empty.id),
    }


class World:
    """Project "mine" with an owner, an editor and a reader; the outsider
    owns another one, "theirs"."""

    def __init__(self, app, storage):
        self.app = app
        self.client = app.test_client()
        with app.app_context():
            session = app.extensions["db_sessionmaker"]()
            # not through /register: hashing passwords per test adds up
            users = {n: User(email=f"{n}@example.com", password_hash=HASH, is_admin=n == "admin") for n in ("owner", "editor", "reader", "outsider", "guest", "admin")}
            session.add_all(users.values())
            session.flush()
            roles = [(users["owner"], ProjectRole.OWNER), (users["editor"], ProjectRole.EDITOR), (users["reader"], ProjectRole.READER)]
            self.mine = _fill_project(session, storage, "mine", roles)
            self.theirs = _fill_project(session, storage, "theirs", [(users["outsider"], ProjectRole.OWNER)])
            self.users = {n: str(u.id) for n, u in users.items()}
            self.mine["member_user_id"] = self.users["reader"]
            self.theirs["member_user_id"] = self.users["outsider"]
            self.mine["user_id"] = self.users["guest"]  # owns nothing: may be removed
            self.tokens = {n: create_access_token(identity=i) for n, i in self.users.items()}
            session.commit()
            session.close()

    def call(self, actor, method, url, body=None, **kwargs):
        headers = {} if actor == "anonymous" else {"Authorization": f"Bearer {self.tokens[actor]}"}
        if body is not None:
            kwargs["json"] = body
        return self.client.open(url, method=method, headers=headers, **kwargs)

    def snapshot(self):
        with self.app.app_context():
            with self.app.extensions["db_engine"].connect() as connection:
                return {t.name: sorted(map(repr, connection.execute(select(t)).all())) for t in Base.metadata.sorted_tables}


@pytest.fixture
def world(app, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    monkeypatch.setattr("seqcarto_api.blueprints.analysis.enqueue_video_analysis", lambda *a, **k: None)
    monkeypatch.setattr("seqcarto_api.blueprints.analysis.publish", lambda *a, **k: None)

    class NoEvents:
        def listen(self):
            return iter(())

        def close(self):
            pass

    monkeypatch.setattr("seqcarto_api.blueprints.events.subscribe", NoEvents)
    return World(app, tmp_path)


def _bodies(ids, users):
    """A valid body per route that takes one."""
    expected = {"expected_revision_id": ids["revision_id"]}
    return {
        ("POST", "/api/auth/register"): {"email": "new@example.com", "password": "long enough"},
        ("POST", "/api/projects"): {"name": "Neu"},
        ("POST", "/api/auth/password"): {"current": PASSWORD, "new": "password456"},
        ("POST", "/api/admin/users"): {"email": "made@example.com", "password": "long enough"},
        ("PATCH", "/api/admin/users/<user_id>"): {"password": "password456"},
        ("PATCH", "/api/projects/<project_id>"): {"name": "Anders"},
        ("POST", "/api/projects/<project_id>/members"): {"email": "guest@example.com", "role": "reader"},
        ("PATCH", "/api/projects/<project_id>/members/<member_user_id>"): {"role": "editor"},
        ("POST", "/api/projects/<project_id>/sequences"): {"title": "Neu", "source_id": ids["source_id"]},
        ("POST", "/api/sources/<source_id>/analyze"): {},
        ("POST", "/api/sequences/<sequence_id>/clips/split"): {**expected, "at": 2500},
        ("POST", "/api/sequences/<sequence_id>/placements"): {**expected, "at": 0, "source_id": ids["source_id"]},
        ("POST", "/api/sequences/<sequence_id>/clips/join"): {**expected, "at": 5000},
        ("POST", "/api/sequences/<sequence_id>/range/paste"): {**expected, "at": 0, "ordinal": 0, "from": {
            "sequence_id": ids["sequence_id"], "revision_id": ids["revision_id"], "start": 0, "end": 5000, "tags": []}},
        ("POST", "/api/sequences/<sequence_id>/range/delete"): {**expected, "start": 0, "end": 5000, "tags": []},
        ("PATCH", "/api/sequences/<sequence_id>"): {"title": "Anders"},
        ("POST", "/api/sequences/<sequence_id>/tags"): {**expected, "at": 3000, "level": 1, "title": "Neu"},
        ("PATCH", "/api/sequences/<sequence_id>/tags/<tag_id>"): {**expected, "title": "Anders"},
        ("DELETE", "/api/sequences/<sequence_id>/tags/<tag_id>"): expected,
        ("POST", "/api/sequences/<sequence_id>/tags/from-suggestions"): {**expected, "analysis_run_id": ids["analysis_run_id"]},
        ("POST", "/api/sequences/<sequence_id>/revert"): {**expected, "revision_id": ids["revision_id"]},
        ("POST", "/api/sequences/<sequence_id>/styles"): {"name": "Neu", "target": "paragraph", "attributes": {}},
        ("PATCH", "/api/sequences/<sequence_id>/styles/<style_id>"): {"name": "Anders"},
        ("POST", "/api/sequences/<sequence_id>/features"): {"type": "clip_style", "start": 5000, "end": 10_000, "properties": {}},
        ("PATCH", "/api/sequences/<sequence_id>/features/<feature_id>"): {"properties": {"clipSize": 24}},
    }


# what can only be deleted unused or empty: the ids of such
DELETABLE = {("DELETE", "/api/sources/<source_id>"): "source_id", ("DELETE", "/api/projects/<project_id>"): "project_id"}


def _request(world, actor, method, rule, ids):
    url = rule
    name = DELETABLE.get((method, rule))
    if name and {"source_id": "unused_source_id", "project_id": "empty_project_id"}[name] in ids:
        ids = {**ids, name: ids[{"source_id": "unused_source_id", "project_id": "empty_project_id"}[name]]}
    for name, value in ids.items():
        url = url.replace(f"<{name}>", value)
    assert "<" not in url, f"no id for {rule}"
    if (method, rule) == ("POST", "/api/projects/<project_id>/sources"):
        import io

        return world.call(actor, method, url, data={"file": (io.BytesIO(b"x"), "neu.mp4")}, content_type="multipart/form-data")
    return world.call(actor, method, url, _bodies(ids, world.users).get((method, rule)))


def test_every_route_has_an_expectation(app):
    existing = {
        (method, rule.rule)
        for rule in app.url_map.iter_rules()
        if rule.endpoint != "static"
        for method in rule.methods - {"HEAD", "OPTIONS"}
    }
    assert existing == set(ROUTES)


@pytest.mark.parametrize("actor", ACTORS)
@pytest.mark.parametrize(("method", "rule"), [k for k, need in ROUTES.items() if need != PUBLIC], ids=lambda v: v)
def test_role(world, method, rule, actor):
    need = ROUTES[(method, rule)]
    before = world.snapshot()
    response = _request(world, actor, method, rule, world.mine)
    if actor == "anonymous":
        assert response.status_code == 401
    elif need == USER or (need == ADMIN and actor == "admin") or (actor in RANK and need in RANK and RANK[actor] >= RANK[need]):
        assert 200 <= response.status_code < 300, (response.status_code, response.get_data(as_text=True)[:300])
        return
    else:
        assert response.status_code == 403
    assert b"mine" not in response.data
    assert world.snapshot() == before


def test_public_routes_need_no_login(world):
    assert world.call("anonymous", "GET", "/api/healthz").status_code == 200
    register = {"email": "new@example.com", "password": "long enough"}
    assert world.call("anonymous", "POST", "/api/auth/register", register).status_code == 201
    assert world.call("anonymous", "POST", "/api/auth/login", register).status_code == 200


def test_lists_show_only_ones_own(world):
    assert [p["name"] for p in world.call("outsider", "GET", "/api/projects").get_json()] == ["theirs", "theirs, empty"]
    assert [p["name"] for p in world.call("reader", "GET", "/api/projects").get_json()] == ["mine", "mine, empty"]
    assert world.call("guest", "GET", "/api/projects").get_json() == []


@pytest.mark.parametrize("token", ["", "x", "Bearer", "a.b.c"])
def test_a_broken_token_is_no_login(world, token):
    response = world.client.get("/api/projects", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401


def test_unknown_ids_are_not_found_and_never_an_error(world):
    for method, rule in ROUTES:
        for bad in (str(uuid.uuid4()), "not-a-uuid"):
            ids = dict.fromkeys(world.mine, bad)
            if "<" in rule:
                actor = "admin" if ROUTES[(method, rule)] == ADMIN else "owner"
                assert _request(world, actor, method, rule, ids).status_code == 404, (method, rule, bad)


# ---- ids of another project inside one's own (the outsider owns "theirs") ----

SUB_RESOURCES = [(m, r) for (m, r) in ROUTES if r.count("<") == 2]


@pytest.mark.parametrize(("method", "rule"), SUB_RESOURCES, ids=lambda v: v)
def test_a_foreign_id_under_ones_own(world, method, rule):
    """/sequences/<mine>/tags/<theirs>: the second id has to belong to the first."""
    second = rule.split("<")[2].split(">")[0]
    before = world.snapshot()
    response = _request(world, "outsider", method, rule, {**world.theirs, second: world.mine[second]})
    assert response.status_code == 404
    assert world.snapshot() == before


@pytest.mark.parametrize(
    ("method", "rule", "field"),
    [
        ("POST", "/api/projects/<project_id>/sequences", "source_id"),
        ("POST", "/api/sequences/<sequence_id>/tags/from-suggestions", "analysis_run_id"),
        ("POST", "/api/sequences/<sequence_id>/revert", "revision_id"),
        ("POST", "/api/sequences/<sequence_id>/tags", "style_id"),
        ("PATCH", "/api/sequences/<sequence_id>/tags/<tag_id>", "style_id"),
        ("POST", "/api/sequences/<sequence_id>/features", "style_id"),
        ("PATCH", "/api/sequences/<sequence_id>/features/<feature_id>", "style_id"),
    ],
)
def test_a_foreign_id_in_the_body(world, method, rule, field):
    before = world.snapshot()
    url = rule
    for name, value in world.theirs.items():
        url = url.replace(f"<{name}>", value)
    body = {**_bodies(world.theirs, world.users)[(method, rule)], field: world.mine[field]}
    assert world.call("outsider", method, url, body).status_code == 404
    assert world.snapshot() == before


# ---- a project always has an owner ----


def test_the_last_owner_stays(world):
    url = f"/api/projects/{world.mine['project_id']}/members/{world.users['owner']}"
    before = world.snapshot()
    assert world.call("owner", "DELETE", url).status_code == 409
    assert world.call("owner", "PATCH", url, {"role": "reader"}).status_code == 409
    assert world.snapshot() == before
    # with a second owner both are fine
    second = f"/api/projects/{world.mine['project_id']}/members/{world.users['editor']}"
    assert world.call("owner", "PATCH", second, {"role": "owner"}).status_code == 200
    assert world.call("owner", "PATCH", url, {"role": "reader"}).status_code == 200


def test_a_removed_member_is_out_at_once(world):
    sequence = f"/api/sequences/{world.mine['sequence_id']}"
    assert world.call("reader", "GET", sequence).status_code == 200
    assert world.call("owner", "DELETE", f"/api/projects/{world.mine['project_id']}/members/{world.users['reader']}").status_code == 204
    assert world.call("reader", "GET", sequence).status_code == 403


# ---- live events ----


def test_events_reach_only_members(world, monkeypatch):
    """What is published about a project is delivered to its members and to
    nobody else; an event without a project to nobody."""
    import json

    from seqcarto_api import events

    class FakeRedis:
        sent = []

        def publish(self, channel, data):
            self.sent.append(data)

    monkeypatch.setattr(events, "_client", FakeRedis)
    events.publish("analysis_run", "updated", {"id": "run-mine"}, project_id=world.mine["project_id"])
    events.publish("analysis_run", "updated", {"id": "run-theirs"}, project_id=uuid.UUID(world.theirs["project_id"]))
    FakeRedis.sent.append(json.dumps({"entityType": "x", "event": "y", "payload": {"id": "run-nobody"}}))
    FakeRedis.sent.append("not json")

    class Recorded:
        def listen(self):
            yield {"type": "subscribe", "data": 1}
            for data in FakeRedis.sent:
                yield {"type": "message", "data": data.encode()}

        def close(self):
            pass

    monkeypatch.setattr("seqcarto_api.blueprints.events.subscribe", Recorded)
    seen = {a: world.call(a, "GET", "/api/events").get_data(as_text=True) for a in ("reader", "outsider", "guest")}
    assert "run-mine" in seen["reader"] and "run-theirs" not in seen["reader"]
    assert "run-theirs" in seen["outsider"] and "run-mine" not in seen["outsider"]
    assert all("run-" not in seen["guest"] and "run-nobody" not in text for text in seen.values())
