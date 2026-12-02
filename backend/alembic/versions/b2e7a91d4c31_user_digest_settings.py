"""Add per-user digest preference columns (digest_channels, digest_min_score, digest_language).

Revision ID: b2e7a91d4c31
Revises: a1d6f89c3b20
Create Date: 2026-11-29 20:25:00.000000
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "b2e7a91d4c31"
down_revision: Union[str, Sequence[str], None] = "a1d6f89c3b20"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _existing_columns(table_name: str) -> set[str]:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if table_name not in insp.get_table_names():
        return set()
    return {col["name"] for col in insp.get_columns(table_name)}


def upgrade() -> None:
    cols = _existing_columns("users")
    if cols:
        if "digest_channels" not in cols:
            op.add_column(
                "users",
                sa.Column("digest_channels", sa.String(), nullable=False, server_default="in_app,email,telegram"),
            )
        if "digest_min_score" not in cols:
            op.add_column(
                "users",
                sa.Column("digest_min_score", sa.Float(), nullable=False, server_default="55.0"),
            )
        if "digest_language" not in cols:
            op.add_column(
                "users",
                sa.Column("digest_language", sa.String(), nullable=False, server_default="en"),
            )


def downgrade() -> None:
    cols = _existing_columns("users")
    to_drop = [col_name for col_name in ("digest_language", "digest_min_score", "digest_channels") if col_name in cols]
    if to_drop:
        with op.batch_alter_table("users", schema=None) as batch_op:
            for col_name in to_drop:
                batch_op.drop_column(col_name)
