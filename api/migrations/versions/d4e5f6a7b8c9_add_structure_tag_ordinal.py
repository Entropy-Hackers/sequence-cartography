"""add ordinal to structure_tags (several tags at one position)

Revision ID: d4e5f6a7b8c9
Revises: c3d4e5f6a7b8
Create Date: 2026-11-19 10:00:00.000000

"""
from alembic import op
import sqlalchemy as sa

revision = 'd4e5f6a7b8c9'
down_revision = 'c3d4e5f6a7b8'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('structure_tags', sa.Column('ordinal', sa.Integer(), nullable=False, server_default='0'))


def downgrade() -> None:
    op.drop_column('structure_tags', 'ordinal')
