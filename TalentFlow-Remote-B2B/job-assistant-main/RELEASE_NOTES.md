# TalentFlow AI | Remote B2B update

Based on job-assistant-main (11).zip. The top-level project is authoritative. The old nested ZIP, duplicate smoke-test checkout, candidate PDFs and generated state are excluded. Keep your existing data directory, secrets and application configuration separate. The source ZIP is for installation in a clean directory.

## Before upgrading

1. Stop writers and make a tested database backup together with the uploaded documents and existing configuration. Do not replace existing keys or your data folder with files from a release.
2. Apply the upgrade first to a private staging copy. Revision d7f1220a1111 checks for orphaned references and duplicate keys. Resolve any records it flags before retrying. PostgreSQL conversion assumes legacy timezone-naive timestamps represent UTC. Confirm this for your installation before migrating. Table rewrites and index builds can require a maintenance window.
3. Run the commands below from backend with Python 3.12 and your staging DATABASE_URL. For a new local install, leaving DATABASE_URL unset uses SQLite. A legacy database created before Alembic needs the existing application startup adoption path in init_db. Test it on a copy.
4. Confirm candidate, application, bookmark and CV counts, sample ownership links and historical snapshots. If migration fails, keep the original database intact. Restore the original backup and previous app version for rollback. A downgrade on a test database cannot replace a real backup.

```bash
python -m pip install -r requirements.txt
alembic upgrade head
alembic check
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

In a second terminal from frontend, run `npm ci` followed by `npm run dev -- --host 127.0.0.1`. Open http://127.0.0.1:5173. Use a separate environment for tests. See README.md for optional integration configuration.

## Using the search

- Upload your CV or complete the profile. Open More → Remote & B2B → Remote B2B only. For the QA test profile this produced three LinkedIn and five Google X-Ray links. The broader strategies remain available explicitly.
- On Discovery choose B2B Remote Contracts. Discovery retains the broad default for other roles. Save that filtered search if you want those rules applied to a saved-search digest. A separate Georgia eligibility filter is more restrictive.
- External results can contain irrelevant recommendations. Check the listing for contractor terms and residency restrictions. The app cannot control LinkedIn or Google's own results. The strict card filter favors precision and can omit roles whose full details are absent from the card. Use manual import with the complete job description.
- The README's disabled-by-default public LinkedIn fetch switch is now enforced. Search links work independently. Automated guest retrieval requires authorized access and ENABLE_LINKEDIN_PUBLIC_SCRAPE=true. LINKEDIN_SEARCH_MODE defaults to remote_b2b. The optional mixed mode includes other employment and local searches. No credential or session-cookie harvesting is needed.
- An ordinary fixed-term contract does not prove B2B. EMEA alone does not confirm Georgia eligibility. The classifiers still use rules and may miss unusual wording. Legacy records with synthetic Matched Query descriptions need fresh evidence.

## Engineering review

The previous Codex update added fair query budgeting, separated listing text from query text, improved concurrent saves and the Saved tracker view, separated extension Gmail draft creation from submission, and improved per-channel digest selection. It still used OR across source, market and employment in the Discovery filter. Hybrid cards could carry a true remote flag. Some X-Ray expressions accepted a continent instead of remote work. The old test report no longer described the top-level source.

This update makes strict remote search explicit, aligns saved-digest filters, separates broader offers and fixes the two reproduced Georgian assertions. The Example spelling is a narrow compatibility exception. Existing Georgian names are preserved. The general x mapping remains unchanged.

The job feed now shares pagination logic for regular and Georgia-filtered results. Candidate education normalization is shared across four paths. Coursework strings no longer split into characters. Academic keywords support adjacent matching. CV skill matching uses existing token-aware logic. QA Analyst, IT Support Analyst, Financial Analyst and Data Analyst have distinct routing checks.

The tracker checks CV ownership and detaches a deleted editable version without deleting the application snapshot. The mail modal uses authenticated draft downloads and explicit send confirmation. An uncertain Gmail send no longer automatically triggers a second SMTP send. Check Sent before retrying. The missing Gmail API client dependency is pinned. No live messages were sent.

CI uses newer action runtimes, checks for schema drift on both databases and runs the security step after non-cancellation failures. The GitHub workflow itself was not dispatched. This is a source release, not a deployment.

## Remaining work

Live LinkedIn/Google ranking, ATS feed availability, authenticated Gmail delivery, Telegram webhooks, live AI and Docker were not verified. The multi-provider watchlist, durable notification claims, richer eligibility evidence and large-dataset performance work remain in TalentFlow_Full_Fix.md. Discovery still materializes the prefiltered candidate set before deduplication. Rules for all occupations and locales need ongoing labeled examples.

## Local verification

| Check | Outcome |
|---|---|
| Backend in extracted source | 242 passed, 78.93% coverage, one dependency deprecation warning |
| Separate security suite | 7 passed |
| Frontend | 27 tests passed, production build passed, ESLint 155 warnings and zero errors |
| Backend static checks | Ruff passed, mypy passed for 85 files |
| Offline evaluation | 42 cases, zero groundedness violations among 21 checked |
| Browser | Registered a synthetic account against local FastAPI, uploaded QA skills, checked strict and broad search links in Chromium |
| Extension | JavaScript syntax and manifest parse passed |
| Gmail | Client constructed offline, delivery outcomes tested with doubles |
| SQLite | Populated synthetic upgrade, repeat, downgrade and re-upgrade preserved profile, tracker and bookmark. Integrity, foreign keys and schema check passed |
| PostgreSQL | Temporary local server. Fresh and repeated upgrade, downgrade, re-upgrade and schema checks passed |

After the full backend run the migration received a PostgreSQL-specific correction for timestamps and redundant constraints. Both database checks and the two SQLite migration regression tests were rerun. No production database was modified.
