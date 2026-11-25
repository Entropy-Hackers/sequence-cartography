"""Clips belong to the document: placements carry their cuts

Where a film is cut into clips was kept on the raw sequence (its OM tiles),
so cutting a clip in one document changed every other one showing the same
film. Every placement -- of every revision -- gets the boundaries its
document shows today: the starts of the raw sequence's clips inside it.

Revision ID: d0e1f2a3b4c5
Revises: c9d0e1f2a3b4
Create Date: 2026-11-24 18:30:00.000000

"""
import json
from collections import defaultdict

from alembic import op
import sqlalchemy as sa

revision = 'd0e1f2a3b4c5'
down_revision = 'c9d0e1f2a3b4'
branch_labels = None
depends_on = None

placements = sa.table(
    'placements',
    sa.column('id', sa.Uuid()),
    sa.column('source_id', sa.Uuid()),
    sa.column('source_start', sa.Integer()),
    sa.column('source_end', sa.Integer()),
    sa.column('cuts', sa.JSON()),
)
derivatives = sa.table(
    'source_derivatives',
    sa.column('source_id', sa.Uuid()),
    sa.column('kind', sa.String()),
    sa.column('extra', sa.JSON()),
)


def upgrade() -> None:
    op.add_column('placements', sa.Column('cuts', sa.JSON(), nullable=False, server_default='[]'))

    bind = op.get_bind()
    starts = defaultdict(set)
    kind = sa.cast(derivatives.c.kind, sa.String())
    for source_id, extra in bind.execute(sa.select(derivatives.c.source_id, derivatives.c.extra).where(kind == 'om_tile')):
        extra = extra if isinstance(extra, dict) else json.loads(extra)
        if isinstance(extra.get('start_ms'), int):
            starts[source_id].add(extra['start_ms'])
    ranges = bind.execute(sa.select(placements.c.source_id, placements.c.source_start, placements.c.source_end).distinct()).all()
    for source_id, start, end in ranges:
        cuts = sorted(c for c in starts[source_id] if start < c < end)
        if cuts:
            bind.execute(
                sa.update(placements)
                .where(placements.c.source_id == source_id, placements.c.source_start == start, placements.c.source_end == end)
                .values(cuts=cuts)
            )


def downgrade() -> None:
    op.drop_column('placements', 'cuts')
