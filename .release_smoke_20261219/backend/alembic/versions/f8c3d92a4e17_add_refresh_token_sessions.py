"""add_refresh_token_sessions

Revision ID: f8c3d92a4e17
Revises: e7f4a21c9b83
Create Date: 2026-11-29 17:30:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


revision: str = "f8c3d92a4e17"
down_revision: Union[str, Sequence[str], None] = "e7f4a21c9b83"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _has_table(inspector: sa.Inspector, table_name: str) -> bool:
    return table_name in inspector.get_table_names()


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if not _has_table(inspector, "refresh_token_sessions"):
        op.create_table(
            "refresh_token_sessions",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("token_jti", sa.String(length=64), nullable=False),
            sa.Column("family_id", sa.String(length=64), nullable=False),
            sa.Column("expires_at", sa.DateTime(), nullable=False),
            sa.Column("revoked_at", sa.DateTime(), nullable=True),
            sa.Column("replaced_by_jti", sa.String(length=64), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_refresh_token_sessions_user_id", "refresh_token_sessions", ["user_id"])
        op.create_index("ix_refresh_token_sessions_token_jti", "refresh_token_sessions", ["token_jti"], unique=True)
        op.create_index("ix_refresh_token_sessions_family_id", "refresh_token_sessions", ["family_id"])
        op.create_index("ix_refresh_token_sessions_expires_at", "refresh_token_sessions", ["expires_at"])
        op.create_index("ix_refresh_token_sessions_revoked_at", "refresh_token_sessions", ["revoked_at"])
        op.create_index("ix_refresh_sessions_user_family", "refresh_token_sessions", ["user_id", "family_id"])


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if _has_table(inspector, "refresh_token_sessions"):
        op.drop_table("refresh_token_sessions")
