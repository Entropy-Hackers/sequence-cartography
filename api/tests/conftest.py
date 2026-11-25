"""The tests run against SQLite in memory, or, with
SEQCARTO_TEST_DATABASE_URL, against that PostgreSQL database -- which
they empty between tests. Its name must end in "_test"."""

import os

import pytest
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from seqcarto_api.app import create_app
from seqcarto_api.models import Base


def postgres_test_url() -> str | None:
    url = os.environ.get("SEQCARTO_TEST_DATABASE_URL")
    if url and not (make_url(url).database or "").endswith("_test"):
        # every table in it is about to be emptied
        raise pytest.UsageError("SEQCARTO_TEST_DATABASE_URL must name a database ending in _test")
    return url


@pytest.fixture(scope="session")
def _postgres_schema():
    url = postgres_test_url()
    if url:
        engine = create_engine(url)
        Base.metadata.drop_all(engine)
        Base.metadata.create_all(engine)
        engine.dispose()
    return url


def _empty(engine) -> None:
    names = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)
    with engine.begin() as connection:
        connection.exec_driver_sql(f"TRUNCATE {names} CASCADE")


@pytest.fixture
def database_url(_postgres_schema):
    if not _postgres_schema:
        yield "sqlite:///:memory:"
        return
    yield _postgres_schema
    engine = create_engine(_postgres_schema)
    _empty(engine)
    engine.dispose()


@pytest.fixture
def session(database_url):
    engine = create_engine(database_url)
    Base.metadata.create_all(engine)
    with Session(engine) as s:
        yield s
    engine.dispose()


@pytest.fixture
def app(database_url):
    # A fresh in-memory SQLite database per app, created directly via
    # create_app's own engine (not the `session` fixture's) so route
    # tests exercise the exact same per-request session plumbing
    # (database.get_session/flask.g) production uses.
    flask_app = create_app(database_url=database_url)
    flask_app.config.update(TESTING=True, JWT_SECRET_KEY="test-secret-at-least-32-bytes-long")
    with flask_app.app_context():
        Base.metadata.create_all(flask_app.extensions["db_engine"])
    yield flask_app
    flask_app.extensions["db_engine"].dispose()


@pytest.fixture(autouse=True)
def queue(monkeypatch):
    """What documents would have handed to the worker: ("clip_render", run
    id) and ("video_analysis", run id); no broker in tests."""
    from seqcarto_api.blueprints import sequences

    sent = []
    monkeypatch.setattr(sequences, "enqueue_clip_render", lambda run: sent.append(("clip_render", run)))
    monkeypatch.setattr(sequences, "enqueue_video_analysis", lambda source, run: sent.append(("video_analysis", run)))
    monkeypatch.setattr(sequences, "publish", lambda *a, **k: None)
    return sent


@pytest.fixture
def client(app):
    return app.test_client()


def register_and_login(client, email="a@example.com", password="password123"):
    client.post("/api/auth/register", json={"email": email, "password": password})
    resp = client.post("/api/auth/login", json={"email": email, "password": password})
    return resp.get_json()["access_token"], resp.get_json()["user"]["id"]


def auth_headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def create_analysis_run_with_suggestions(app, source_id: str, positions: list[int]) -> str:
    """Stands in for what the (not run in these tests) Celery worker
    would normally write: an AnalysisRun plus its cut_candidate rows."""
    import uuid

    from seqcarto_api.models import AnalysisRun, AnalysisStatus, Suggestion

    with app.app_context():
        session = app.extensions["db_sessionmaker"]()
        run = AnalysisRun(source_id=uuid.UUID(source_id), kind="video_analysis", status=AnalysisStatus.READY, progress=1.0)
        session.add(run)
        session.flush()
        for position in positions:
            session.add(Suggestion(analysis_run_id=run.id, kind="cut_candidate", position=position))
        session.commit()
        run_id = str(run.id)
        session.close()
    return run_id


def mark_source_ready(app, source_id: str, length: int) -> None:
    """Sets a source's status/length directly, standing in for what the
    (not run in these tests) video-analysis task would normally do."""
    import uuid

    from seqcarto_api.models import SourceAsset, SourceStatus

    with app.app_context():
        session = app.extensions["db_sessionmaker"]()
        source = session.get(SourceAsset, uuid.UUID(source_id))
        source.status = SourceStatus.READY
        source.length = length
        session.commit()
        session.close()


def add_derivative(app, source_id: str, kind, storage_key: str = "icon.png", extra: dict | None = None) -> str:
    """Stands in for what the (not run in these tests) video-analysis task
    would normally write: one SourceDerivative row of the given kind."""
    import uuid

    from seqcarto_api.models import SourceDerivative

    with app.app_context():
        session = app.extensions["db_sessionmaker"]()
        derivative = SourceDerivative(
            source_id=uuid.UUID(source_id), kind=kind, storage_key=storage_key, extra=extra or {}
        )
        session.add(derivative)
        session.commit()
        derivative_id = str(derivative.id)
        session.close()
    return derivative_id
