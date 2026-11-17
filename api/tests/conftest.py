import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from seqcarto_api.app import create_app
from seqcarto_api.models import Base


@pytest.fixture
def session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as s:
        yield s


@pytest.fixture
def app():
    # A fresh in-memory SQLite database per app, created directly via
    # create_app's own engine (not the `session` fixture's) so route
    # tests exercise the exact same per-request session plumbing
    # (database.get_session/flask.g) production uses.
    flask_app = create_app(database_url="sqlite:///:memory:")
    flask_app.config.update(TESTING=True, JWT_SECRET_KEY="test-secret-at-least-32-bytes-long")
    with flask_app.app_context():
        Base.metadata.create_all(flask_app.extensions["db_engine"])
    yield flask_app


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
