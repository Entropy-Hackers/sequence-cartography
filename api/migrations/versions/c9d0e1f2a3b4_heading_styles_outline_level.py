"""Heading styles carry their outline level

The paragraph styles H1..H4 seeded on every sequence now say which
outline level (Gliederungsebene) their paragraphs open -- the outline,
table of contents and roll are built from it. Sequences created before
get the same values on their own H1..H4 paragraph styles, unless a level
was set there already. Data only; no schema change.

Revision ID: c9d0e1f2a3b4
Revises: b8c9d0e1f2a3
Create Date: 2026-11-21 20:00:00.000000

"""
import json

from alembic import op
import sqlalchemy as sa

revision = 'c9d0e1f2a3b4'
down_revision = 'b8c9d0e1f2a3'
branch_labels = None
depends_on = None

LEVELS = {'H1': 1, 'H2': 2, 'H3': 3, 'H4': 4}

styles = sa.table(
    'paragraph_styles',
    sa.column('id', sa.Uuid()),
    sa.column('target', sa.String()),
    sa.column('name', sa.String()),
    sa.column('attributes', sa.JSON()),
)


def _rewrite(change) -> None:
    bind = op.get_bind()
    rows = bind.execute(
        sa.select(styles.c.id, styles.c.name, styles.c.attributes).where(
            styles.c.target == 'paragraph', styles.c.name.in_(list(LEVELS))
        )
    ).all()
    for row in rows:
        attributes = row.attributes if isinstance(row.attributes, dict) else json.loads(row.attributes or '{}')
        updated = change(dict(attributes), LEVELS[row.name])
        if updated is not None:
            bind.execute(sa.update(styles).where(styles.c.id == row.id).values(attributes=updated))


def upgrade() -> None:
    def add(attributes, level):
        if 'outlineLevel' in attributes:
            return None
        attributes['outlineLevel'] = level
        return attributes

    _rewrite(add)


def downgrade() -> None:
    def remove(attributes, level):
        if attributes.get('outlineLevel') != level:
            return None
        attributes.pop('outlineLevel')
        return attributes

    _rewrite(remove)
