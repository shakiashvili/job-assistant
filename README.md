# TalentFlow AI

Read [RELEASE_NOTES.md](RELEASE_NOTES.md) before upgrading. The historical implementation and verification reports describe the previous archive.

Multi-industry job discovery, grounded bilingual CV studio, application tracker, and Georgia + Global Remote B2B career workspace built with **FastAPI**, **SQLModel / SQLAlchemy + Alembic**, **React 18 + TypeScript**, **Tailwind CSS**, **Gemini / OpenRouter**, and a **Chrome Extension (Manifest V3)**.

---

## What It Does

- **Full Bilingual App (English + ქართული):** Persistent global `LanguageProvider` with an **EN / ქარ** navbar switcher synced across Dashboard (including Workspace Menu, Conversion Funnel & Bottlenecks), Discovery, Tracker, CV Studio, Interview Copilot, Profile Vault, B2B Search Hub, and Action Plans.
- **Full CV Parsing (`.pdf` / `.docx` / `.md` / `.txt`) & Candidate Profile Vault:**
  - Extracts and persists all core profile fields with profile-based generation and review: full name, email, phone, city/country, LinkedIn/GitHub/portfolio URLs, summary, target job titles, seniority level, total years of experience, hard & soft skills, spoken languages (strictly separated from technical skills), work history, education (including **Faculty**, **Thesis**, **Coursework**, **Student/Recent Grad**), certifications, and projects — supporting both English and Georgian (`უნარები`, `სამუშაო გამოცდილება`, `განათლება`, `სერტიფიკატები`, `ენები`, `შეჯამება`) headings.
  - Editable **Target Markets & Work Modes** (`Georgia Onsite/Hybrid`, `Remote from Georgia`, `EU/EMEA Remote`, `US/Global Remote`), **Employment & Contract Types** (`Full-Time`, `Part-Time`, `Contractor / B2B`, `Freelance`), target salary (GEL/EUR/USD), and **AI Search Queries (EN / KA / Negative Keywords)** with clickable **Missing Fields** jump-to-tab pills and preview-reviewed import (`merge`/`replace`/`skip`).
- **Async Multi-Portal Job Discovery (24 Registered Sources + 20 Sectors + Ghost/30-Day Exclusion & Seniority Filters):**
  - **Strict Zero-CV Onboarding Gate:** `GET /api/jobs` returns `requires_profile: true` and zero vacancies until the user uploads a CV or completes their Profile Vault, preventing stale or cross-domain listings.
  - **Automatic Ghost-Job & >30-Day Active Exclusion:** Listings flagged as `GHOST_RISK` (scam/upfront-fee/blacklisted/vague ghost postings) and vacancies active for **more than 30 days** (likely already hired) or past their deadline are automatically excluded from both **Job Discovery** (`GET /api/jobs`) and **Daily Email/Telegram Digests** across all tiers and seniority levels.
  - **Full Career-Ladder Seniority Filters (`Intern`, `Junior`, `Middle`, `Junior + Middle`, `Senior`, `Lead / Principal+`):** First-class quick-filter pills and API filters (`experience_level=intern|junior|middle|junior_mid|senior|lead`) combining title word-boundary matching (EN + KA), structured `experience_min_years`, and JD year ranges — preventing Senior/Lead/Principal roles from leaking into Junior or Middle searches, while supporting Lead / Principal / Head / Director / Executive searches.
  - **Geo-Eligibility & Contract Type Badges:** Every vacancy displays source portal provenance, clickable direct URL, **Geo-Eligibility** (`Tbilisi / Georgia Onsite`, `Georgia Hybrid`, `Remote (Georgia)`, `Remote (EU/EMEA)`, `Remote (US/Global B2B)`, or `Geo-Restricted`), **Employment / Contract Type** (`Full-Time`, `Part-Time`, `Contractor / B2B`, `Freelance`, `Internship`), and **Seniority Band** (`Intern`, `Junior`, `Middle`, `Senior`).
  - **Strict Foreign Geo-Filtering (`djinni.co`, `dou.ua`, `justjoin.it`):** Blocks foreign office-only and local-residency-only roles while keeping `headhunter.ge` (`area=28`) scoped to Georgia across registered sources: `jobs.ge`, `hr.ge`, `hr.gov.ge`, `headhunter.ge`, `studentjob.ge`, `jobs.ss.ge`, `myjobs.ge`, `ge_direct_careers` (TBC, BOG, Space, Credo, Magti, Silknet, Adjara Group, Evex), `remotive.com`, `himalayas.app`, `remoteok.com`, `weworkremotely.com`, `wellfound.com`, `djinni.co`, `dou.ua`, `justjoin.it`, `greenhouse.io`, `lever.co`, `ashbyhq.com`, `workable.com`, `smartrecruiters.com`, `recruitee.com`, `bamboohr.com`.
  - **4-Strategy LinkedIn Boolean & Google X-Ray Search Hub:** `GET /api/jobs/linkedin-boolean-queries` + `B2BMarketHub` generate tailored role-agnostic Boolean queries and Google X-Ray ATS searches (`site:linkedin.com/jobs/view`, `site:boards.greenhouse.io`, `site:jobs.lever.co`, `site:jobs.ashbyhq.com`) across 4 strategies — **1. Tbilisi / Georgia (Onsite, Hybrid & Local Remote)**, **2. Remote EU / EMEA**, **3. Remote US / Global B2B & Contractor/EOR**, and **4. Part-Time / Freelance** — alongside direct Georgian portal links (`jobs.ge`, `hr.ge`, `headhunter.ge`) and **Quick Import Vacancy URL** (`POST /api/audit-job` → AI Score → Save to Tracker).
  - **Explainable Match & Full-CV AI Skill Action Plans (EN / ქართული):** Surfaces exact gate diagnostics (`Seniority`, `Discipline`, `Language` from `matching/gates.py`), matched/missing skills, 1-click `△ <Skill> +Plan`, and **Full-CV + Market Demand AI Roadmaps** (`plan_service.py` sends full work history, projects, education, seniority, target markets, raw CV excerpt, and live market vacancy gaps so AI recommends genuinely high-demand missing skills with `why_demanded` rationales and 1-click **Mark Completed & Add to Verified Skills** promotion).
  - **Daily 09:00 AM Job Digest Alerts (Email / Telegram Bot / In-App):** Evaluates fresh (`<= 30 days`), non-ghosted vacancies across Direct, Adjacent, and Public Sector tiers (or optional Saved Searches honoring `experience_level`), reports Match %, Mismatch/Gap %, Work Mode / B2B Contract / Geo-Eligibility badges, matched & missing skills, deduplicates via `digest_delivery_logs`, hides vacancies past the Discovered phase, and runs daily at `09:00 Asia/Tbilisi` (or standalone via `python -m app.services.digest_scheduler`).
- **LinkedIn Profile Optimization Studio (EN / KA + `.md` & `.docx` Export):**
  - Truth-locked `POST /api/profile/optimize-linkedin` generates **4 market-tailored headlines** (`local_georgia`, `remote_eu_emea`, `remote_us_global_b2b`, `part_time_or_pivot`), rewritten About section, grounded **Experience Bullet Upgrades** (zero fabricated metrics), **Top 15 Skills & Keyword Gap List**, and a **Profile Visibility & Open-to-Work Checklist**, with one-click copy and `.md` / `.docx` export (`POST /api/profile/optimize-linkedin/export`).
- **Grounded Responsive Bilingual CV & Cover Letter Studio (EN / KA / Auto):**
  - Modular document renderers (`backend/app/services/cv_renderers/{docx,pdf,html}_renderer.py`) generate single-column ATS PDF (ReportLab, Sylfaen/DejaVu Unicode fonts), Word (`.docx`), and HTML CVs plus standalone `.docx`/`.pdf` Cover & Motivational Letter exports (`POST /api/resumes/export-letter`). For **international remote roles outside Georgia (EU/EMEA/US/Global)**, both the **CV header/summary** (`Remote B2B / EOR Ready (UTC+4)`) and **Cover Letter / Email Body** automatically include remote-from-Georgia timezone overlap and proactively propose/ask about a **B2B / Independent Contractor or EOR (Deel/Remote.com)** contract setup. Includes full inline editing and automated `pypdf` ATS checks (`GET /api/cv-versions/{id}/ats-check`).
  - Zero-fabrication rules, Georgian cliché hygiene, and specialized tool verification are checked offline by the **42-case multi-industry & graduate golden evaluation harness** (`backend/evals/eval_runner.py`).
- **8-Stage Hiring Lifecycle Kanban, AI Interview Copilot & Mock Coach, Take-Home Assessments, CRM & Offer Comparator:**
  - **8 Kanban Stages & Full Card Persistence:** `Discovered`, `Applied`, `HR Screening`, `Assessment / Case`, `Technical / Role Interview`, `Cultural Fit / Final Round`, `Offer`, `Rejected` with full card editing & DB persistence (company, role, stage, expected/offered salary, recruiter contact, follow-up date, interview schedule, notes), contextual Stage Action Banners, **5+ Day Stale-Application Follow-Up Banner**, **Rejection Post-Mortem Drawer**, **Offer & Negotiation Helper + Side-by-Side Offer Comparator** (Georgia 20%+2% vs 1% IE B2B), and **Weekly Momentum Goal Ring + 6-Stage Hiring Conversion Funnel**.
  - **AI Interview Copilot, Interactive Voice Coach & Quick Prep from Pasted JD:** 5 stage playbooks (EN/KA), Pre-Interview **Company & Role Dossier**, Remote-from-Georgia (`UTC+4`) & B2B Contractor/Rate HR screening questions, **Quick Interview Prep from Pasted JD** (`POST /api/applications/prepare-interview-from-jd`), **AI Mock Coach** with `/10` and `/100` 4-axis rubric scoring (`Accuracy`, `STAR`, `Clarity`, `Conciseness`), **Interactive Voice Coach** (AI question read-aloud TTS, append-safe Web Speech dictation with live interim captions, mic error guidance, WPM speed indicator, EN/KA filler-word counter, and live STAR signal checklist), and **1-Page Printable PDF Cheat Sheet** (`GET /api/applications/{id}/interview-cheat-sheet.pdf`).
  - **Take-Home Assessment Copilot & Networking CRM:** AI task breakdown + draft rubric review + Calendar deadline sync (`/api/applications/{id}/assessments/*`), plus Recruiter/Referral CRM (`/api/contacts/*`).
- **Chrome Extension Copilot (Manifest V3, v3.2.0):**
  - Shared, unit-tested DOM extractors (`extension/shared/extractors.js`) for `jobs.ge`, `hr.ge`, `headhunter.ge`, `hr.gov.ge`, `linkedin.com`, Greenhouse, Workday, Ashby, Workable, SmartRecruiters, BambooHR, and Recruitee with zero `.innerHTML` DOM construction.
  - Duplicate-application & already-applied CV lock, editable cover letter, Gmail draft preparation, and native `chrome.downloads` for tailored `.pdf`/`.docx` CVs. Draft creation does not mark an application submitted. See [docs/DECISIONS.md](docs/DECISIONS.md).
- **Georgia Remote B2B Hub (Feature-Flagged via `ENABLE_B2B_HUB`):** Compares Georgian Tax Code Article 90 (1% up to 500,000 GEL / 3% above threshold, informational only — not tax advice) against standard employment, live/fallback NBG FX rates, and a DST-aware Tbilisi (`UTC+4`) overlap matrix.
- **Database Auto-Healing, Resilience & Application Security (`alembic` head `e213005bb012`):**
  - Self-healing startup (`init_db()` runs Alembic upgrades + SQLite column auto-healing), per-user AI rate limiting (`429` + `Retry-After`), persistent `refresh_token_sessions` `jti` rotation & replay revocation, global CSP header, sandboxed CV preview iframe, `.docx` zip-bomb & path-traversal validation, DNS-pinned SSRF guard, PII redaction, and OpenAPI-generated TypeScript types (`backend/scripts/generate_openapi_types.py` → `frontend/src/types/openapi.generated.d.ts`).

---

## LinkedIn, Saved Jobs & Submission Safety

- LinkedIn guest search is disabled by default (`ENABLE_LINKEDIN_PUBLIC_SCRAPE=false`). Personalized LinkedIn search links remain available; use the extension on a supported listing or paste the vacancy URL and job description into the web audit form when public retrieval is unavailable.
- The LinkedIn request budget is controlled by `LINKEDIN_QUERY_BUDGET` (default `6`, bounded to 1–20). The default LINKEDIN_SEARCH_MODE=remote_b2b selects remote contractor searches only. Set LINKEDIN_SEARCH_MODE=mixed to include local Georgia, EMEA, worldwide B2B and part-time/freelance searches. The browser hub lets you switch between strict and broader links independently. Card query filters are not treated as evidence of a job's location, work mode, or contract type. Missing listing details remain unknown.
- Bookmarks are durable in the Saved Jobs list and are also shown in the Tracker's Saved opportunities section. A failed saved-job fetch shows a retry action.
- Creating or opening a Gmail draft never marks an application as submitted, including requests from older extension versions. Confirm the actual submission separately in the Tracker.
- Scheduled digests use enabled channels one at a time, retry channels without a success record, and honor saved searches by default. Telegram alerts leave missing work mode and employment values unknown.
- Gmail, Telegram, AI providers, and live job-board responses require their respective credentials and provider access. Offline unit tests do not verify live provider access. Do not treat a role as Georgia-eligible or B2B unless the listing itself supplies supporting evidence.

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
- **Gmail Drafts, Direct Send & Reply Sync:**
  - **Recommended (Google OAuth2 for Gmail + Google Calendar):** `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI`.
  - **Alternative (Gmail SMTP / App Password):** Enable 2-Step Verification + IMAP in Gmail, generate a 16-character [App Password](https://myaccount.google.com/apppasswords), and set:
    ```env
    SMTP_HOST=smtp.gmail.com
    SMTP_PORT=465
    GMAIL_USER=your.email@gmail.com
    GMAIL_APP_PASSWORD=xxxx xxxx xxxx xxxx
    ```
    *(Email dispatch modal shows live Gmail OAuth/SMTP status and exact missing variables; zero-config `.eml` download and `.ics` calendar export with browser IANA timezone work out of the box.)*
- **Telegram** Configure TELEGRAM_BOT_TOKEN and TELEGRAM_WEBHOOK_SECRET. Register the matching webhook secret at the bot provider for the public HTTPS endpoint /api/notifications/telegram/webhook. In the profile panel request a code, send the displayed command privately to your bot within ten minutes, then check status. Choose channels in Jobs. The scheduler defaults to 09:00 Asia/Tbilisi.
- **Watchlist** Open Jobs → Employer watchlist and paste a public Greenhouse, Lever or Ashby board URL. For bulk entry paste CSV with provider,slug,label columns. Review rows before adding. Check now tests the connection using your saved profile. The background worker checks successful subscriptions every six hours.
- **Remote contracts** Open More → Remote & B2B for strict search links. In Jobs enable B2B Remote Contracts. Verify employer residency requirements separately.
- **Letters** Open a saved version in CV Studio. Draft from saved CV previews a letter. Review before replacing editor text and saving. No email is sent.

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
npm ci
npm run dev -- --host 127.0.0.1 --port 5173
```

### 4. Load Chrome Extension (Optional)
Open `chrome://extensions/`, enable **Developer mode**, click **Load unpacked**, and select `extension/`.

---

## Verification & CI Gates

```bash
# Backend lint, typecheck, offline 42-case golden eval, Alembic migration check, tests & coverage floor (>=75%)
cd backend
pip install -r requirements-dev.txt
ruff check app tests evals
mypy app/services app/db app/routers
python -m evals.eval_runner
alembic upgrade head
pytest tests ../tests/non_functional/test_security.py -q --cov=app --cov-fail-under=75

# Regenerate OpenAPI TypeScript contract types after API schema changes
python scripts/generate_openapi_types.py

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

Build a clean source ZIP (excludes local data, environment secrets, installed packages, and build caches):

```bash
python backend/scripts/package_release.py
```

See [release and migration notes](REVIEWED_RELEASE.md) and [verification results](VERIFICATION_RESULTS.md).

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/DECISIONS.md](docs/DECISIONS.md), and [docs/AI_SAFETY_AND_CONSENT.md](docs/AI_SAFETY_AND_CONSENT.md) for architecture details and trade-offs.
