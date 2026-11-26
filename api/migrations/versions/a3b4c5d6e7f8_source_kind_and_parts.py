"""Raw sequences: their kind, parts, and where clip pictures may be divided

Revision ID: a3b4c5d6e7f8
Revises: f2a3b4c5d6e7
Create Date: 2026-11-26 11:00:00.000000

docs/konzept-sequenzarten.md, stage 1. Every raw sequence so far is a film
of one file: it gets the kind "movie" and one part, its file. Its clip
pictures (OM images) get `breaks`, the x of the places between their
keyframe columns (500 px each, workers/video omimage.py), where a line may
divide them -- what the editor so far counted from the keyframes itself.
"""
import json
import uuid

from alembic import op
import sqlalchemy as sa

revision = 'a3b4c5d6e7f8'
down_revision = 'f2a3b4c5d6e7'
branch_labels = None
depends_on = None

COLUMN = 500


def upgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE source_profile ADD VALUE IF NOT EXISTS 'audio'")
        op.execute("ALTER TYPE source_profile ADD VALUE IF NOT EXISTS 'data'")
    op.add_column('source_assets', sa.Column('kind', sa.String(length=32), server_default='movie', nullable=False))
    op.create_table(
        'source_parts',
        sa.Column('source_id', sa.Uuid(), nullable=False),
        sa.Column('ordinal', sa.Integer(), nullable=False),
        sa.Column('title', sa.String(length=255), nullable=False),
        sa.Column('original_filename', sa.String(length=512), nullable=False),
        sa.Column('storage_key', sa.String(length=1024), nullable=False),
        sa.Column('start', sa.BigInteger(), nullable=False),
        sa.Column('end', sa.BigInteger(), nullable=False),
        sa.Column('checksum', sa.String(length=128), nullable=True),
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['source_id'], ['source_assets.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('source_id', 'ordinal', name='uq_source_part'),
    )
    connection = op.get_bind()
    sources = connection.execute(sa.text("SELECT id, original_filename, storage_key, length, checksum FROM source_assets")).all()
    for source_id, filename, key, length, checksum in sources:
        connection.execute(
            sa.text("INSERT INTO source_parts (id, source_id, ordinal, title, original_filename, storage_key, start, \"end\", checksum) "
                    "VALUES (:id, :s, 0, '', :f, :k, 0, :e, :c)"),
            {"id": str(uuid.uuid4()), "s": source_id, "f": filename, "k": key, "e": length or 0, "c": checksum},
        )
    tiles = connection.execute(sa.text("SELECT id, extra FROM source_derivatives WHERE kind = 'om_tile'")).all()
    for tile_id, extra in tiles:
        extra = extra if isinstance(extra, dict) else json.loads(extra or "{}")
        if "breaks" not in extra:
            columns = max(1, len(extra.get("keyframes_ms") or []))
            extra = {**extra, "breaks": [i * COLUMN for i in range(columns + 1)]}
            connection.execute(sa.text("UPDATE source_derivatives SET extra = :e WHERE id = :id"), {"e": json.dumps(extra), "id": tile_id})


def downgrade() -> None:
    connection = op.get_bind()
    tiles = connection.execute(sa.text("SELECT id, extra FROM source_derivatives WHERE kind = 'om_tile'")).all()
    for tile_id, extra in tiles:
        extra = extra if isinstance(extra, dict) else json.loads(extra or "{}")
        if "breaks" in extra:
            extra = {k: v for k, v in extra.items() if k != "breaks"}
            connection.execute(sa.text("UPDATE source_derivatives SET extra = :e WHERE id = :id"), {"e": json.dumps(extra), "id": tile_id})
    op.drop_table('source_parts')
    op.drop_column('source_assets', 'kind')
    # PostgreSQL cannot take values out of an enum type: 'audio' and 'data' stay, unused
