"""The migrations on a real PostgreSQL: from nothing to the models, one
step back and forth, and the data migrations with prepared rows. Needs
SEQCARTO_TEST_DATABASE_URL; uses a database of its own next to it."""

import json
import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from seqcarto_api.models import Base

from .conftest import postgres_test_url

API = Path(__file__).resolve().parents[1]

pytestmark = pytest.mark.skipif(not postgres_test_url(), reason="needs SEQCARTO_TEST_DATABASE_URL")


@pytest.fixture
def migrated(monkeypatch):
    """(alembic config, engine) on an empty database."""
    base = make_url(postgres_test_url())
    url = base.set(database="seqcarto_migrations_test")
    admin = create_engine(base, isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(text("DROP DATABASE IF EXISTS seqcarto_migrations_test WITH (FORCE)"))
        connection.execute(text("CREATE DATABASE seqcarto_migrations_test"))
    monkeypatch.setenv("DATABASE_URL", url.render_as_string(hide_password=False))
    config = Config(str(API / "alembic.ini"))
    config.set_main_option("script_location", str(API / "migrations"))
    # fileConfig would switch off the loggers of everything else
    config.config_file_name = None
    engine = create_engine(url)
    yield config, engine
    engine.dispose()
    with admin.connect() as connection:
        connection.execute(text("DROP DATABASE seqcarto_migrations_test WITH (FORCE)"))
    admin.dispose()


def test_one_head(migrated):
    config, _ = migrated
    assert len(ScriptDirectory.from_config(config).get_heads()) == 1


def test_from_nothing_to_the_models(migrated):
    """A new table or column in the models without a migration shows here."""
    config, engine = migrated
    command.upgrade(config, "head")
    with engine.connect() as connection:
        context = MigrationContext.configure(connection, opts={"compare_type": True})
        assert compare_metadata(context, Base.metadata) == []


def test_one_step_back_and_forth(migrated):
    config, engine = migrated
    command.upgrade(config, "head")
    command.downgrade(config, "-1")
    command.upgrade(config, "head")
    with engine.connect() as connection:
        assert compare_metadata(MigrationContext.configure(connection), Base.metadata) == []


def _a_sequence(connection) -> str:
    project, sequence = str(uuid.uuid4()), str(uuid.uuid4())
    connection.execute(text("INSERT INTO projects (id, name, archived) VALUES (:id, 'p', false)"), {"id": project})
    connection.execute(
        text("INSERT INTO sequences (id, project_id, title, profile, hierarchy_profile) VALUES (:id, :p, 's', 'video', '{}')"),
        {"id": sequence, "p": project},
    )
    return sequence


def test_heading_styles_get_their_level(migrated):
    """c9d0e1f2a3b4: H1..H4 get their level, a level set by hand stays, other
    styles and character styles are left alone; and back."""
    config, engine = migrated
    command.upgrade(config, "b8c9d0e1f2a3")
    rows = {
        ("paragraph", "H1"): {"spaceBefore": 18}, ("paragraph", "H4"): {}, ("paragraph", "H2"): {"outlineLevel": 7},
        ("paragraph", "Text"): {"spaceAfter": 15}, ("character", "H1"): {"size": 26},
    }
    with engine.begin() as connection:
        sequence = _a_sequence(connection)
        for (target, name), attributes in rows.items():
            connection.execute(
                text("INSERT INTO paragraph_styles (id, sequence_id, target, name, attributes) VALUES (:id, :s, :t, :n, :a)"),
                {"id": str(uuid.uuid4()), "s": sequence, "t": target, "n": name, "a": json.dumps(attributes)},
            )

    def stored():
        with engine.connect() as connection:
            return {(t, n): a for t, n, a in connection.execute(text("SELECT target, name, attributes FROM paragraph_styles"))}

    command.upgrade(config, "c9d0e1f2a3b4")
    assert stored() == {
        **rows,
        ("paragraph", "H1"): {"spaceBefore": 18, "outlineLevel": 1},
        ("paragraph", "H4"): {"outlineLevel": 4},
    }
    command.downgrade(config, "b8c9d0e1f2a3")
    assert stored() == rows


def test_placements_get_the_cuts_their_document_shows(migrated):
    """d0e1f2a3b4c5: every revision's placements, only boundaries inside
    them, only of their own raw sequence."""
    config, engine = migrated
    command.upgrade(config, "c9d0e1f2a3b4")
    new = lambda: str(uuid.uuid4())  # noqa: E731
    with engine.begin() as connection:
        def run(sql, **values):
            connection.execute(text(sql), values)

        sequence, revisions, sources = _a_sequence(connection), [new(), new()], [new(), new()]
        project = connection.execute(text("SELECT project_id FROM sequences")).scalar()
        for r in revisions:
            run("INSERT INTO sequence_revisions (id, sequence_id) VALUES (:id, :s)", id=r, s=sequence)
        for s, starts in zip(sources, ([0, 4000, 7000, 10_000], [0, 500])):
            run("INSERT INTO source_assets (id, project_id, profile, status, original_filename, storage_key) VALUES (:id, :p, 'video', 'ready', 'f', 'k')", id=s, p=project)
            for a, b in zip(starts, [*starts[1:], 20_000]):
                run("INSERT INTO source_derivatives (id, source_id, kind, storage_key, extra) VALUES (:id, :s, 'om_tile', 'k', :e)", id=new(), s=s, e=json.dumps({"start_ms": a, "end_ms": b}))
            run("INSERT INTO source_derivatives (id, source_id, kind, storage_key, extra) VALUES (:id, :s, 'stripe_tile', 'k', :e)", id=new(), s=s, e=json.dumps({"start_ms": 1234}))
        for r, index, s, a, b in ((revisions[0], 0, sources[0], 0, 20_000), (revisions[1], 0, sources[0], 4000, 9000), (revisions[1], 1, sources[1], 0, 400), (revisions[1], 2, sources[0], 0, 20_000)):
            run("INSERT INTO placements (id, revision_id, order_index, source_id, source_start, source_end) VALUES (:id, :r, :i, :s, :a, :b)", id=new(), r=r, i=index, s=s, a=a, b=b)

    command.upgrade(config, "d0e1f2a3b4c5")
    with engine.connect() as connection:
        rows = connection.execute(text("SELECT revision_id::text, order_index, cuts FROM placements")).all()
    assert {(revisions.index(r), i): c for r, i, c in rows} == {
        (0, 0): [4000, 7000, 10_000], (1, 0): [7000], (1, 1): [], (1, 2): [4000, 7000, 10_000],
    }
    command.downgrade(config, "c9d0e1f2a3b4")
