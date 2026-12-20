"""lifecycle_crm_assessments_telegram

Revision ID: a1d6f89c3b20
Revises: f8c3d92a4e17
Create Date: 2026-11-29 18:10:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


revision: str = "a1d6f89c3b20"
down_revision: Union[str, Sequence[str], None] = "f8c3d92a4e17"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _has_table(inspector: sa.Inspector, table_name: str) -> bool:
    return table_name in inspector.get_table_names()


def _has_column(inspector: sa.Inspector, table_name: str, col_name: str) -> bool:
    if not _has_table(inspector, table_name):
        return False
    return any(c["name"] == col_name for c in inspector.get_columns(table_name))


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    # 1. User settings for Telegram & Weekly Job-Search OS
    for col_name, col_type in (
        ("telegram_chat_id", sa.String(length=64)),
        ("telegram_min_score", sa.Integer()),
        ("preferred_language", sa.String(length=8)),
        ("weekly_goals_json", sa.JSON()),
    ):
        if _has_table(inspector, "users") and not _has_column(inspector, "users", col_name):
            op.add_column("users", sa.Column(col_name, col_type, nullable=True))

    # 2. ApplicationTracker lifecycle & Calendar event tracking columns
    for col_name, col_type in (
        ("calendar_event_id", sa.String(length=128)),
        ("prep_calendar_event_id", sa.String(length=128)),
        ("rejection_stage", sa.String(length=64)),
        ("rejection_reason", sa.Text()),
        ("offer_details", sa.JSON()),
    ):
        if _has_table(inspector, "application_tracker") and not _has_column(inspector, "application_tracker", col_name):
            op.add_column("application_tracker", sa.Column(col_name, col_type, nullable=True))

    # 3. NetworkingContact CRM table
    if not _has_table(inspector, "networking_contacts"):
        op.create_table(
            "networking_contacts",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("application_id", sa.Integer(), sa.ForeignKey("application_tracker.id"), nullable=True),
            sa.Column("name", sa.String(length=160), nullable=False),
            sa.Column("role_title", sa.String(length=160), nullable=False, server_default=""),
            sa.Column("company", sa.String(length=160), nullable=False, server_default=""),
            sa.Column("contact_type", sa.String(length=32), nullable=False, server_default="RECRUITER"),
            sa.Column("linkedin_url", sa.String(length=512), nullable=True),
            sa.Column("email", sa.String(length=254), nullable=True),
            sa.Column("status", sa.String(length=32), nullable=False, server_default="NEW"),
            sa.Column("last_contacted_at", sa.DateTime(), nullable=True),
            sa.Column("next_followup_at", sa.DateTime(), nullable=True),
            sa.Column("notes", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_networking_contacts_user_id", "networking_contacts", ["user_id"])
        op.create_index("ix_networking_contacts_user_app", "networking_contacts", ["user_id", "application_id"])

    # 4. AssessmentTask Copilot table
    if not _has_table(inspector, "assessment_tasks"):
        op.create_table(
            "assessment_tasks",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("application_id", sa.Integer(), sa.ForeignKey("application_tracker.id"), nullable=False),
            sa.Column("title", sa.String(length=240), nullable=False, server_default="Take-Home Assessment"),
            sa.Column("brief_text", sa.Text(), nullable=False, server_default=""),
            sa.Column("deadline_at", sa.DateTime(), nullable=True),
            sa.Column("checklist_json", sa.JSON(), nullable=False),
            sa.Column("edge_cases_json", sa.JSON(), nullable=False),
            sa.Column("rubric_json", sa.JSON(), nullable=False),
            sa.Column("submission_notes", sa.Text(), nullable=True),
            sa.Column("calendar_event_id", sa.String(length=128), nullable=True),
            sa.Column("status", sa.String(length=32), nullable=False, server_default="NOT_STARTED"),
            sa.Column("created_at", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_assessment_tasks_user_id", "assessment_tasks", ["user_id"])
        op.create_index("ix_assessment_tasks_user_app", "assessment_tasks", ["user_id", "application_id"])


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if _has_table(inspector, "assessment_tasks"):
        op.drop_table("assessment_tasks")
    if _has_table(inspector, "networking_contacts"):
        op.drop_table("networking_contacts")
