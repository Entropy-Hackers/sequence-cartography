"""add icon derivative kind

Revision ID: a1b2c3d4e5f6
Revises: 38798f42a65d
Create Date: 2026-11-17 00:00:00.000000

"""
from alembic import op

revision = 'a1b2c3d4e5f6'
down_revision = '38798f42a65d'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TYPE derivative_kind ADD VALUE IF NOT EXISTS 'icon'")


def downgrade() -> None:
    # Postgres has no DROP VALUE for enums -- removing one means rebuilding
    # the type: rename the old one aside, create the reduced type, swap the
    # column over, drop the old type. Only worth doing if some ICON rows
    # already exist and need remapping first; left as a manual step since
    # this migration's only job is additive.
    raise NotImplementedError(
        "downgrading past 'icon' requires rebuilding the derivative_kind enum "
        "type by hand (rename old type aside, create the reduced type, "
        "ALTER COLUMN ... TYPE, drop the old type) -- not automated here."
    )
