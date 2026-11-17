"""add paragraph_styles, and style_id on structure_tags/features

Revision ID: c3d4e5f6a7b8
Revises: b2c3d4e5f6a7
Create Date: 2026-11-17 12:00:00.000000

"""
from alembic import op
import sqlalchemy as sa

revision = 'c3d4e5f6a7b8'
down_revision = 'b2c3d4e5f6a7'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'paragraph_styles',
        sa.Column('sequence_id', sa.Uuid(), nullable=False),
        sa.Column('target', sa.String(length=16), nullable=False),
        sa.Column('name', sa.String(length=255), nullable=False),
        sa.Column('attributes', sa.JSON(), nullable=False, server_default='{}'),
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['sequence_id'], ['sequences.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.add_column('structure_tags', sa.Column('style_id', sa.Uuid(), nullable=True))
    op.create_foreign_key(
        'fk_structure_tags_style_id', 'structure_tags', 'paragraph_styles', ['style_id'], ['id'], ondelete='SET NULL'
    )
    op.add_column('features', sa.Column('style_id', sa.Uuid(), nullable=True))
    op.create_foreign_key(
        'fk_features_style_id', 'features', 'paragraph_styles', ['style_id'], ['id'], ondelete='SET NULL'
    )


def downgrade() -> None:
    op.drop_constraint('fk_features_style_id', 'features', type_='foreignkey')
    op.drop_column('features', 'style_id')
    op.drop_constraint('fk_structure_tags_style_id', 'structure_tags', type_='foreignkey')
    op.drop_column('structure_tags', 'style_id')
    op.drop_table('paragraph_styles')
