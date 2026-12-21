"""Retain source terms independently of candidate matching."""
from alembic import op
import sqlalchemy as sa

revision = "f3c740a38512"
down_revision = "e213005bb012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if "scan_state" not in {c["name"] for c in sa.inspect(op.get_bind()).get_columns("employer_boards")}:
        op.add_column("employer_boards", sa.Column("scan_state", sa.JSON(), nullable=True))
    if "source_evidence" not in {c["name"] for c in sa.inspect(op.get_bind()).get_columns("job_postings")}:
        op.add_column("job_postings", sa.Column("source_evidence", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("employer_boards", "scan_state")
    op.drop_column("job_postings", "source_evidence")
