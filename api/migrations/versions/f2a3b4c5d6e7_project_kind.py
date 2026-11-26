"""Projects: what kind of sequences they hold

Revision ID: f2a3b4c5d6e7
Revises: e1f2a3b4c5d6
Create Date: 2026-11-25 23:00:00.000000

"""
from alembic import op
import sqlalchemy as sa

revision = 'f2a3b4c5d6e7'
down_revision = 'e1f2a3b4c5d6'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # every project so far holds films
    op.add_column('projects', sa.Column('kind', sa.String(length=32), server_default='movie', nullable=False))


def downgrade() -> None:
    op.drop_column('projects', 'kind')
