# TalentFlow reviewed build

This is an incremental implementation of the December roadmap. Start with README.md. See VERIFICATION_RESULTS.md for the checks run before and after integration.

## Migration and rollback

Back up the database, documents and existing encryption keys together. Run backend/scripts/preflight.py with DATABASE_URL pointing to a restored copy. Review flagged relationships before upgrading. From backend run python -m alembic upgrade head and repeat preflight. Revision f3c740a38512 adds nullable job_postings.source_evidence and employer_boards.scan_state. Existing rows retain their original classification until refreshed. Roll back with the prior application and backup. Downgrading to e213005bb012 drops both new columns and their evidence and retry state.

## Review workflow

Select B2B Remote Contracts and Georgia Eligible together for the strict intersection. Georgia Eligible alone is a geography filter, including local jobs. The policy uses source text and normalized fields and cannot guarantee authorization. Needs review lists ambiguous terms and experience conflicts. Pasting a description compares it temporarily without updating the public listing. Open the market hub to choose a role family. Scheduled delivery history can resolve uncertain receipts after manual verification.

Email send clients must first request review mode and then supply the returned review_id with the unchanged package. A changed attachment or message requires another review. A confirmed or uncertain send blocks another attempt for the same package. Check the provider directly after an uncertain application send. Never assume a draft was submitted.

## Remaining work

No live provider certifications or production delivery tests are implied. Pending work includes full profile revision coverage, persistent user corrections, feedback analytics, academic scoring, complete bilingual document auditing and layout checks, Telegram interactive actions, PostgreSQL restore verification, browser journeys and Discovery optimization. Run scripts/benchmark_pipeline.py from backend to measure the actual services on isolated SQLite fixtures. The script reports first run and warm statistics and checks result identities. Set BENCHMARK_REPEATS to adjust sample size.
