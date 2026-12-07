from __future__ import annotations

import os

import click
from datetime import timedelta

from flask import Flask

from .blueprints.admin import bp as admin_bp
from .blueprints.analysis import bp as analysis_bp
from .blueprints.auth import bp as auth_bp
from .blueprints.events import bp as events_bp
from .blueprints.kinds import bp as kinds_bp
from .blueprints.projects import bp as projects_bp
from .blueprints.sequences import bp as sequences_bp
from .blueprints.sources import bp as sources_bp
from .blueprints.usage import bp as usage_bp
from .database import init_engine
from .extensions import jwt


def create_app(database_url: str | None = None) -> Flask:
    app = Flask(__name__)
    app.config["JWT_SECRET_KEY"] = os.environ.get("JWT_SECRET_KEY", "dev-secret-change-me")
    # "query_string" in addition to the default "headers": EventSource
    # (used for GET /events) cannot set an Authorization header.
    app.config["JWT_TOKEN_LOCATION"] = ["headers", "query_string"]
    app.config["JWT_QUERY_STRING_NAME"] = "token"
    # flask-jwt-extended's own default is 15 minutes, which silently logs
    # a user out mid-session with no refresh flow in place -- there's no
    # real security boundary this project needs that 15 minutes buys us.
    app.config["JWT_ACCESS_TOKEN_EXPIRES"] = timedelta(days=30)
    app.config["JSON_SORT_KEYS"] = False
    app.config["MAX_CONTENT_LENGTH"] = int(os.environ.get("SEQCARTO_MAX_UPLOAD_BYTES", 2 * 1024 * 1024 * 1024))

    jwt.init_app(app)
    init_engine(app, database_url or os.environ["DATABASE_URL"])

    app.register_blueprint(auth_bp)
    app.register_blueprint(projects_bp)
    app.register_blueprint(kinds_bp)
    app.register_blueprint(sources_bp)
    app.register_blueprint(analysis_bp)
    app.register_blueprint(sequences_bp)
    app.register_blueprint(events_bp)
    app.register_blueprint(usage_bp)
    app.register_blueprint(admin_bp)

    @app.cli.command("make-admin")
    @click.argument("email")
    def make_admin(email: str) -> None:
        """Makes an existing account an administrator (the first one)."""
        from sqlalchemy import select

        from .models import User

        with app.extensions["db_sessionmaker"]() as session:  # closed also when there is no such account
            user = session.scalar(select(User).where(User.email == email.strip().lower()))
            if user is None:
                raise click.ClickException(f"no account {email}")
            user.is_admin = True
            session.commit()
            click.echo(f"{user.email} is an administrator")

    @app.get("/api/healthz")
    def healthz():
        return {"status": "ok"}

    return app
