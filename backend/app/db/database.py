import logging
import os
from typing import Generator
from sqlmodel import SQLModel, Session, create_engine
from sqlalchemy import event, inspect as sa_inspect
from ..config import DATABASE_URL, _is_prod
from .models import (
    ApplicationTracker,
    ApplicationRecord,
    ApplicationEvent,
    InterviewRound,
    InterviewNote,
    CandidateDocument,
    JobPosting,
    UserJobMatch,
    SavedJob,
    Notification,
)  # noqa: F401

logger = logging.getLogger(__name__)

is_sqlite = DATABASE_URL.startswith("sqlite")
if _is_prod and is_sqlite and os.getenv("ALLOW_SQLITE_IN_PROD", "").strip().lower() not in ("1", "true", "yes"):
    raise RuntimeError(
        "FATAL DATABASE ERROR: Production environment must not silently fall back to an ephemeral SQLite database. "
        "Configure a PostgreSQL DATABASE_URL (or set ALLOW_SQLITE_IN_PROD=true if using a mounted persistent volume)."
    )

if is_sqlite:
    engine = create_engine(
        DATABASE_URL,
        echo=False,
        connect_args={"check_same_thread": False, "timeout": 15},
        pool_pre_ping=True,
    )
else:
    engine = create_engine(
        DATABASE_URL,
        echo=False,
        pool_size=int(os.getenv("DB_POOL_SIZE", "10")),
        max_overflow=int(os.getenv("DB_MAX_OVERFLOW", "20")),
        pool_timeout=int(os.getenv("DB_POOL_TIMEOUT", "30")),
        pool_pre_ping=True,
        pool_recycle=300,
    )

if is_sqlite:
    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL;")
        cursor.execute("PRAGMA synchronous=NORMAL;")
        cursor.execute("PRAGMA foreign_keys=ON;")
        cursor.execute("PRAGMA busy_timeout=15000;")
        cursor.execute("PRAGMA cache_size=-32000;")
        cursor.execute("PRAGMA temp_store=MEMORY;")
        cursor.close()


_MIGRATION_RUN_DONE = False

# Idempotent safety backfill for existing local SQLite DBs that may have skipped an Alembic step.
_APP_TRACKER_COLS = [
    ("cv_version_id", "INTEGER"),
    ("calendar_event_id", "VARCHAR(255)"),
    ("prep_calendar_event_id", "VARCHAR(255)"),
    ("rejection_stage", "VARCHAR(64)"),
    ("rejection_reason", "TEXT"),
    ("offer_details", "JSON"),
]

_APP_RECORD_COLS = [
    ("cv_version_id", "INTEGER"),
]

_SQLITE_REQUIRED_COLUMNS: dict[str, list[tuple[str, str]]] = {
    "users": [
        ("telegram_chat_id", "VARCHAR(64)"),
        ("telegram_min_score", "FLOAT DEFAULT 80.0"),
        ("preferred_language", "VARCHAR(8) DEFAULT 'en'"),
        ("digest_channels", "VARCHAR(64) DEFAULT 'in_app,email,telegram'"),
        ("digest_min_score", "FLOAT DEFAULT 55.0"),
        ("digest_language", "VARCHAR(8) DEFAULT 'en'"),
        ("weekly_goals_json", "JSON"),
    ],
    "application_tracker": _APP_TRACKER_COLS,
    "applicationtracker": _APP_TRACKER_COLS,
    "application_records": _APP_RECORD_COLS,
    "applicationrecord": _APP_RECORD_COLS,
    "job_postings": [
        ("published_at", "DATETIME"),
        ("deadline_text", "VARCHAR(64)"),
        ("is_expired", "BOOLEAN DEFAULT 0"),
        ("remote_type", "VARCHAR(32)"),
        ("city", "VARCHAR(128)"),
        ("country", "VARCHAR(128)"),
        ("salary_is_estimated", "BOOLEAN DEFAULT 0"),
        ("salary_estimated_by_ai", "BOOLEAN DEFAULT 0"),
    ],
    "user_job_matches": [
        ("is_ignored", "BOOLEAN DEFAULT 0"),
        ("match_tier", "VARCHAR(32) DEFAULT 'DIRECT'"),
        ("adjacent_role_tag", "VARCHAR(128)"),
        ("skill_overlap_pct", "FLOAT"),
        ("matched_skills", "JSON"),
        ("missing_skills", "JSON"),
        ("mismatch_gap_summary", "TEXT"),
        ("match_breakdown", "JSON"),
    ],
}


def ensure_sqlite_schema_columns(target_engine=None) -> list[str]:
    """
    Idempotently checks PRAGMA table_info on SQLite databases and backfills any missing
    additive columns so existing local DB files never fail with OperationalError: no such column.
    Returns the list of 'table.column' names added.
    """
    eng = target_engine or engine
    if not str(eng.url).startswith("sqlite"):
        return []
    from sqlalchemy import text as sa_text

    added: list[str] = []
    with eng.begin() as conn:
        existing_tables = set(sa_inspect(conn).get_table_names())
        for table_name, cols in _SQLITE_REQUIRED_COLUMNS.items():
            if table_name not in existing_tables:
                continue
            rows = conn.execute(sa_text(f'PRAGMA table_info("{table_name}")')).fetchall()
            present = {str(r[1]).lower() for r in rows}
            for col_name, col_ddl in cols:
                if col_name.lower() not in present:
                    conn.execute(sa_text(f'ALTER TABLE "{table_name}" ADD COLUMN "{col_name}" {col_ddl}'))
                    added.append(f"{table_name}.{col_name}")
                    logger.info("Auto-healed missing SQLite column %s.%s", table_name, col_name)
    return added


def init_db(force: bool = False) -> None:
    """
    Initializes and migrates relational database schema using Alembic as the single source of truth
    for file-backed and server databases. Migration failures propagate loudly rather than being masked
    by create_all(). In-memory SQLite engines still use metadata.create_all() because Alembic opens its
    own connection pool.
    """
    global _MIGRATION_RUN_DONE
    if _MIGRATION_RUN_DONE and not force:
        return

    from pathlib import Path

    base_dir = Path(__file__).resolve().parents[2]
    alembic_ini = base_dir / "alembic.ini"
    is_in_memory = is_sqlite and (
        engine.url.database in (None, "", ":memory:")
        or ":memory:" in str(engine.url)
    )

    if alembic_ini.exists() and not is_in_memory:
        try:
            from sqlalchemy import inspect as sa_inspect
            from alembic import command
            from alembic.config import Config

            cfg = Config(str(alembic_ini))
            cfg.set_main_option(
                "sqlalchemy.url",
                engine.url.render_as_string(hide_password=False).replace("%", "%%"),
            )
            # Safely adopt pre-Alembic legacy databases created via create_all() without crashing on initial_schema
            with engine.connect() as conn:
                inspector = sa_inspect(conn)
                existing_tables = set(inspector.get_table_names())
                has_alembic = "alembic_version" in existing_tables
                has_legacy_core = "users" in existing_tables and "job_postings" in existing_tables
                alembic_empty = False
                if has_alembic:
                    from sqlalchemy import text as sa_text
                    alembic_empty = conn.execute(sa_text("SELECT COUNT(*) FROM alembic_version")).scalar() == 0
            if has_legacy_core and (not has_alembic or alembic_empty):
                logger.info("Adopting pre-Alembic database schema at baseline revision 75cd228268f5 before upgrading.")
                command.stamp(cfg, "75cd228268f5")
            command.upgrade(cfg, "head")
        except Exception as e:
            logger.critical(f"Alembic migration failed — refusing to mask schema error: {e}")
            raise RuntimeError(f"Database migration failed: {e}") from e
    else:
        try:
            SQLModel.metadata.create_all(engine)
        except Exception as e:
            logger.error(f"Database schema initialization failed: {e}")
            raise

    if is_sqlite and not is_in_memory:
        try:
            ensure_sqlite_schema_columns()
        except Exception as e:
            logger.warning("SQLite schema column auto-heal check reported a warning: %s", e)

    try:
        from .document_repository import migrate_legacy_generated_resumes

        migrate_legacy_generated_resumes()
    except Exception as e:
        logger.warning("Legacy generated CV migration step reported a non-fatal warning: %s", e)

    _MIGRATION_RUN_DONE = True


def get_session() -> Generator[Session, None, None]:
    with Session(engine, expire_on_commit=False) as session:
        yield session


def delete_job_posting_cascade(session: Session, job: JobPosting) -> None:
    """Safely deletes child references before deleting a JobPosting."""
    from sqlmodel import delete
    from sqlalchemy import select as sa_select
    from .models import AssessmentTask, NetworkingContact

    with session.no_autoflush:
        if job.id is not None:
            tracker_ids_subq = sa_select(ApplicationTracker.id).where(ApplicationTracker.job_posting_id == job.id)
            round_ids_subq = sa_select(InterviewRound.id).where(InterviewRound.application_id.in_(tracker_ids_subq))
            session.exec(
                delete(InterviewNote).where(
                    (InterviewNote.application_id.in_(tracker_ids_subq))
                    | (InterviewNote.interview_round_id.in_(round_ids_subq))
                )
            )
            session.exec(delete(InterviewRound).where(InterviewRound.application_id.in_(tracker_ids_subq)))
            session.exec(delete(ApplicationEvent).where(ApplicationEvent.application_id.in_(tracker_ids_subq)))
            session.exec(delete(AssessmentTask).where(AssessmentTask.application_id.in_(tracker_ids_subq)))
            session.exec(delete(NetworkingContact).where(NetworkingContact.application_id.in_(tracker_ids_subq)))
            session.exec(delete(UserJobMatch).where(UserJobMatch.job_posting_id == job.id))
            session.exec(delete(SavedJob).where(SavedJob.job_posting_id == job.id))
            session.exec(delete(Notification).where(Notification.job_posting_id == job.id))
            session.exec(delete(CandidateDocument).where(CandidateDocument.job_posting_id == job.id))
            session.exec(
                delete(ApplicationRecord).where(
                    (ApplicationRecord.job_id == job.id)
                    | (ApplicationRecord.job_posting_id == job.id)
                    | (ApplicationRecord.vacancy_id == job.id)
                )
            )
            session.exec(delete(ApplicationTracker).where(ApplicationTracker.job_posting_id == job.id))
        if sa_inspect(job).persistent:
            session.delete(job)


