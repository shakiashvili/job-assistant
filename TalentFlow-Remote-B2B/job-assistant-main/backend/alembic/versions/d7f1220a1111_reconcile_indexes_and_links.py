"""Align indexes and ownership links with the declared schema. Preflight before DDL."""
from alembic import op
import sqlalchemy as sa

revision = "d7f1220a1111"
down_revision = "c3f8b12e5d40"

# Frozen at revision creation. Do not import current ORM metadata into migrations.
INDEXES = [
    ('ai_cache_entries', 'ix_ai_cache_entries_cache_key', ('cache_key',), True),
    ('ai_cache_entries', 'ix_ai_cache_entries_expires_at', ('expires_at',), False),
    ('ai_cache_entries', 'ix_ai_cache_entries_operation_type', ('operation_type',), False),
    ('ai_operation_logs', 'ix_ai_operation_logs_created_at', ('created_at',), False),
    ('ai_operation_logs', 'ix_ai_operation_logs_operation_type', ('operation_type',), False),
    ('ai_operation_logs', 'ix_ai_operation_logs_prompt_hash', ('prompt_hash',), False),
    ('ai_operation_logs', 'ix_ai_operation_logs_status', ('status',), False),
    ('ai_operation_logs', 'ix_ai_operation_logs_user_id', ('user_id',), False),
    ('application_events', 'ix_application_events_created_at', ('created_at',), False),
    ('application_events', 'ix_application_events_user_id', ('user_id',), False),
    ('application_records', 'ix_application_records_user_id', ('user_id',), False),
    ('application_records', 'ix_application_records_user_status', ('user_id', 'submission_status'), False),
    ('application_tracker', 'ix_application_tracker_job_posting_id', ('job_posting_id',), False),
    ('assessment_tasks', 'ix_assessment_tasks_application_id', ('application_id',), False),
    ('assessment_tasks', 'ix_assessment_tasks_created_at', ('created_at',), False),
    ('assessment_tasks', 'ix_assessment_tasks_deadline_at', ('deadline_at',), False),
    ('candidate_documents', 'ix_candidate_documents_created_at', ('created_at',), False),
    ('candidate_documents', 'ix_candidate_documents_doc_type', ('doc_type',), False),
    ('candidate_documents', 'ix_candidate_documents_job_posting_id', ('job_posting_id',), False),
    ('candidate_documents', 'ix_candidate_documents_user_id', ('user_id',), False),
    ('candidate_educations', 'ix_candidate_educations_profile_id', ('profile_id',), False),
    ('candidate_educations', 'ix_candidate_educations_user_id', ('user_id',), False),
    ('candidate_experiences', 'ix_candidate_experiences_profile_id', ('profile_id',), False),
    ('candidate_experiences', 'ix_candidate_experiences_user_id', ('user_id',), False),
    ('candidate_profiles', 'ix_candidate_profiles_user_id', ('user_id',), False),
    ('candidate_skills', 'ix_candidate_skills_profile_id', ('profile_id',), False),
    ('candidate_skills', 'ix_candidate_skills_skill_name', ('skill_name',), False),
    ('candidate_skills', 'ix_candidate_skills_user_id', ('user_id',), False),
    ('cv_versions', 'ix_cv_versions_created_at', ('created_at',), False),
    ('cv_versions', 'ix_cv_versions_job_posting_id', ('job_posting_id',), False),
    ('cv_versions', 'ix_cv_versions_user_id', ('user_id',), False),
    ('digest_delivery_logs', 'ix_digest_delivery_logs_digest_date', ('digest_date',), False),
    ('digest_delivery_logs', 'ix_digest_delivery_logs_job_posting_id', ('job_posting_id',), False),
    ('digest_delivery_logs', 'ix_digest_delivery_logs_user_id', ('user_id',), False),
    ('interview_notes', 'ix_interview_notes_application_id', ('application_id',), False),
    ('interview_notes', 'ix_interview_notes_created_at', ('created_at',), False),
    ('interview_notes', 'ix_interview_notes_interview_round_id', ('interview_round_id',), False),
    ('interview_notes', 'ix_interview_notes_user_id', ('user_id',), False),
    ('interview_rounds', 'ix_interview_rounds_user_id', ('user_id',), False),
    ('networking_contacts', 'ix_networking_contacts_application_id', ('application_id',), False),
    ('networking_contacts', 'ix_networking_contacts_company', ('company',), False),
    ('networking_contacts', 'ix_networking_contacts_created_at', ('created_at',), False),
    ('networking_contacts', 'ix_networking_contacts_name', ('name',), False),
    ('notifications', 'ix_notifications_created_at', ('created_at',), False),
    ('notifications', 'ix_notifications_is_read', ('is_read',), False),
    ('notifications', 'ix_notifications_job_posting_id', ('job_posting_id',), False),
    ('notifications', 'ix_notifications_notification_type', ('notification_type',), False),
    ('notifications', 'ix_notifications_user_id', ('user_id',), False),
    ('saved_jobs', 'ix_saved_jobs_created_at', ('created_at',), False),
    ('saved_jobs', 'ix_saved_jobs_job_posting_id', ('job_posting_id',), False),
    ('saved_jobs', 'ix_saved_jobs_user_id', ('user_id',), False),
    ('saved_searches', 'ix_saved_searches_created_at', ('created_at',), False),
    ('saved_searches', 'ix_saved_searches_name', ('name',), False),
    ('saved_searches', 'ix_saved_searches_user_id', ('user_id',), False),
    ('scrape_tasks', 'ix_scrape_tasks_created_at', ('created_at',), False),
    ('scrape_tasks', 'ix_scrape_tasks_status', ('status',), False),
    ('scrape_tasks', 'ix_scrape_tasks_task_id', ('task_id',), True),
    ('scrape_tasks', 'ix_scrape_tasks_user_id', ('user_id',), False),
    ('user_job_matches', 'ix_user_job_matches_evaluated_at', ('evaluated_at',), False),
    ('user_job_matches', 'ix_user_job_matches_is_new', ('is_new',), False),
    ('user_job_matches', 'ix_user_job_matches_is_saved', ('is_saved',), False),
    ('user_job_matches', 'ix_user_job_matches_job_posting_id', ('job_posting_id',), False),
    ('user_job_matches', 'ix_user_job_matches_match_tier', ('match_tier',), False),
    ('user_job_matches', 'ix_user_job_matches_status', ('status',), False),
    ('user_job_matches', 'ix_user_job_matches_suitability_score', ('suitability_score',), False),
    ('user_job_matches', 'ix_user_job_matches_user_id', ('user_id',), False),
]
LINKS = {
    "application_records": {"cv_version_id": "cv_versions", "user_id": "users"},
    "application_tracker": {"job_posting_id": "job_postings", "cv_version_id": "cv_versions"},
    "candidate_profiles": {"user_id": "users"},
    "interview_rounds": {"user_id": "users"},
}


# Legacy naive values were written as UTC by the application.
UTC_COLUMNS = {
    "ai_cache_entries": ['created_at', 'expires_at'],
    "ai_operation_logs": ['created_at'],
    "application_events": ['created_at'],
    "assessment_tasks": ['deadline_at', 'created_at'],
    "candidate_documents": ['created_at'],
    "candidate_educations": ['created_at'],
    "candidate_experiences": ['created_at'],
    "candidate_skills": ['created_at'],
    "cv_versions": ['created_at', 'updated_at'],
    "digest_delivery_logs": ['sent_at'],
    "interview_notes": ['created_at', 'updated_at'],
    "job_postings": ['published_at'],
    "networking_contacts": ['last_contacted_at', 'next_followup_at', 'created_at'],
    "notifications": ['created_at'],
    "refresh_token_sessions": ['expires_at', 'revoked_at', 'created_at'],
    "saved_jobs": ['created_at'],
    "saved_searches": ['last_run_at', 'created_at'],
    "scrape_tasks": ['started_at', 'heartbeat_at', 'created_at', 'completed_at'],
    "user_job_matches": ['evaluated_at'],
}


def _postgres_timestamps(inspector, aware):
    for table, names in UTC_COLUMNS.items():
        types = {c["name"]: c["type"] for c in inspector.get_columns(table)}
        for column in names:
            if types[column].timezone != aware:
                op.alter_column(table, column, type_=sa.DateTime(timezone=aware),
                                postgresql_using=f"{column} AT TIME ZONE 'UTC'")


def upgrade():
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    missing = {}
    for table, fields in LINKS.items():
        present = {(tuple(f["constrained_columns"]), f["referred_table"]) for f in inspector.get_foreign_keys(table)}
        missing[table] = {}
        for col, parent in fields.items():
            if ((col,), parent) in present:
                continue
            count = conn.scalar(sa.text(
                f"SELECT count(*) FROM {table} t LEFT JOIN {parent} p ON p.id=t.{col} "
                f"WHERE t.{col} IS NOT NULL AND p.id IS NULL"
            ))
            if count:
                raise RuntimeError(f"Resolve {count} orphan references in {table}.{col} before upgrade")
            missing[table][col] = parent
    for table, name, cols, unique in INDEXES:
        if unique and conn.scalar(sa.text(
            f"SELECT count(*) FROM (SELECT {cols[0]} FROM {table} WHERE {cols[0]} IS NOT NULL "
            f"GROUP BY {cols[0]} HAVING count(*) > 1) duplicates"
        )):
            raise RuntimeError(f"Resolve duplicate values in {table}.{cols[0]} before upgrade")
    for table, fields in missing.items():
        if fields:
            with op.batch_alter_table(table) as batch:
                for col, parent in fields.items():
                    batch.create_foreign_key(f"fk_tf_{table}_{col}", parent, [col], ["id"])
    for table, name, cols, unique in INDEXES:
        current = next((x for x in inspector.get_indexes(table) if x["name"] == name), None)
        if current:
            if unique and not current["unique"]:
                op.drop_index(name, table_name=table)
            else:
                continue
        op.create_index(name, table, list(cols), unique=unique)
    if conn.dialect.name == "postgresql":
        _postgres_timestamps(inspector, True)
        # Only remove redundant constraints after the equivalent unique indexes exist.
        for table, key in (("ai_cache_entries", "cache_key"), ("scrape_tasks", "task_id")):
            for uc in inspector.get_unique_constraints(table):
                if uc["name"] == f"{table}_{key}_key" and uc["column_names"] == [key]:
                    op.drop_constraint(uc["name"], table, type_="unique")


def downgrade():
    inspector = sa.inspect(op.get_bind())
    if op.get_bind().dialect.name == "postgresql":
        _postgres_timestamps(inspector, False)
        for table, key in (("ai_cache_entries", "cache_key"), ("scrape_tasks", "task_id")):
            op.create_unique_constraint(f"{table}_{key}_key", table, [key])
    for table, name, cols, unique in reversed(INDEXES):
        op.drop_index(name, table_name=table)
        if name == "ix_ai_cache_entries_cache_key":
            op.create_index(name, table, list(cols), unique=False)
    for table in LINKS:
        names = [f["name"] for f in inspector.get_foreign_keys(table) if (f["name"] or "").startswith("fk_tf_")]
        if names:
            with op.batch_alter_table(table) as batch:
                for name in names:
                    batch.drop_constraint(name, type_="foreignkey")
