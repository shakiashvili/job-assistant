"""Sync schema drift: mismatch_gap_summary, users NOT NULL defaults, and missing composite index.

Revision ID: c3f8b12e5d40
Revises: b2e7a91d4c31
Create Date: 2026-12-02 12:55:00.000000
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "c3f8b12e5d40"
down_revision: Union[str, Sequence[str], None] = "b2e7a91d4c31"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _has_table(inspector: sa.Inspector, table_name: str) -> bool:
    return table_name in inspector.get_table_names()


def _has_column(inspector: sa.Inspector, table_name: str, col_name: str) -> bool:
    if not _has_table(inspector, table_name):
        return False
    return any(c["name"] == col_name for c in inspector.get_columns(table_name))


def _has_index(inspector: sa.Inspector, table_name: str, index_name: str) -> bool:
    if not _has_table(inspector, table_name):
        return False
    return any(ix["name"] == index_name for ix in inspector.get_indexes(table_name))


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    # 1. Missing UserJobMatch.mismatch_gap_summary column (critical for PostgreSQL parity)
    if _has_table(inspector, "user_job_matches") and not _has_column(
        inspector, "user_job_matches", "mismatch_gap_summary"
    ):
        op.add_column("user_job_matches", sa.Column("mismatch_gap_summary", sa.Text(), nullable=True))

    # 2. Align users.telegram_min_score & users.preferred_language NOT NULL constraints with models.py
    if _has_table(inspector, "users"):
        if _has_column(inspector, "users", "telegram_min_score"):
            op.execute(sa.text("UPDATE users SET telegram_min_score = 80 WHERE telegram_min_score IS NULL"))
        if _has_column(inspector, "users", "preferred_language"):
            op.execute(sa.text("UPDATE users SET preferred_language = 'en' WHERE preferred_language IS NULL"))
        with op.batch_alter_table("users", schema=None) as batch_op:
            if _has_column(inspector, "users", "telegram_min_score"):
                batch_op.alter_column(
                    "telegram_min_score",
                    existing_type=sa.Integer(),
                    nullable=False,
                    server_default="80",
                )
            if _has_column(inspector, "users", "preferred_language"):
                batch_op.alter_column(
                    "preferred_language",
                    existing_type=sa.String(length=8),
                    nullable=False,
                    server_default="en",
                )

    # 3. Missing composite index declared on JobPosting.__table_args__
    if _has_table(inspector, "job_postings") and not _has_index(
        inspector, "job_postings", "ix_job_postings_portal_status_score"
    ):
        op.create_index(
            "ix_job_postings_portal_status_score",
            "job_postings",
            ["portal", "status", "suitability_score"],
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if _has_index(inspector, "job_postings", "ix_job_postings_portal_status_score"):
        op.drop_index("ix_job_postings_portal_status_score", table_name="job_postings")

    if _has_table(inspector, "users"):
        with op.batch_alter_table("users", schema=None) as batch_op:
            if _has_column(inspector, "users", "preferred_language"):
                batch_op.alter_column(
                    "preferred_language",
                    existing_type=sa.String(length=8),
                    nullable=True,
                    server_default=None,
                )
            if _has_column(inspector, "users", "telegram_min_score"):
                batch_op.alter_column(
                    "telegram_min_score",
                    existing_type=sa.Integer(),
                    nullable=True,
                    server_default=None,
                )

    if _has_column(inspector, "user_job_matches", "mismatch_gap_summary"):
        with op.batch_alter_table("user_job_matches", schema=None) as batch_op:
            batch_op.drop_column("mismatch_gap_summary")
