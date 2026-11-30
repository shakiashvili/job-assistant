# TalentFlow AI

Multi-industry job discovery, grounded bilingual CV studio, application tracker, and Georgia remote B2B workspace built with **FastAPI**, **SQLModel / SQLAlchemy + Alembic**, **React 18 + TypeScript**, **Tailwind CSS**, **Gemini / OpenRouter**, and a **Chrome Extension (Manifest V3)**.

---

## What It Does

- **Full Bilingual App (English + ქართული):** Persistent global `LanguageProvider` with an **EN / ქარ** navbar switcher synced across Dashboard (including Workspace Menu, Conversion Funnel & Bottlenecks), Discovery, Tracker, CV Studio, Interview Copilot, Profile Vault, and Action Plans.
- **Candidate Profile Vault, LinkedIn Profile Optimizer (EN/KA) & Telegram Alerts:** Manual or preview-reviewed `.pdf`/`.docx`/`.md`/`.txt` import (`merge`/`replace`/`skip`), editable **ქართული პროფილი (KA)**, graduate **Education** fields (**Faculty**, **Thesis**, **Coursework**, **Student/Recent Grad**), **Skill Verification Tiers**, truth-locked **LinkedIn Profile Optimizer** (`POST /api/profile/optimize-linkedin` — 3 headlines, About, Featured Projects, Top 15 Skills, defaulting to English for IT/Tech profiles with EN/KA toggle for all sectors), and **Telegram Instant Vacancy & Interview Alerts** (`/api/notifications/telegram/*`).
- **Async Multi-Portal Job Discovery (23 Server-Side Portals + 20 Sectors + Strict Zero-CV & Foreign Geo-Gates):**
  - **Strict Zero-CV Onboarding Gate:** `GET /api/jobs` returns `requires_profile: true` and zero vacancies until the user uploads a CV or completes their Profile Vault, preventing stale or cross-domain listings.
  - **Universal Dual-Track & Crossover Matching + Hard Negative Profession Gate:** Covers **20 professional domains** (including Real Estate, Sales/Telesales/CRM, Medical/Rehab/Pharma Sales, Finance, HR, IT, Public Sector) with bidirectional EN ↔ KA academic degree/faculty/coursework alignment, strict separation of spoken languages from technical skills, and hard rejection of unrelated professions (e.g., Teacher, QA/Developer, Accountant, Lawyer, Driver, Chef).
  - **Strict Foreign Geo-Filtering (`djinni.co`, `dou.ua`, `justjoin.it`):** Blocks foreign office-only and local-residency-only roles (Warsaw/Kyiv/Lviv offices, Poland/Ukraine/EU-resident-only) while keeping `headhunter.ge` (`area=28`) scoped to Georgia and surfacing clear `Georgia Local`, `Global Remote`, and `Europe Remote` eligibility badges across all 23 grouped portals: `jobs.ge`, `hr.ge`, `hr.gov.ge`, `headhunter.ge`, `studentjob.ge`, `jobs.ss.ge`, `myjobs.ge`, `ge_direct_careers` (TBC, BOG, Space, Credo, Magti, Silknet, Adjara Group, Evex), `remotive.com`, `himalayas.app`, `remoteok.com`, `weworkremotely.com`, `wellfound.com`, `djinni.co`, `dou.ua`, `justjoin.it`, `greenhouse.io`, `lever.co`, `ashbyhq.com`, `workable.com`, `smartrecruiters.com`, `recruitee.com`, `bamboohr.com`.
  - **Vacancy Trust & Ghost-Job Detector:** Scores every vacancy (0–100) for posting age, employer reputation, salary/JD transparency, free-webmail/scam red flags, and renders quick-verify links (LinkedIn, Glassdoor, Georgian Business Registry `enreg.reestri.gov.ge`).
  - **Explainable Match & Role-Specific Practical AI Action Plans (EN / ქართული):** Every discovery card and Chrome Extension panel surfaces exact gate diagnostics (`Seniority`, `Discipline`, `Language` from `matching/gates.py`), matched skills, and 1-click `△ <Skill> +Plan` buttons wired to `POST /api/action-plans/add-skill`. Action Plans (`POST /api/profile/generate-action-plan`) pair domain skill-gap roadmaps with **Role-Specific Practical AI Upskilling** tracks across all sectors (Sales, Finance, HR, Marketing, Healthcare, Hospitality, Logistics, Legal, IT) and 1-click **Mark Completed & Add to Verified Skills** promotion (`POST /api/action-plans/{id}/complete-and-verify`).
  - **Daily 09:00 AM Job Digest Alerts (Email / Telegram Bot / In-App):** Evaluates **all suitable vacancies across Direct, Adjacent, and Public Sector tiers** (or optional Saved Searches only), reports exact **Match %**, **Mismatch/Gap %**, matched skills, and **missing skills**, tracks every delivered vacancy in `digest_delivery_logs` so jobs are **never resent**, appends a compact **yesterday reminder** for unapplied roles, automatically **hides & excludes vacancies past the Discovered phase** (`Applied`, `HR Screening`, `Technical Interview`, `Assessment`, `Offer`, `Rejected`) from both **Job Discovery** and **Email/Telegram digests** (matched by job ID or URL), and still sends a clear status notice when 0 new vacancies were found (`POST /api/saved-searches/send-digest`, `GET /api/saved-searches/digest-schedule`). Auto-runs daily at `09:00 Asia/Tbilisi` while the backend is running, or standalone via `python -m app.services.digest_scheduler` (Windows Task Scheduler / cron).
  - LinkedIn & authenticated ATS portals are supported strictly via the user's own browser using the Chrome Extension (`extension/`). See [docs/DECISIONS.md](docs/DECISIONS.md).
- **Chrome Extension Copilot (Manifest V3):**
  - Shared, unit-tested portal DOM extractors (`extension/shared/extractors.js`, tested in Vitest against `jobs.ge`, `hr.ge`, `headhunter.ge`, `linkedin.com`, and Greenhouse HTML fixtures).
  - **Duplicate-Application & Already-Applied CV Lock** (`GET /api/extension/check-url` & `POST /api/extension/prepare-application`): detects already-tracked jobs by canonical URL (`jobs.ge` `/ge/` & `/en/`) or fuzzy `(company, role)` match, locks duplicate CV generation when already applied (with 1-click **Download Sent CV**, inline **Quick Stage Switcher** updating Kanban stages directly from the job page, and explicit override only if needed).
  - **Editable Cover Letter, 1-Click Copy & Quick Tracker Jump:** edit your tailored cover letter with live word/character count before copying or clicking **Open Gmail Draft & Mark Applied**, plus a header **📊 Tracker** button to jump straight to your Kanban board.
  - **1-Click "Open Gmail Draft & Mark Applied"** (`POST /api/extension/prepare-gmail-draft`) pre-filling recipient email, subject, cover letter, attaching the tailored `.pdf`/`.docx` CV in Gmail Drafts (or Gmail Compose fallback), and atomically marking the role `APPLIED` on the Kanban board.
  - Native `chrome.downloads` support for tailored `.pdf` and `.docx` CVs (`GET /api/extension/download-cv/{filename}`).
- **Grounded Responsive Bilingual CV Studio (EN / KA / Auto):** Modular document renderers (`backend/app/services/cv_renderers/{docx,pdf,html}_renderer.py`) generate single-column ATS PDF (ReportLab, Sylfaen/DejaVu Unicode fonts), Word (`.docx`), and HTML CVs plus standalone `.docx`/`.pdf` Cover & Motivational Letter exports (`POST /api/resumes/export-letter`), mobile/tablet Editor/Live Preview tabs, vacancy-driven auto-language detection (`auto` with manual EN/KA override), partial-LLM preservation, full inline editing, and automated `pypdf` ATS checks (`GET /api/cv-versions/{id}/ats-check`). Zero-fabrication rules, Georgian cliché hygiene, and specialized tool verification are checked offline by the **42-case multi-industry & graduate golden evaluation harness** (`backend/evals/eval_runner.py`).
- **Database Auto-Healing, Resilience & Application Security (`alembic` head `b2e7a91d4c31`):**
  - **Self-Healing Startup & CORS-Safe Errors:** `init_db()` runs Alembic upgrades + idempotent SQLite schema column auto-healing; global exception & middleware handlers always preserve CORS headers; frontend `apiFetch` enforces `15s`/`60s` `AbortController` timeouts and exponential-backoff GET retries.
  - **Per-User AI Rate Limiting & Persistent Refresh Token Rotation:** AI endpoints enforce per-user minute rate limits (`429` + `Retry-After`); `refresh_token_sessions` enforces `jti` rotation on `/api/auth/refresh`, revokes session families on replay detection or logout, and keeps access JWTs strictly in module memory.
  - **Defense-in-Depth Headers, SSRF & Upload Guards:** Global `Content-Security-Policy` response header, sandboxed CV preview iframe (`sandbox=""`), admin-only `/api/metrics` and detailed `/api/health` diagnostics, strict `http://`/`https://`/`mailto:` contact URI allowlist, `.docx` zip-bomb & path-traversal validation (`<= 25 MB`, `<= 500` entries), and DNS-validated IP pinning (with `Host` + TLS SNI preservation) for outbound vacancy fetches.
- **8-Stage Hiring Lifecycle Kanban, AI Interview Copilot, Take-Home Assessments, CRM & Offer Comparator:**
  - **8 Kanban Stages:** `Discovered`, `Applied`, `HR Screening`, `Assessment / Case`, `Technical / Role Interview`, `Cultural Fit / Final Round`, `Offer`, `Rejected` with contextual Stage Action Banners, **5+ Day Stale-Application Follow-Up Banner**, **Rejection Post-Mortem Drawer** (feedback email + push gaps to `SkillActionPlan`), **Offer & Negotiation Helper + Side-by-Side Offer Comparator** (Georgia 20%+2% vs 1% IE B2B), and **Weekly Momentum Goal Ring + 6-Stage Hiring Conversion Funnel**.
  - **AI Interview Copilot:** 5 stage playbooks (EN/KA), Pre-Interview Company & Role Dossier, previous-round continuity notes, **Gemini AI Mock Coach** (4-axis rubric, follow-up probe, grounded rewrite), **Web Speech API voice-to-text + 60–90s pacing timer + WPM**, glossary & interviewer questions, and **1-Page Printable PDF Cheat Sheet** (`GET /api/applications/{id}/interview-cheat-sheet.pdf`).
  - **Take-Home Assessment Copilot & Networking CRM:** AI task breakdown + draft rubric review + Calendar deadline sync (`/api/applications/{id}/assessments/*`), plus Recruiter/Referral CRM with LinkedIn Hiring Manager/Alumni links and AI outreach generator (`/api/contacts/*`).
  - **Google OAuth (`gmail.readonly` + `calendar.events`), Dual-Event Calendar & Live ATS Heatmap:** Automatic T-24h 45m prep reminder blocks in user's IANA timezone, Gmail reply interview-slot & Meet/Zoom link extraction, plus **Live ATS Match Score & Keyword Heatmap** (`POST /api/cv-versions/{id}/match-score`) and **CV A/B Callback Analytics** (`GET /api/cv-versions/analytics/ab`).
  - **Chrome Extension (v3.2.0):** Extended extractors & autofill for Workday, Ashby, Workable, SmartRecruiters, BambooHR, Recruitee, and `hr.gov.ge` Georgian civil-service forms with zero `.innerHTML` DOM construction.
- **Georgia Remote B2B Hub (Feature-Flagged via `ENABLE_B2B_HUB`):** Compares Georgian Tax Code Article 90 (1% up to 500,000 GEL / 3% above threshold, informational only — not tax advice) against standard employment, live/fallback NBG FX rates, and a DST-aware Tbilisi (`UTC+4`) overlap matrix.
- **Hardened AI Gateway & Typed Contracts:** Structured Pydantic schemas with retry-once + fallback telemetry, versioned prompt templates (`backend/app/prompts/`), PII redaction, nonce-delimited untrusted input wrapping, per-user daily token budget, optional explicit third-party AI consent (`docs/AI_SAFETY_AND_CONSENT.md`), and OpenAPI-generated TypeScript types (`backend/scripts/generate_openapi_types.py` → `frontend/src/types/openapi.generated.d.ts`).

---

## Quickstart

### Prerequisites
- **Python 3.12+**
- **Node.js 20+** and **npm**

### 1. Configure Environment (Optional)
```bash
cp backend/.env.example backend/.env
```
Key variables in `backend/.env` (never commit `.env`):
- **Core / AI:** `SECRET_KEY`, `DATABASE_URL`, `GEMINI_API_KEY` (or `OPENROUTER_API_KEY`), `ENABLE_B2B_HUB=true`, `AI_DAILY_TOKEN_BUDGET_PER_USER=250000`, `AI_THIRD_PARTY_CONSENT_REQUIRED=false`.
- **Gmail Drafts, Reply Sync & Digest Emails:** Enable 2-Step Verification + IMAP in Gmail, generate a 16-character [App Password](https://myaccount.google.com/apppasswords), and set:
  ```env
  SMTP_HOST=smtp.gmail.com
  SMTP_PORT=465
  GMAIL_USER=your.email@gmail.com
  GMAIL_APP_PASSWORD=xxxx xxxx xxxx xxxx
  ```
  *(Optional Google OAuth2 for multi-user Gmail & Calendar: `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI`.)*
- **Telegram Bot & Daily 09:00 AM Digest Scheduler:** Create a bot via `@BotFather`, send `/start` to your bot, get your Chat ID via `@userinfobot`, and set in `backend/.env`:
  ```env
  TELEGRAM_BOT_TOKEN=123456789:your_bot_token
  TELEGRAM_DEFAULT_CHAT_ID=your_numeric_chat_id
  DAILY_DIGEST_ENABLED=true
  DAILY_DIGEST_HOUR=9
  DAILY_DIGEST_MINUTE=0
  DAILY_DIGEST_TIMEZONE=Asia/Tbilisi
  ```
  *Note:* The built-in scheduler runs automatically whenever the backend server is up (and catches up once per day if started after `09:00`). To deliver digests on Windows even when the web app is closed, schedule `python -m app.services.digest_scheduler` (working directory: `backend/`) at `09:00` in **Windows Task Scheduler** (or a cloud cron job).

### 2. Start Backend (`:8000`)
```bash
cd backend
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

### 3. Start Frontend (`:5173`)
```bash
cd frontend
npm install
npm run dev -- --host 127.0.0.1 --port 5173
```

### 4. Load Chrome Extension (Optional)
Open `chrome://extensions/`, enable **Developer mode**, click **Load unpacked**, and select `extension/`.

### 5. Gmail, Google Calendar, Email OTP & Telegram Bot Integrations
- **Gmail Integration (Drafts, Direct Send & Reply Scanning):** Connect Google OAuth (`GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` in `backend/.env`) for direct Gmail API drafts, direct application emails with attached PDF/DOCX CVs, and **Scan Gmail Replies** stage detection; or configure local `GMAIL_USER` + 16-character `GMAIL_APP_PASSWORD` for SMTP sending (zero-config `.eml` draft download works out of the box).
- **Google Calendar Integration:** Schedule interviews from any Kanban card with automatic **T-24h AI Prep Reminder** dual events when Google OAuth is connected, or 1-click Google Calendar template links + downloadable `.ics` files without OAuth.
- **Daily Job Digest Alerts (Email HTML & Telegram HTML, EN / ქართული):** Per-user DB preferences (`GET/PUT /api/saved-searches/digest-settings`) deliver strictly fresh, deduplicated vacancies (deduped by job ID, normalized URL, and `(company, title)`) with exact yesterday-only reminders, match/gap analytics, and Telegram bot commands (`/start`, `/today`, `/interviews`, `/help` via `POST /api/notifications/telegram/webhook`).
- **CV Studio AI Optimizer & Bilingual UI:** Full English + Georgian (`ქართული`) interface with truth-locked `POST /api/cv-versions/{id}/ai-optimize`, clickable CV A/B Callback Analytics, and authenticated Kanban PDF CV download/auto-generation.

---

## Verification & CI Gates

```bash
# Backend lint, typecheck, offline golden eval, tests & coverage floor (>=75%)
cd backend
pip install -r requirements-dev.txt
ruff check app tests evals
mypy app/services app/db app/routers
python -m evals.eval_runner
pytest tests ../tests/non_functional/test_security.py -q --cov=app --cov-fail-under=75

# Docker / Render Deployment
# Both root Dockerfile and backend/Dockerfile include /api/health HEALTHCHECK and entrypoint.sh
# Configure WEB_CONCURRENCY=2+ with PostgreSQL + external worker (keep WEB_CONCURRENCY=1 for SQLite).

# Frontend lint, typecheck, unit tests & production build
cd ../frontend
npm run lint
npx tsc --noEmit
npm test
npm run build
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/DECISIONS.md](docs/DECISIONS.md), and [docs/AI_SAFETY_AND_CONSENT.md](docs/AI_SAFETY_AND_CONSENT.md) for architecture details and trade-offs.
