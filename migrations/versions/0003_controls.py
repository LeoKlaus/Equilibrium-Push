"""controls

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-17
"""
import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "controls",
        sa.Column("hub_key_hash", sa.String(), primary_key=True),
        sa.Column("device_id", sa.String(), primary_key=True),
        sa.Column("token", sa.String(), primary_key=True),
        sa.ForeignKeyConstraint(
            ["hub_key_hash", "device_id"],
            ["devices.hub_key_hash", "devices.device_id"],
            ondelete="CASCADE",
        ),
    )


def downgrade() -> None:
    op.drop_table("controls")
