"""hubs, devices and activities

Revision ID: 0001
Revises:
Create Date: 2026-12-16
"""
import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "hubs",
        sa.Column("key_hash", sa.String(), primary_key=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_table(
        "devices",
        sa.Column("hub_key_hash", sa.String(), sa.ForeignKey("hubs.key_hash", ondelete="CASCADE"), primary_key=True),
        sa.Column("device_id", sa.String(), primary_key=True),
        sa.Column("environment", sa.String(), nullable=False),
        sa.Column("push_to_start_token", sa.String(), nullable=True),
        sa.Column("widget_token", sa.String(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_table(
        "activities",
        sa.Column("hub_key_hash", sa.String(), primary_key=True),
        sa.Column("device_id", sa.String(), primary_key=True),
        sa.Column("activity_id", sa.String(), primary_key=True),
        sa.Column("token", sa.String(), nullable=False),
        sa.Column("scene_id", sa.Integer(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["hub_key_hash", "device_id"],
            ["devices.hub_key_hash", "devices.device_id"],
            ondelete="CASCADE",
        ),
    )


def downgrade() -> None:
    op.drop_table("activities")
    op.drop_table("devices")
    op.drop_table("hubs")
