"""Per-request SQLAlchemy session, stashed on flask.g and torn down
after every request -- deliberately not a module-level global session
(that would break under testing with more than one app/engine in the
same process, and under multiple gunicorn workers)."""

from __future__ import annotations

from flask import Flask, current_app, g
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker


def init_engine(app: Flask, database_url: str) -> None:
    engine = create_engine(database_url, pool_pre_ping=True)
    app.extensions["db_engine"] = engine
    app.extensions["db_sessionmaker"] = sessionmaker(bind=engine, expire_on_commit=False)
    app.teardown_appcontext(_close_session)


def get_engine() -> Engine:
    return current_app.extensions["db_engine"]


def get_session() -> Session:
    if "db_session" not in g:
        factory = current_app.extensions["db_sessionmaker"]
        g.db_session = factory()
    return g.db_session


def _close_session(exception: BaseException | None) -> None:
    session = g.pop("db_session", None)
    if session is not None:
        if exception is not None:
            session.rollback()
        session.close()
