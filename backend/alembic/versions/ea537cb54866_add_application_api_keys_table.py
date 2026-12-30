
"""add application api keys table

Revision ID: ea537cb54866
Revises: c4e9b2a17f03
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "ea537cb54866"
down_revision: Union[str, Sequence[str], None] = "c4e9b2a17f03"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "application_api_keys",

        sa.Column(
            "id",
            sa.Integer(),
            primary_key=True,
            nullable=False
        ),

        sa.Column(
            "application_id",
            sa.Integer(),
            sa.ForeignKey("applications.id", ondelete="CASCADE"),
            nullable=False,
            unique=True
        ),

        sa.Column(
            "key_hash",
            sa.String(length=64),
            nullable=False,
            unique=True
        ),

        sa.Column(
            "is_active",
            sa.Boolean(),
            nullable=False,
            server_default=sa.true()
        ),

        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now()
        ),

        sa.Column(
            "revoked_at",
            sa.DateTime(timezone=True),
            nullable=True
        )
    )

    op.create_index(
        "ix_application_api_keys_application_id",
        "application_api_keys",
        ["application_id"],
        unique=True
    )


def downgrade() -> None:
    op.drop_index(
        "ix_application_api_keys_application_id",
        table_name="application_api_keys"
    )

    op.drop_table("application_api_keys")
