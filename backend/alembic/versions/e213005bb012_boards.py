"""Employer watchlists and delivery leases."""
from alembic import op
import sqlalchemy as sa

revision = "e213005bb012"
down_revision = "d7f1220a1111"


def upgrade():
    existing = sa.inspect(op.get_bind()).get_table_names()
    if "employer_boards" not in existing:
        op.create_table(
            "employer_boards",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("paused", sa.Boolean(), nullable=False),
            *(sa.Column(k, sa.String(), nullable=False) for k in ("provider", "slug", "label", "status", "lease")),
            *(sa.Column(k, sa.Integer(), nullable=False) for k in (
                "next_scan", "last_checked", "last_success", "found", "matched", "cursor", "lease_until"
            )),
            sa.UniqueConstraint("user_id", "provider", "slug", name="uq_board_owner"),
        )
        op.create_index("ix_board_due", "employer_boards", ["paused", "next_scan"])
    if "delivery_claims" not in existing:
        op.create_table(
            "delivery_claims",
            sa.Column("key", sa.String(), primary_key=True),
            sa.Column("owner", sa.String(), nullable=False),
            sa.Column("state", sa.String(), nullable=False),
            sa.Column("expires", sa.Integer(), nullable=False),
        )
        op.create_index("ix_delivery_claims_expires", "delivery_claims", ["expires"])
    if not any(i["name"] == "ix_discovery_score_page" for i in sa.inspect(op.get_bind()).get_indexes("job_postings")):
        op.create_index("ix_discovery_score_page", "job_postings", ["portal", "suitability_score", "id"])


def downgrade():
    op.drop_index("ix_discovery_score_page", table_name="job_postings")
    op.drop_table("delivery_claims")
    op.drop_table("employer_boards")
