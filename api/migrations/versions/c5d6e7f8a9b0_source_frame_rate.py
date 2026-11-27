"""A film's frame rate: the editor steps it frame by frame

Revision ID: c5d6e7f8a9b0
Revises: b4c5d6e7f8a9
Create Date: 2026-11-27 09:00:00.000000

Measured by the analysis; films analysed before are measured by
`python -m seqcarto_video.frame_rates` in the worker container.
"""
from alembic import op
import sqlalchemy as sa

revision = 'c5d6e7f8a9b0'
down_revision = 'b4c5d6e7f8a9'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('source_assets', sa.Column('frame_rate', sa.Float(), nullable=True))


def downgrade() -> None:
    op.drop_column('source_assets', 'frame_rate')
