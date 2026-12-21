"""Repeated synthetic service timings in an isolated temporary database, no transports."""
import os
import sys
import tempfile
import time
from statistics import median
from math import ceil
from pathlib import Path

from sqlalchemy import event
from sqlmodel import Session

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def run(url):
    os.environ["DATABASE_URL"] = url
    from app.db.database import engine, init_db
    from app.db.models import CandidateProfile, JobPosting, User, UserJobMatch
    from app.services.digest_service import collect_saved_search_digest
    from app.services.job_query_service import JobFilters, query_jobs_paginated

    init_db()
    filters = JobFilters(page=1, limit=12, portal=None, min_score=0, include_filtered=False,
                         industry=None, search=None, technology=None, language=None, country=None, city=None,
                         remote_type=None, salary_min=None, employment_type=None, only_saved=False,
                         only_new=False, b2b_only=True, posted_within_days=None, sort_by="newest",
                         include_dismissed=False, status=None, tier=None, geo_eligible_only=False,
                         experience_level="junior")
    with Session(engine, expire_on_commit=False) as session:
        user = User(id=1, email="tester@example.org", full_name="Fixture", hashed_password="x")
        session.add(user)
        session.commit()
        session.add(CandidateProfile(user_id=1, full_name="Fixture", parsed_skills={"all_skills": ["SQL"]}))
        session.commit()
    selects = 0

    @event.listens_for(engine, "before_cursor_execute")
    def count(_conn, _cursor, statement, *_args):
        nonlocal selects
        if statement.strip().upper().startswith("SELECT"):
            selects += 1

    previous = 0
    for size in [100, 1000, 10000]:
        with Session(engine) as session:
            session.add_all(JobPosting(
                id=i, external_id=str(i), title="Junior QA Engineer", company=f"Company {i}",
                portal="lever.co" if i % 2 else "greenhouse.io", url=f"https://example.org/{i}",
                description_raw="Remote worldwide independent contractor. SQL for testing web applications.",
                is_remote=True, remote_type="REMOTE", employment_type="CONTRACT_B2B",
            ) for i in range(previous+1, size+1))
            session.commit()
            session.add_all(UserJobMatch(user_id=1, job_posting_id=i, suitability_score=80, status="STAGED")
                            for i in range(previous+1, size+1))
            session.commit()
        previous = size
        for name, fn in [
            ("discovery", lambda: query_jobs_paginated(filters, user, lambda *_: True)),
            ("digest", lambda: collect_saved_search_digest(1)),
        ]:
            samples = []
            baseline = None
            for _ in range(1 + max(2, int(os.getenv("BENCHMARK_REPEATS", "5")))):
                selects = 0
                started = time.perf_counter()
                data = fn()
                samples.append(time.perf_counter() - started)
                ids = ([item["id"] for item in data["items"]] if name == "discovery" else
                       [item["job_id"] for group in data["groups"] for item in group["matches"]])
                result = ids, data.get("total", data.get("total_matches"))
                if baseline is not None and baseline != result:
                    raise AssertionError("IDs or totals changed across runs")
                baseline = result
            warm = sorted(samples[1:])
            print(size, name, "first", round(samples[0], 3), "warm p50", round(median(warm), 3),
                  "p95", round(warm[ceil(.95 * len(warm)) - 1], 3), "seconds", selects,
                  "selects", result[1], "matches", flush=True)
    engine.dispose()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        run("sqlite:///" + (Path(tmp) / "benchmark.db").as_posix())
