"""structure_tags.runs: formatting of parts of a paragraph's text

A list of {"start", "end", "style"}: character ranges [start, end) of the
title with their own text attributes on top of the paragraph's text
formatting -- formatting only the selected characters.

Revision ID: b8c9d0e1f2a3
Revises: a7b8c9d0e1f2
Create Date: 2026-11-20 21:45:00.000000

"""
from alembic import op
import sqlalchemy as sa

revision = 'b8c9d0e1f2a3'
down_revision = 'a7b8c9d0e1f2'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('structure_tags', sa.Column('runs', sa.JSON(), nullable=False, server_default='[]'))


def downgrade() -> None:
    op.drop_column('structure_tags', 'runs')
