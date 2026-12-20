"""Reproducible synthetic benchmark for Discovery SQL paging.

Run with ``python scripts/benchmark_discovery.py`` from backend. It measures the
database query path and reports latency/memory; it does not contact providers.
"""

from __future__ import annotations

import statistics
import sys
import time
import tracemalloc
from pathlib import Path

from sqlalchemy import func, text
from sqlmodel import Session, SQLModel, col, create_engine, select

BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

from app.db.models import JobPosting


def main() -> None:
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine, tables=[JobPosting.__table__])
    with Session(engine) as session:
        session.add_all(
            JobPosting(
                title=f"QA Engineer {i}", company=f"Company {i % 80}", portal="benchmark",
                external_id=str(i), url=f"https://jobs.example/{i}", description_raw="Remote contract",
                is_remote=True, remote_type="REMOTE", employment_type="CONTRACT_B2B", suitability_score=float(i % 100),
            )
            for i in range(10_000)
        )
        session.commit()

        statement = select(JobPosting).where(JobPosting.portal == "benchmark").order_by(
            col(JobPosting.suitability_score).desc(), col(JobPosting.id).desc()
        ).offset(9_900).limit(100)
        timings: list[float] = []
        tracemalloc.start()
        for _ in range(30):
            started = time.perf_counter()
            rows = session.exec(statement).all()
            timings.append((time.perf_counter() - started) * 1000)
        _, peak_bytes = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        total = session.exec(select(func.count()).select_from(JobPosting).where(JobPosting.portal == "benchmark")).one()
        print({
            "rows": total,
            "page_size": len(rows),
            "runs": len(timings),
            "p50_ms": round(statistics.median(timings), 3),
            "p95_ms": round(sorted(timings)[int(len(timings) * 0.95) - 1], 3),
            "peak_traced_mb": round(peak_bytes / 1024 / 1024, 3),
            "sqlite_version": session.exec(select(func.sqlite_version())).one(),
            "query_plan": [str(row) for row in session.exec(text(
                "EXPLAIN QUERY PLAN SELECT id FROM job_postings WHERE portal = 'benchmark' "
                "ORDER BY suitability_score DESC, id DESC LIMIT 100 OFFSET 9900"
            )).all()],
        })
    engine.dispose()


if __name__ == "__main__":
    main()
