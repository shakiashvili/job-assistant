> Historical report from the prior upload. For this build see [RELEASE_NOTES.md](RELEASE_NOTES.md).

# TalentFlow verification results

Run on 2026-12-20 from the current checkout. Test data used isolated SQLite databases and synthetic profiles. No live recruiter contact, application submission, or test email was sent.

## Automated checks

| Check | Result |
|---|---|
| Backend tests (`pytest tests -q --tb=short`) | **231 passed** in 141.70 s |
| Backend coverage-floor CI command (`--cov=app --cov-fail-under=75`) | **231 passed**, **79.00% coverage** in 247.45 s |
| Ruff (`ruff check app tests evals`) | **Passed** |
| mypy (`mypy app/services app/db app/routers`) | **Passed**, 85 source files |
| Offline evaluation (`python -m evals.eval_runner`) | **Passed**, 42 cases; seniority precision/recall 1.0; domain accuracy 1.0; zero groundedness violations |
| Frontend production build | **Passed** |
| Frontend TypeScript (`npx tsc --noEmit`) | **Passed** |
| Frontend Vitest | **27 passed**, 6 files |
| Frontend ESLint | **Passed with 160 warnings and 0 errors** |
| Extension JavaScript syntax and manifest parse | **Passed** |
| Fresh SQLite Alembic upgrade | **Passed** to revision `c3f8b12e5d40` |
| `alembic check` | **Failed on pre-existing model/schema drift** across many existing tables and indexes; no schema model changes were part of this implementation, so no broad auto-generated migration was added |
| Security suite (`tests/non_functional/test_security.py`) | **7 passed** |
| Docker smoke | **Not run**; Docker Desktop daemon is unavailable |
| Browser journey against a running backend | **Not run**; no browser E2E harness is configured in this checkout |
| Final ZIP extraction and app health smoke | **Passed**: 252 entries, zero prohibited entries, extracted package `/api/health` returned HTTP 200 with an isolated SQLite database |

Focused regression rerun after replacing identifying test profile details: `test_cv_education_calendar_kanban.py` - **5 passed**. Test profiles now use synthetic names, contact details, schools, and employers.

## Integration status

| Integration | Status |
|---|---|
| LinkedIn search planning and card parsing | Fixture verified. Public retrieval is opt-in and disabled by default. No live LinkedIn response was checked. |
| ATS and remote-board scrapers | Mocked fixture coverage only. No live feed availability or exhaustive pagination is claimed. |
| Gmail draft preparation | Draft contract tested with a fake transport. OAuth/SMTP delivery and attachment acceptance need external credentials and were not verified. |
| Telegram | Not configured or live verified. |
| AI providers | Offline groundedness and deterministic behavior verified. No live model call was made. |
| SQLite persistence | Fresh migration verified. A populated-data upgrade/backup-and-restore journey was not run. |
| PostgreSQL | Not verified in this environment. |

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
