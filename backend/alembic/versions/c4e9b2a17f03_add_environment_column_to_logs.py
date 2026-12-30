"""add environment column to logs table

Revision ID: c4e9b2a17f03
Revises: 365122b570a9
Create Date: 2026-12-21 16:15:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "c4e9b2a17f03"
down_revision: Union[str, Sequence[str], None] = "365122b570a9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add backward-compatible environment column defaulting existing rows to 'unknown'."""
    op.add_column(
        "logs",
        sa.Column(
            "environment",
            sa.String(length=20),
            nullable=False,
            server_default="unknown",
        ),
    )
    op.create_index(
        op.f("ix_logs_environment"),
        "logs",
        ["environment"],
        unique=False,
    )
    op.create_check_constraint(
        "ck_logs_environment",
        "logs",
        "environment IN ('production', 'development', 'testing', 'unknown')",
    )


def downgrade() -> None:
    """Remove environment column without deleting any log records."""
    op.drop_constraint("ck_logs_environment", "logs", type_="check")
    op.drop_index(op.f("ix_logs_environment"), table_name="logs")
    op.drop_column("logs", "environment")
