"""Read-only counts for a restored SQLite/PostgreSQL database. Never emits row content."""
import json
import os

from sqlalchemy import create_engine, inspect, text

REQUIRED = {"users", "job_postings", "user_job_matches", "saved_jobs", "application_tracker",
            "application_records", "candidate_profiles", "candidate_documents", "alembic_version"}


def audit(conn):
    inspector = inspect(conn)
    tables = set(inspector.get_table_names())
    issues = {}
    counts = {}
    quote = conn.dialect.identifier_preparer.quote
    for name in REQUIRED - tables:
        issues[f"missing_table.{name}"] = 1
    if "alembic_version" in tables:
        versions = conn.execute(text("select version_num from alembic_version")).scalars().all()
        if len(versions) != 1 or versions[0] not in {"c3f8b12e5d40", "d7f1220a1111", "e213005bb012", "f3c740a38512"}:
            issues["unsupported_revision"] = 1
    for name in sorted(tables):
        table = quote(name)
        columns = {col["name"] for col in inspector.get_columns(name)}
        counts[name] = conn.scalar(text(f"select count(*) from {table}"))
        for child, parent in (("user_id", "users"), ("job_posting_id", "job_postings"),
                              ("profile_id", "candidate_profiles")):
            if child not in columns or parent not in tables:
                continue
            condition = "p.id is null"
            if child == "profile_id" and "user_id" in columns:
                condition += " or c.user_id <> p.user_id"
            missing = conn.scalar(text(
                f"select count(*) from {table} c left join {parent} p on p.id=c.{child} "
                f"where c.{child} is not null and ({condition})"))
            if missing:
                issues[f"{name}.{child}.orphan_or_owner_conflict"] = missing
        if name in {"saved_jobs", "user_job_matches", "application_tracker", "application_records"}:
            if not {"user_id", "job_posting_id"} <= columns:
                issues[f"{name}.unsupported_columns"] = 1
                continue
            duplicate = conn.scalar(text(
                f"select count(*) from (select user_id, job_posting_id from {table} "
                "where user_id is not null and job_posting_id is not null "
                "group by user_id,job_posting_id having count(*)>1) d"))
            if duplicate:
                issues[f"{name}.review_repeated_pairs"] = duplicate
    return {"counts": counts, "review": issues}


if __name__ == "__main__":
    engine = create_engine(os.environ["DATABASE_URL"])
    with engine.connect() as conn:
        report = audit(conn)
        print(json.dumps(report, indent=2))
        if report["review"]:
            raise SystemExit("Review flagged relationships on a restored copy before upgrading. No rows changed.")
