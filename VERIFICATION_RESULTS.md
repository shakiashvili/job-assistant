# TalentFlow verification, 21 December 2026

The reviewed changes are in the main backend and frontend directories. After integration, TypeScript passed, all 30 frontend tests passed and 51 targeted backend tests passed. Tests now isolate generated documents and the local database in temporary storage. The matcher cache version was advanced to refresh old classifications.

The following full-suite results refer to the reviewed build before integration. Temporary archives and patches were removed during cleanup.

| Artifact | SHA-256 |
| --- | --- |
| TalentFlow-Workspace.zip | c57c8bfcbc0fcea72d5796c13fdd0222a363ad5586303ee7d401ea8a19441bd1 |
| TalentFlow-Improved.zip | 715bf7a96a71f0b6f1ad1d9824dad2aa78b27aab60407e7b776eec455141eea1 |

The archive contains 272 files. Applying TalentFlow-Improved.patch to a fresh extraction of the original reproduced every file byte for byte. The full backend run used a fresh extraction of the improved ZIP. Other checks used the corresponding source tree.

## Automated evidence

| Check | Outcome |
| --- | --- |
| Backend pytest with coverage | 282 passed, 79.43%, one dependency warning |
| Separate security suite | 7 passed |
| Ruff and mypy | Passed, 88 Python files checked by mypy |
| Offline evaluation | 42 cases, no groundedness violations across 21 checked |
| Frontend | npm ci, production build and tsc --noEmit passed, 30 Vitest tests passed |
| ESLint | 152 warnings, zero errors |
| Browser | Chromium loaded the unpacked extension and side panel. An isolated evidence component with a mocked comparison response passed keyboard and width checks at 320, 390 and 768 pixels in both languages. |
| SQLite | Preflight, upgrade, Alembic check, downgrade and re-upgrade passed. A two-user synthetic restore preserved original columns across nine tables, including contacts, snapshots, history and document metadata. |
| API | Eight synthetic vacancies yielded two remote contractor matches, one confirmed Georgia contractor and three review cases. The strict saved digest returned the same vacancy. The 253-row fixture found both distinct openings after 250 restricted rows and suppressed a tracking mirror. |

## Performance

Windows, Python 3.12, synthetic SQLite, one first measurement and five warm runs per workload. The coverage suite ran concurrently. Samples were checked for stable IDs, order and totals. The small sample makes p95 the slowest warm run. Timings are seconds.

| Rows | Discovery first | Warm p50 | Warm p95 | Digest first | Warm p50 | Warm p95 |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 100 | 0.153 | 0.078 | 0.106 | 0.095 | 0.069 | 0.074 |
| 1,000 | 0.549 | 0.592 | 0.663 | 0.364 | 0.287 | 0.353 |
| 10,000 | 6.171 | 5.994 | 6.319 | 3.043 | 2.306 | 3.033 |

Discovery used two SELECTs for twelve visible cards. Digest used seven SELECTs for fifteen matches. Discovery still scans and classifies the full candidate set. The proposed 1.5-second warm p95 target was missed. No peak-memory or PostgreSQL baseline was established.

## Scope and deployment

Read REVIEWED_RELEASE.md in the project root before migration. The new Alembic head is f3c740a38512. Back up data, documents and keys together. Older postings need refreshing to capture new source fields. Existing clients sending application emails now need to request review mode first and return the review_id with the unchanged request.

Classification uses rules and may miss nuanced restrictions. Source evidence depends on what the provider exposes. User corrections, feedback breakdowns, complete watchlist match counts, full profile write-path coverage, academic ranking, bilingual document auditing and interactive Telegram actions remain incomplete. The evidence comparison does not save changes. Explicit delivery reconciliation covers scheduled digests. Uncertain application sends remain blocked for the same reviewed package.

Docker Desktop's engine pipe was unavailable. PostgreSQL, live provider scans, real Gmail OAuth, AI and Telegram accounts and a complete browser journey were not verified. No applications or employer messages were sent.

## Commands

```powershell
# Backend, from backend/
python -m pytest -p no:cacheprovider --basetemp=./.pytest_runtime tests -q --tb=short
ruff check app tests evals
mypy app/services app/db app/routers
python -m evals.eval_runner

# Frontend, from frontend/
npm ci
npm run lint
npx tsc --noEmit
npm test
npm run build

# Extension, from repository root
node --check extension/shared/extractors.js
node --check extension/background/service_worker.js
node --check extension/content/content.js
node --check extension/popup/popup.js
node -e "JSON.parse(require('fs').readFileSync('extension/manifest.json','utf8'))"

# Clean source package, from repository root
python backend/scripts/package_release.py
```
