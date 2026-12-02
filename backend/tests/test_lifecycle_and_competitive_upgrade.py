import asyncio
import uuid
from datetime import timedelta

from fastapi.testclient import TestClient
from sqlmodel import Session

from app.db.database import engine, init_db
from app.db.models import User, utc_now
from app.main import app
from app.services.ats_checker import score_cv_against_jd
from app.services.auth_service import create_access_token, hash_password
from app.services.company_validator import company_validator
from app.services.gmail_service import GMAIL_SCOPES, gmail_service
from app.services.gmail_sync_service import extract_interview_signals
from app.services.scrapers.georgian_direct_careers_scraper import georgian_direct_careers_scraper
from app.services.scrapers.myjobs_ge_scraper import myjobs_ge_scraper
from app.services.scrapers.remote_b2b_scrapers import weworkremotely_scraper
from app.services.scrapers.ss_jobs_scraper import ss_jobs_scraper
from app.services.scrapers.studentjob_ge_scraper import studentjob_ge_scraper
from app.services.telegram_service import telegram_service

client = TestClient(app)


def _create_user_headers(prefix: str) -> tuple[int, dict[str, str]]:
    init_db()
    email = f"{prefix}_{uuid.uuid4().hex[:8]}@talentflow.test"
    with Session(engine) as session:
        user = User(
            email=email,
            hashed_password=hash_password("StrongPass123!"),
            full_name=f"{prefix.title()} User",
            is_active=True,
            is_admin=False,
        )
        session.add(user)
        session.commit()
        session.refresh(user)
        uid = int(user.id or 0)
        token = create_access_token({"sub": user.email, "user_id": uid, "is_admin": False})
    return uid, {"Authorization": f"Bearer {token}"}


def test_google_oauth_scopes_and_dual_event_calendar_and_signal_extraction():
    assert "https://www.googleapis.com/auth/gmail.readonly" in GMAIL_SCOPES
    assert "https://www.googleapis.com/auth/calendar.events" in GMAIL_SCOPES

    # Calendar fallback payload includes IANA timezone & opt-in invite_recruiter=False
    res = gmail_service.create_calendar_event(
        summary="Interview: QA Engineer at TBC Bank",
        start_iso=(utc_now() + timedelta(days=2)).isoformat(),
        duration_minutes=45,
        time_zone="Asia/Tbilisi",
        invite_recruiter=False,
        create_prep_reminder=True,
        user=None,
    )
    assert res["created_in_google_calendar"] is False
    assert "google.com/calendar/render" in res["google_calendar_template_url"]
    assert res["start_iso"]

    # Gmail reply signal extractor detects meeting link, datetime, and round type
    signals = extract_interview_signals(
        subject="Technical Interview Invitation - Python Backend",
        body=(
            "Hi! We would like to invite you to a Technical Interview on 2026-12-10 15:30. "
            "Join via https://meet.google.com/abc-defg-hij"
        ),
    )
    assert signals["detected_meeting_link"] == "https://meet.google.com/abc-defg-hij"
    assert signals["detected_round_type"] == "TECH_INTERVIEW"
    assert signals["detected_interview_datetime"] == "2026-12-10 15:30"


def test_eight_stage_lifecycle_interview_copilot_assessments_crm_offers_and_isolation():
    _uid1, h1 = _create_user_headers("lifecycle_a")
    _uid2, h2 = _create_user_headers("lifecycle_b")

    # 1. Create application in Assessment / Case stage
    r_app = client.post(
        "/api/applications",
        headers=h1,
        json={
            "company": "TBC Bank",
            "role": "Junior Business Analyst",
            "url": "https://jobs.ge/ge/?view=jobs&id=999001",
            "portal": "jobs.ge",
            "status": "Assessment / Case",
            "salary_estimate": "3500 GEL",
            "notes": "HR screen went great; SQL + Excel case study next.",
        },
    )
    assert r_app.status_code == 200, r_app.text
    app_data = r_app.json()
    app_id = app_data["id"]
    assert app_data["status"] == "Assessment / Case"

    # 2. Move to Technical / Role Interview & verify AI Interview Copilot (EN + KA + PDF Cheat Sheet + Mock Coach)
    r_upd = client.patch(f"/api/applications/{app_id}", headers=h1, json={"status": "Technical / Role Interview"})
    assert r_upd.status_code == 200
    assert r_upd.json()["status"] == "Technical / Role Interview"

    r_prep = client.post(
        f"/api/applications/{app_id}/prepare-interview",
        headers=h1,
        json={"round_type": "TECH_INTERVIEW", "language": "ka", "force_refresh": True},
    )
    assert r_prep.status_code == 200, r_prep.text
    brief = r_prep.json()
    assert brief["round_type"] == "TECH_INTERVIEW"
    assert brief["language"] == "ka"
    assert isinstance(brief["company_dossier"], dict) and len(brief["company_dossier"]) >= 1
    assert brief["stage_playbook"]
    assert len(brief["predicted_questions"]) >= 5
    assert len(brief["technical_glossary"]) >= 1
    assert len(brief["follow_up_questions"]) >= 1

    # Mock Coach evaluation returns 4-axis rubric + probe + stronger rewrite
    first_q = brief["predicted_questions"][0]
    r_mock = client.post(
        f"/api/applications/{app_id}/interviews/{brief['round_id']}/mock-answer",
        headers=h1,
        json={
            "question_id": first_q["id"],
            "answer_text": (
                "During my university project I analyzed 12,000 retail rows using SQL and Excel, "
                "built a KPI dashboard, and reduced reporting turnaround by 35%."
            ),
            "language": "en",
        },
    )
    assert r_mock.status_code == 200, r_mock.text
    ev = r_mock.json()["evaluation"]
    assert "rubric_scores" in ev
    assert ev["followup_probe"]
    assert ev["stronger_rewrite"]

    # 1-page printable PDF Cheat Sheet
    r_pdf = client.get(
        f"/api/applications/{app_id}/interview-cheat-sheet.pdf?round_type=TECH_INTERVIEW&language=ka",
        headers=h1,
    )
    assert r_pdf.status_code == 200
    assert r_pdf.headers["content-type"].startswith("application/pdf")
    assert r_pdf.content.startswith(b"%PDF")

    # 3. Assessment Workspace CRUD + AI Breakdown + Draft Review + Tenant Isolation
    r_asmt = client.post(
        f"/api/applications/{app_id}/assessments",
        headers=h1,
        json={
            "title": "SQL Cohort Retention Case Study",
            "brief_text": "Analyze monthly active users, churn cohorts, and present 3 executive recommendations in SQL + slides.",
            "deadline_at": "2026-12-15T18:00:00",
            "language": "en",
        },
    )
    assert r_asmt.status_code == 200, r_asmt.text
    asmt_id = r_asmt.json()["id"]
    assert len(r_asmt.json()["checklist_json"]) >= 1

    r_rev = client.post(
        f"/api/applications/{app_id}/assessments/{asmt_id}/review",
        headers=h1,
        json={
            "draft_notes": "Executive Summary: Cohort retention drops 18% in month 2. SQL query groups users by signup_month and calculates active ratio.",
            "language": "en",
        },
    )
    assert r_rev.status_code == 200, r_rev.text
    assert r_rev.json()["readiness_score"] >= 30

    # User 2 must be blocked from User 1's assessment (403/404 tenant isolation)
    r_iso = client.patch(f"/api/applications/{app_id}/assessments/{asmt_id}", headers=h2, json={"status": "SUBMITTED"})
    assert r_iso.status_code in (403, 404)

    # 4. Rejection Post-Mortem & Offer Counter Drafts + Offer Comparator
    r_rej = client.post(
        f"/api/applications/{app_id}/rejection-feedback-draft",
        headers=h1,
        json={"rejection_stage": "Technical / Role Interview", "rejection_reason": "Need deeper SQL window functions", "language": "ka"},
    )
    assert r_rej.status_code == 200
    assert "TBC Bank" in r_rej.json()["body_text"]

    r_cnt = client.post(
        f"/api/applications/{app_id}/offer-counter-draft",
        headers=h1,
        json={"offered_salary": "4000", "target_salary": "4800", "currency": "GEL", "language": "en"},
    )
    assert r_cnt.status_code == 200
    assert "4800" in r_cnt.json()["body_text"]

    r_cmp = client.post(
        "/api/applications/offer-compare",
        headers=h1,
        json={
            "offers": [
                {"label": "Local", "company": "TBC", "monthly_gross": 5000, "currency": "GEL", "contract_type": "LOCAL_EMPLOYMENT"},
                {"label": "Remote IE", "company": "GlobalCo", "monthly_gross": 2200, "currency": "USD", "contract_type": "REMOTE_B2B_IE"},
            ]
        },
    )
    assert r_cmp.status_code == 200, r_cmp.text
    cmp_data = r_cmp.json()
    assert len(cmp_data["offers"]) == 2
    assert cmp_data["recommended_label"] == "Remote IE"

    # 5. Networking CRM + Outreach Generation + Isolation
    r_c = client.post(
        "/api/contacts",
        headers=h1,
        json={"company": "TBC Bank", "name": "Nino Beridze", "role_title": "Senior Recruiter", "contact_type": "RECRUITER"},
    )
    assert r_c.status_code == 200, r_c.text
    contact_id = r_c.json()["id"]
    assert client.delete(f"/api/contacts/{contact_id}", headers=h2).status_code == 404

    r_out = client.post(
        "/api/contacts/generate-outreach",
        headers=h1,
        json={
            "contact_name": "Nino Beridze",
            "company": "TBC Bank",
            "target_role": "Business Analyst",
            "message_type": "linkedin_connection_note",
            "language": "ka",
        },
    )
    assert r_out.status_code == 200, r_out.text
    assert r_out.json()["body"]

    # 6. Weekly OS & Telegram settings
    r_goal = client.put(
        "/api/applications/weekly-os/goals",
        headers=h1,
        json={"tailored_applications": 8, "recruiter_outreaches": 4, "mock_answers": 2, "skill_milestones": 2},
    )
    assert r_goal.status_code == 200, r_goal.text
    r_wos = client.get("/api/applications/weekly-os", headers=h1)
    assert r_wos.status_code == 200
    assert r_wos.json()["weekly_goals"][0]["target"] == 8
    assert len(r_wos.json()["funnel"]) == 6

    r_tg = client.post(
        "/api/notifications/telegram/connect",
        headers=h1,
        json={"telegram_chat_id": "123456789", "telegram_min_score": 85, "preferred_language": "en"},
    )
    assert r_tg.status_code == 200 and r_tg.json()["status"] == "connected"
    assert "TBC Bank" in telegram_service.format_vacancy_alert({"title": "QA", "company": "TBC Bank", "portal": "jobs.ge", "suitability_score": 90})


def test_live_ats_match_scorer_ab_analytics_and_linkedin_optimizer():
    _uid, headers = _create_user_headers("cv_linkedin")

    # Direct ATS match scorer unit test
    score = score_cv_against_jd(
        sections={
            "headline": "Junior Data & Business Analyst",
            "summary": "Economics MSc graduate skilled in SQL, Excel, Power BI, and financial reporting with 25% faster dashboard delivery.",
            "skills": ["SQL", "Microsoft Excel", "Power BI", "Python", "Financial Reporting"],
            "experience": [{"title": "Data Intern", "company": "TBC", "bullets": ["Built SQL dashboards improving SLA by 20% for 500 clients."]}],
        },
        job_title="Junior Data Analyst",
        job_description="Looking for a Junior Data Analyst with SQL, Power BI, Microsoft Excel, and Financial Reporting experience.",
    )
    assert score["match_score"] >= 70
    assert len(score["matched_keywords"]) >= 3

    # Create CV version -> test /match-score and /analytics/ab
    r_cv = client.post(
        "/api/cv-versions",
        headers=headers,
        json={"title": "Analyst Edition EN", "target_role": "Junior Data Analyst", "edition": "ats", "language": "en"},
    )
    assert r_cv.status_code == 200, r_cv.text
    ver_id = r_cv.json()["id"]

    r_ms = client.post(
        f"/api/cv-versions/{ver_id}/match-score",
        headers=headers,
        json={"job_title": "Junior Data Analyst", "job_description": "SQL, Excel, Power BI, Financial Reporting"},
    )
    assert r_ms.status_code == 200
    assert "heatmap" in r_ms.json()

    r_ab = client.get("/api/cv-versions/analytics/ab", headers=headers)
    assert r_ab.status_code == 200
    assert len(r_ab.json()["variants"]) >= 1

    # LinkedIn Optimizer EN + KA (4 market-tailored headlines: Georgia, EU/EMEA, US/Global B2B, Part-Time/Pivot)
    r_li_ka = client.post("/api/profile/optimize-linkedin", headers=headers, json={"target_role": "Business Analyst", "language": "ka"})
    assert r_li_ka.status_code == 200
    li_data = r_li_ka.json()
    assert len(li_data["headlines"]) >= 4
    assert li_data["about_section"]


def test_ghost_job_detector_new_scrapers_and_ssrf_guard():
    # Ghost job / scam detection
    risky = company_validator.compute_vacancy_trust_score({
        "company": "Unknown",
        "title": "Easy Money Specialist",
        "description_raw": "Pay registration fee upfront fee and contact on WhatsApp only for unlimited income!",
        "target_email": "recruiter123@gmail.com",
        "published_at": (utc_now() - timedelta(days=75)).isoformat(),
        "portal": "jobs.ge",
        "market": "GE_DOMESTIC",
    })
    assert risky["trust_badge"] == "GHOST_RISK"
    assert risky["trust_score"] < 45
    assert len(risky["ghost_job_flags"]) >= 3
    assert "ge_registry" in risky["verify_links"]

    trusted = company_validator.compute_vacancy_trust_score({
        "company": "TBC Bank",
        "title": "Junior QA Engineer",
        "description_raw": "Detailed engineering role building automated regression suites in Python and Playwright for digital banking services in Tbilisi." * 2,
        "salary_min": 3500,
        "published_at": (utc_now() - timedelta(days=2)).isoformat(),
        "portal": "hr.gov.ge",
        "market": "GE_DOMESTIC",
    })
    assert trusted["trust_badge"] == "VERIFIED_HIGH"
    assert trusted["trust_score"] >= 85

    # New Georgian + Remote scraper HTML/RSS parsers
    sj = studentjob_ge_scraper._parse_listing_html(
        '<article><a href="/jobs/42"><h3>Finance Intern</h3></a><span class="company">TBC Bank</span></article>'
    )
    assert len(sj) == 1 and sj[0]["portal"] == "studentjob.ge"

    ss = ss_jobs_scraper._parse_listing_html(
        '<div class="job-card"><a href="/ka/vakansiebi/101"><h3 class="title">Junior Accountant</h3></a><div class="company">Credo</div></div>'
    )
    assert len(ss) == 1 and ss[0]["portal"] == "jobs.ss.ge"

    mj = myjobs_ge_scraper._parse_listing_html(
        '<div class="job-card"><a href="/ka/job/55"><h3>QA Automation Engineer</h3></a><span class="employer">Space</span></div>'
    )
    assert len(mj) == 1 and mj[0]["portal"] == "myjobs.ge"

    gd = georgian_direct_careers_scraper._parse_company_html(
        '<div><a href="/vacancies/qa-engineer">Senior QA Engineer</a></div>',
        company="TBC Bank",
        base_url="https://careers.tbcbank.ge/vacancies",
        city="Tbilisi",
    )
    assert len(gd) == 1 and gd[0]["company"] == "TBC Bank"

    wwr = weworkremotely_scraper._parse_rss(
        '<rss><channel><item><title>Stripe: Backend Python Engineer</title><category>Programming</category>'
        '<region>Anywhere in the World</region><link>https://weworkremotely.com/remote-jobs/stripe-python</link>'
        '<description>Remote Python role worldwide.</description></item></channel></rss>',
        domain_keywords=["python"],
        candidate_languages=["English"],
    )
    assert len(wwr) == 1 and wwr[0]["company"] == "Stripe"

    # SSRF fail-closed guard on BasePortalScraper
    blocked = asyncio.run(studentjob_ge_scraper._request_with_backoff("http://127.0.0.1:8000/healthz"))
    assert blocked is None
