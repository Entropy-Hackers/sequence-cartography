"""The workshop is gone: headings are set in documents

Revision ID: b4c5d6e7f8a9
Revises: a3b4c5d6e7f8
Create Date: 2026-11-26 12:00:00.000000

docs/konzept-sequenzarten.md, stage 6. The headings set by hand on the
workshop page now live in documents like a film's; the table was empty
when it went (26.11.2026).
"""
from alembic import op
import sqlalchemy as sa

revision = 'b4c5d6e7f8a9'
down_revision = 'a3b4c5d6e7f8'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_table('workshop_forms')


def downgrade() -> None:
    op.create_table(
        'workshop_forms',
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('work', sa.String(length=64), nullable=False),
        sa.Column('form', sa.JSON(), nullable=False),
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', 'work', name='uq_workshop_form'),
    )
