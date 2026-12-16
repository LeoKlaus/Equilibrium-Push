"""hub touched_at

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-16
"""
import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("hubs") as batch:
        batch.add_column(sa.Column("touched_at", sa.DateTime(), nullable=False, server_default=sa.func.now()))


def downgrade() -> None:
    with op.batch_alter_table("hubs") as batch:
        batch.drop_column("touched_at")
