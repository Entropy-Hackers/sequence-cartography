"""structure_tags.title: unlimited text (paragraph text, was VARCHAR(255))

Revision ID: f6a7b8c9d0e1
Revises: e5f6a7b8c9d0
Create Date: 2026-11-20 16:00:00.000000

"""
from alembic import op
import sqlalchemy as sa

revision = 'f6a7b8c9d0e1'
down_revision = 'e5f6a7b8c9d0'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column('structure_tags', 'title', type_=sa.Text(), existing_type=sa.String(255), existing_nullable=False)


def downgrade() -> None:
    op.alter_column('structure_tags', 'title', type_=sa.String(255), existing_type=sa.Text(), existing_nullable=False)
