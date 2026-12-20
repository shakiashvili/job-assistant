"""Regression tests covering all P0/P1/P2 audit fixes across Phases 1–5."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi.testclient import TestClient
from sqlmodel import Session

from app.db.database import engine
from app.db.models import ApplicationTracker, CVVersion
from app.main import app
from app.prompts import render_prompt_template
from app.services.cv_generator_service import cv_generator_service
from app.services.gmail_service import gmail_service
from app.services.gmail_sync_service import fetch_recent_gmail_messages
from app.services.scrapers.ats_board_scraper import _with_remote_hint
from app.services.scrapers.base_scraper import (
    BasePortalScraper,
    infer_employment_type,
    infer_remote_type,
)
from app.services.scrapers.query_builder import build_search_queries, build_xray_search_queries
from app.services.scrapers.remote_b2b_scrapers import WellfoundOttaScraper


def _register_and_headers(client: TestClient, email: str, full_name: str = "Audit User") -> tuple[int, dict[str, str]]:
    resp = client.post(
        "/api/auth/register",
        json={"email": email, "password": "AuditPassword123!", "full_name": full_name},
    )
    if resp.status_code == 400:
        resp = client.post(
            "/api/auth/login",
            json={"email": email, "password": "AuditPassword123!"},
        )
    assert resp.status_code in (200, 201), resp.text
    payload = resp.json()
    token = payload["access_token"]
    uid = int(payload["user"]["id"])
    return uid, {"Authorization": f"Bearer {token}"}


# ---------------------------------------------------------------------------
# Phase 1 & 2: Scrapers, Boolean/X-Ray Search, Role-Agnostic & Remote/Contract
# ---------------------------------------------------------------------------


def test_query_builder_is_role_agnostic_and_generates_xray_and_djinni_params():
    parsed_finance = {
        "primary_role": "Financial Analyst",
        "verified_skills": ["IFRS", "Excel", "SQL", "Power BI"],
        "years_of_experience": 1.5,
        "target_industry": "finance_accounting",
        "languages": ["English", "Georgian"],
    }
    pkg = build_search_queries(parsed_finance)
    assert any(
        "Junior Financial Analyst" in q.get("boolean_query", "")
        for q in (pkg.get("linkedin_boolean_queries") or [])
    )
    assert pkg["xray_queries"], "Expected Google X-Ray queries to be generated"
    assert any("site:linkedin.com/jobs/view" in q["xray_query"] for q in pkg["xray_queries"])
    assert any("site:boards.greenhouse.io" in q["xray_query"] for q in pkg["xray_queries"])
    if pkg.get("djinni_url") and "keywords" in pkg["djinni_url"]:
        assert "all_keywords=" in pkg["djinni_url"]

    xray = build_xray_search_queries(
        primary_role="Backend Python Developer",
        ai_queries_en=["FastAPI", "PostgreSQL"],
        remote_int=["Python Developer"],
        ai_negative_kw=[],
        cap_exp=3.0,
    )
    assert len(xray) >= 3
    assert all(item["search_url"].startswith("https://www.google.com/search?q=") for item in xray)


def test_linkedin_boolean_queries_endpoint_no_nameerror():
    client = TestClient(app)
    _, headers = _register_and_headers(client, "audit_bool_user@example.com")
    resp = client.get("/api/jobs/linkedin-boolean-queries", headers=headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert "queries" in body
    assert "xray_queries" in body


def test_base_scraper_fetch_html_accepts_headers_and_infers_employment_remote():
    class _DummyScraper(BasePortalScraper):
        portal_name = "dummy"

        async def scrape(self, allow_network: bool = True):
            return []

    scraper = _DummyScraper()
    fake_resp = MagicMock()
    fake_resp.text = "<html>ok</html>"
    scraper._request_with_backoff = AsyncMock(return_value=fake_resp)

    html = asyncio.run(
        scraper.fetch_html(
            "https://example.com/jobs",
            headers={"Referer": "https://www.linkedin.com/jobs/"},
        )
    )
    assert html == "<html>ok</html>"
    call_kwargs = scraper._request_with_backoff.call_args.kwargs
    assert call_kwargs["headers"]["Referer"] == "https://www.linkedin.com/jobs/"

    assert infer_employment_type("B2B Contractor - QA Automation") == "CONTRACT_B2B"
    assert infer_employment_type("Part-time Financial Analyst") == "PART_TIME"
    assert infer_employment_type("Summer Internship - Backend") == "INTERNSHIP"
    assert infer_employment_type("Senior Python Engineer") == "FULL_TIME"

    assert infer_remote_type(False, "Hybrid - Tbilisi, Georgia") == "HYBRID"
    assert infer_remote_type(True, "100% Remote (EMEA)") == "REMOTE"
    assert infer_remote_type(False, "On-site in Batumi") == "ONSITE"
    assert _with_remote_hint("EMEA", True) == "EMEA (Remote)"
    assert _with_remote_hint("Remote - EU", True) == "Remote - EU"


def test_wellfound_scraper_filters_navigation_chrome():
    sample_html = """
    <html><body>
      <div><a href="/jobs/finance">View all finance / legal jobs</a></div>
      <div><a href="/role/r/backend-engineer">See all backend roles</a></div>
      <div><a href="/company/acme/jobs/12345-backend-python-engineer">Senior Backend Python Engineer</a><span>Remote EMEA</span></div>
    </body></html>
    """
    parsed = WellfoundOttaScraper()._parse_html(
        sample_html,
        domain_keywords=["python", "backend", "finance"],
        candidate_languages=["English"],
    )
    titles = [item["title"] for item in parsed]
    assert not any("view all" in t.lower() for t in titles)
    assert any("Senior Backend Python Engineer" in t for t in titles)


# ---------------------------------------------------------------------------
# Phase 3 & 4: Tracker Notes Preservation, CV Renderers (EN/KA), Prompt Sync
# ---------------------------------------------------------------------------


def test_tracker_notes_update_preserves_cover_letter_and_supports_cv_version_fk():
    client = TestClient(app)
    uid, headers = _register_and_headers(client, "audit_tracker_user@example.com")
    with Session(engine) as session:
        cv = CVVersion(
            user_id=uid,
            title="Tailored Backend CV",
            language="en",
            target_role="Backend Python Developer",
            structured_json={"full_name": "Audit User", "skills": ["Python", "FastAPI"]},
        )
        session.add(cv)
        session.commit()
        session.refresh(cv)
        assert cv.id is not None
        cv_id = cv.id

    create_resp = client.post(
        "/api/applications",
        headers=headers,
        json={
            "company": "TBC Tech",
            "role": "Backend Python Developer",
            "portal": "jobs.ge",
            "status": "APPLIED",
            "cv_version_id": cv_id,
            "cover_letter_text": "Dear Hiring Team, here is my original cover letter.",
        },
    )
    assert create_resp.status_code in (200, 201), create_resp.text
    created = create_resp.json()
    app_id = created["id"]
    assert created["cv_version_id"] == cv_id

    patch_resp = client.patch(
        f"/api/applications/{app_id}",
        headers=headers,
        json={"notes": "Recruiter called — technical round on Friday"},
    )
    assert patch_resp.status_code == 200, patch_resp.text
    updated = patch_resp.json()
    assert updated["notes"] == "Recruiter called — technical round on Friday"
    assert "original cover letter" in (updated.get("cover_letter_text") or "")


def test_bilingual_cv_renderers_and_job_extract_prompt_template(tmp_path):
    prompt_ka, _ = render_prompt_template(
        "job_extract",
        tag="job_posting_abc",
        portal="jobs.ge",
        industry="finance_accounting",
        summary_language="natural Georgian (ქართული)",
        wrapped_body="<job_posting_abc>ფინანსური ანალიტიკოსი თბილისში</job_posting_abc>",
    )
    assert "natural Georgian (ქართული)" in prompt_ka

    candidate = {
        "full_name": "ნინო ბერიძე",
        "email": "nino@example.ge",
        "phone": "+995 555 000 111",
        "location": "Tbilisi, Georgia",
        "headline": "",
    }
    work_history = [
        {
            "role": "ფინანსური ანალიტიკოსი",
            "company": "საქართველოს ბანკი",
            "period": "2022 - დღემდე",
            "bullets": ["ფინანსური ანგარიშგების მომზადება IFRS სტანდარტებით"],
        }
    ]
    education = [{"degree": "ფინანსების ბაკალავრი", "institution": "თსუ", "period": "2018 - 2022"}]

    html_out = cv_generator_service._build_cv_html(
        candidate=candidate,
        target_role="ფინანსური ანალიტიკოსი",
        target_company="თიბისი ბანკი",
        human_summary="გამოცდილი ფინანსური ანალიტიკოსი IFRS და Excel მიმართულებით.",
        display_skills=["IFRS", "Excel", "SQL"],
        work_history=work_history,
        education=education,
        cv_language="ka",
    )
    assert "ნინო ბერიძე" in html_out
    assert "სპეციალისტი" in html_out
    assert ">Specialist<" not in html_out

    pdf_path = tmp_path / "ka_cv.pdf"
    docx_path = tmp_path / "ka_cv.docx"
    cv_generator_service._build_reportlab_single_column_pdf(
        filepath=pdf_path,
        candidate=candidate,
        target_role="ფინანსური ანალიტიკოსი",
        target_company="თიბისი ბანკი",
        human_summary="გამოცდილი ფინანსური ანალიტიკოსი IFRS და Excel მიმართულებით.",
        display_skills=["IFRS", "Excel", "SQL"],
        work_history=work_history,
        education=education,
        cv_language="ka",
    )
    cv_generator_service._build_docx_cv(
        filepath=docx_path,
        candidate=candidate,
        target_role="ფინანსური ანალიტიკოსი",
        target_company="თიბისი ბანკი",
        human_summary="გამოცდილი ფინანსური ანალიტიკოსი IFRS და Excel მიმართულებით.",
        display_skills=["IFRS", "Excel", "SQL"],
        work_history=work_history,
        education=education,
        cv_language="ka",
    )
    assert pdf_path.exists() and pdf_path.stat().st_size > 1500
    assert docx_path.exists() and docx_path.stat().st_size > 2000

    from docx import Document as DocxDocument
    from pypdf import PdfReader

    pdf_text = "\n".join((p.extract_text() or "") for p in PdfReader(str(pdf_path)).pages)
    docx_text = "\n".join(p.text for p in DocxDocument(str(docx_path)).paragraphs)
    assert "ნინო ბერიძე" in pdf_text
    assert "ნინო ბერიძე" in docx_text


# ---------------------------------------------------------------------------
# Phase 5: Calendar Timezones, Gmail OAuth Refresh, Telegram Webhook & IDOR
# ---------------------------------------------------------------------------


def test_calendar_utc_conversion_and_ics_timezone_headers():
    start_dt, end_dt = gmail_service._parse_interview_window(
        "2026-06-01T10:00:00Z",
        duration_minutes=45,
        time_zone="Asia/Tbilisi",
    )
    assert start_dt.hour == 14 and start_dt.minute == 0
    assert end_dt.hour == 14 and end_dt.minute == 45

    ics = gmail_service.build_ics_calendar_file(
        summary="Technical Interview",
        description="Zoom link inside",
        start_iso="2026-06-01T10:00:00Z",
        duration_minutes=45,
        uid_seed="tz-test",
        time_zone="Asia/Tbilisi",
    )
    assert "X-WR-TIMEZONE:Asia/Tbilisi" in ics
    assert "DTSTART;TZID=Asia/Tbilisi:20260601T140000" in ics

    gcal_url = gmail_service.build_google_calendar_template_url(
        summary="Technical Interview",
        description="Zoom link",
        start_iso="2026-06-01T10:00:00Z",
        duration_minutes=45,
        time_zone="Asia/Tbilisi",
    )
    assert "ctz=Asia%2FTbilisi" in gcal_url

    client = TestClient(app)
    _, headers = _register_and_headers(client, "audit_cal_user@example.com")
    app_resp = client.post(
        "/api/applications",
        headers=headers,
        json={
            "company": "Berlin FinTech",
            "role": "Data Analyst",
            "portal": "linkedin",
            "status": "INTERVIEW",
            "interview_date": "2026-06-01T10:00",
        },
    )
    assert app_resp.status_code in (200, 201), app_resp.text
    aid = app_resp.json()["id"]
    ics_resp = client.get(
        f"/api/applications/{aid}/calendar.ics?time_zone=Europe/Berlin",
        headers=headers,
    )
    assert ics_resp.status_code == 200
    assert "X-WR-TIMEZONE:Europe/Berlin" in ics_resp.text
    assert "DTSTART;TZID=Europe/Berlin:20260601T100000" in ics_resp.text


def test_gmail_sync_refreshes_expired_oauth_token_on_401():
    user = SimpleNamespace(
        id=9999,
        gmail_oauth_token={"access_token": "expired-token", "refresh_token": "valid-refresh-token"},
    )
    resp_401 = MagicMock(status_code=401)
    resp_ok_list = MagicMock(status_code=200)
    resp_ok_list.json.return_value = {"messages": [{"id": "m1"}]}
    resp_ok_msg = MagicMock(status_code=200)
    resp_ok_msg.json.return_value = {
        "snippet": "We would love to schedule an interview!",
        "payload": {
            "headers": [
                {"name": "Subject", "value": "Interview Invitation"},
                {"name": "From", "value": "hr@acme.com"},
                {"name": "Date", "value": "Mon, 1 Jun 2026 10:00:00 +0000"},
            ]
        },
    }
    mock_client = MagicMock()
    mock_client.__enter__.return_value = mock_client
    mock_client.__exit__.return_value = None
    mock_client.get.side_effect = [resp_401, resp_ok_list, resp_ok_msg]

    with (
        patch("app.services.gmail_sync_service.httpx.Client", return_value=mock_client),
        patch("app.services.gmail_sync_service._refresh_google_access_token", return_value="fresh-access-token") as mock_refresh,
    ):
        messages = fetch_recent_gmail_messages(
            {"access_token": "expired-token", "refresh_token": "valid-refresh-token"},
            user=user,
        )

    mock_refresh.assert_called_once()
    assert len(messages) == 1
    assert messages[0]["subject"] == "Interview Invitation"


def test_telegram_webhook_secret_enforcement_and_contact_idor_protection(monkeypatch):
    client = TestClient(app)

    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", "super-secret-hook-token")
    bad = client.post("/api/notifications/telegram/webhook", json={"message": {"text": "/start", "chat": {"id": 1}}})
    assert bad.status_code == 403

    with patch("app.routers.lifecycle.telegram_service.send_message", return_value={"ok": True}):
        good = client.post(
            "/api/notifications/telegram/webhook",
            headers={"X-Telegram-Bot-Api-Secret-Token": "super-secret-hook-token"},
            json={"message": {"text": "/help", "chat": {"id": 1}}},
        )
    assert good.status_code == 200

    uid_a, _ = _register_and_headers(client, "audit_idor_a@example.com")
    _, headers_b = _register_and_headers(client, "audit_idor_b@example.com")
    with Session(engine) as session:
        tracker_a = ApplicationTracker(
            user_id=uid_a,
            company_name="Private Corp",
            job_title="Lead Engineer",
            portal="linkedin",
            status="APPLIED",
        )
        session.add(tracker_a)
        session.commit()
        session.refresh(tracker_a)
        assert tracker_a.id is not None
        tracker_a_id = tracker_a.id

    idor_resp = client.post(
        "/api/contacts",
        headers=headers_b,
        json={
            "name": "External Recruiter",
            "company": "Private Corp",
            "application_id": tracker_a_id,
        },
    )
    assert idor_resp.status_code == 403


# ---------------------------------------------------------------------------
# Product-Level Completeness Regressions (Phases 1–6)
# ---------------------------------------------------------------------------


def test_cv_parser_georgian_headers_portfolio_soft_skills_and_preferences_roundtrip():
    from app.services.cv_parser_service import cv_parser_service

    client = TestClient(app)
    _, headers = _register_and_headers(client, "audit_prefs_user@example.com", "Nino Kapanadze")

    ka_raw = "ნინო კაპანაძე\nშეჯამება\nგამოცდილი ანალიტიკოსი\nუნარები\nSQL, Python\nსამუშაო გამოცდილება\nანალიტიკოსი\nგანათლება\nთსუ\nენები\nქართული, ინგლისური"
    norm = cv_parser_service._normalize_extracted_plain_text(ka_raw)
    assert "## Summary" in norm
    assert "## Core Skills" in norm
    assert "## Work Experience" in norm
    assert "## Education" in norm
    assert "## Languages" in norm

    md_cv = (
        "# Nino Kapanadze\n"
        "Email: audit_prefs_user@example.com\n"
        "Location: Tbilisi, Georgia\n"
        "Portfolio: https://nino.dev\n\n"
        "## Headline\n"
        "Backend Python Developer\n\n"
        "## Summary\n"
        "Building reliable APIs and analytics pipelines from Tbilisi.\n\n"
        "## Core Skills\n"
        "- Python, FastAPI, PostgreSQL, Docker\n\n"
        "## Soft Skills\n"
        "- Async Remote Communication, Technical Writing\n"
    )
    up = client.post("/api/skills-md", headers=headers, json={"content": md_cv})
    assert up.status_code == 200, up.text

    gt = client.get("/api/ground-truth", headers=headers).json()
    gt["preferences"] = {
        **(gt.get("preferences") or {}),
        "target_markets": ["georgia_onsite_hybrid", "eu_emea_remote", "us_global_remote"],
        "employment_types": ["FULL_TIME", "CONTRACT_B2B", "PART_TIME"],
        "seniority_level": "MID",
        "years_of_experience": 3.5,
        "search_queries_en": ["Backend Python Engineer", "FastAPI Developer"],
        "search_queries_ka": ["ბექენდ დეველოპერი"],
        "negative_keywords": ["PHP", "WordPress"],
    }
    gt["skills"]["soft"] = ["Async Remote Communication", "Technical Writing"]
    saved = client.put("/api/ground-truth", headers=headers, json=gt)
    assert saved.status_code == 200, saved.text

    reloaded = client.get("/api/ground-truth", headers=headers).json()
    assert reloaded["preferences"]["target_markets"] == ["georgia_onsite_hybrid", "eu_emea_remote", "us_global_remote"]
    assert reloaded["preferences"]["employment_types"] == ["FULL_TIME", "CONTRACT_B2B", "PART_TIME"]
    assert reloaded["preferences"]["search_queries_en"] == ["Backend Python Engineer", "FastAPI Developer"]
    assert reloaded["preferences"]["negative_keywords"] == ["PHP", "WordPress"]
    assert "Async Remote Communication" in reloaded["skills"]["soft"]

    intel = client.get("/api/profile/intelligence", headers=headers).json()
    assert "missing_field_items" in intel
    assert isinstance(intel["missing_field_items"], list)


def test_four_strategy_boolean_and_xray_queries_and_linkedin_optimization_export():
    client = TestClient(app)
    _, headers = _register_and_headers(client, "audit_li_opt@example.com", "Giorgi Beridze")
    client.post(
        "/api/skills-md",
        headers=headers,
        json={
            "content": (
                "# Giorgi Beridze\n"
                "Email: audit_li_opt@example.com\n"
                "Location: Tbilisi, Georgia\n\n"
                "## Headline\n"
                "QA Automation Engineer (SDET)\n\n"
                "## Core Skills\n"
                "- Playwright, Python, Pytest, REST API, SQL, CI/CD\n\n"
                "## Work Experience\n"
                "### QA Automation Engineer | FinTech Georgia (2023 - Present)\n"
                "- Built Playwright E2E and Pytest API suites covering checkout flows.\n"
            )
        },
    )

    q_resp = client.get("/api/jobs/linkedin-boolean-queries", headers=headers)
    assert q_resp.status_code == 200, q_resp.text
    q_data = q_resp.json()
    strategies = {q.get("strategy") for q in q_data.get("queries", [])}
    assert {"georgia_local", "eu_emea_remote", "us_global_b2b", "part_time_freelance"} <= strategies
    xray_strats = {x.get("strategy") for x in q_data.get("xray_queries", [])}
    assert {"georgia_local", "eu_emea_remote", "us_global_b2b", "part_time_freelance"} <= xray_strats
    assert q_data.get("georgian_portal_urls"), "Expected direct Georgian portal URLs"

    opt_resp = client.post(
        "/api/profile/optimize-linkedin",
        headers=headers,
        json={"target_role": "QA Automation Engineer", "language": "en"},
    )
    assert opt_resp.status_code == 200, opt_resp.text
    opt = opt_resp.json()
    assert len(opt["headlines"]) >= 4
    assert "local_georgia" in opt["headlines_by_angle"]
    assert "remote_us_global_b2b" in opt["headlines_by_angle"]
    assert opt["experience_bullet_upgrades"]
    assert opt["skills_gap_list"]["priority_to_pin"]
    assert len(opt["visibility_checklist"]) >= 4

    md_exp = client.post(
        "/api/profile/optimize-linkedin/export",
        headers=headers,
        json={"format": "md", "optimization": opt},
    )
    assert md_exp.status_code == 200 and "# LinkedIn Profile Optimization" in md_exp.text

    docx_exp = client.post(
        "/api/profile/optimize-linkedin/export",
        headers=headers,
        json={"format": "docx", "optimization": opt},
    )
    assert docx_exp.status_code == 200 and docx_exp.content.startswith(b"PK")


def test_interview_prep_from_pasted_jd_and_telegram_b2b_card_format():
    from app.services.telegram_service import telegram_service

    client = TestClient(app)
    _, headers = _register_and_headers(client, "audit_jd_prep@example.com", "Ana Maisuradze")
    resp = client.post(
        "/api/applications/prepare-interview-from-jd",
        headers=headers,
        json={
            "company": "Nordic SaaS EU",
            "role": "Data Analyst",
            "job_description": "Remote EU/EMEA B2B contractor role requiring SQL, Python, and Power BI.",
            "round_type": "HR_SCREEN",
            "language": "en",
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert isinstance(body["application_id"], int) and body["application_id"] > 0
    assert body["company_dossier"]["business_model"]
    assert any("Georgia" in q["question"] or "B2B" in q["question"] for q in body["predicted_questions"])

    mock_resp = client.post(
        f"/api/applications/{body['application_id']}/interviews/{body['round_id']}/mock-answer",
        headers=headers,
        json={
            "question_id": body["predicted_questions"][0]["id"],
            "answer_text": "At my previous analytics project I built SQL queries and Power BI dashboards to resolve reporting delays.",
            "language": "en",
        },
    )
    assert mock_resp.status_code == 200, mock_resp.text
    ev = mock_resp.json()["evaluation"]
    assert 1.0 <= ev["score_out_of_10"] <= 10.0

    tg_en = telegram_service.format_vacancy_alert(
        {
            "title": "Senior Python Engineer",
            "company": "CloudPay EU",
            "portal": "greenhouse.io",
            "suitability_score": 88,
            "remote_type": "REMOTE",
            "employment_type": "CONTRACT_B2B",
            "geo_eligibility": "Europe Remote",
            "matched_skills": ["Python", "FastAPI"],
            "missing_skills": ["Kubernetes"],
            "url": "https://boards.greenhouse.io/cloudpay/jobs/1",
        },
        language="en",
    )
    assert "Contractor / B2B" in tg_en and "Europe Remote" in tg_en and "greenhouse.io" in tg_en

    tg_ka = telegram_service.format_vacancy_alert(
        {
            "title": "ფინანსური ანალიტიკოსი",
            "company": "TBC Bank",
            "portal": "jobs.ge",
            "suitability_score": 91,
            "remote_type": "HYBRID",
            "employment_type": "PART_TIME",
            "geo_eligibility": "Georgia Local",
            "matched_skills": ["IFRS", "Excel"],
            "missing_skills": ["Power BI"],
            "url": "https://jobs.ge/ge/?view=jobs&id=1",
        },
        language="ka",
    )
    assert "ჰიბრიდული" in tg_ka and "ნახევარი განაკვეთი" in tg_ka and "jobs.ge" in tg_ka


def test_ghost_and_over_30_day_jobs_excluded_and_junior_middle_filters_accurate():
    from datetime import timedelta
    import uuid
    from sqlmodel import Session
    from app.db.database import engine
    from app.db.models import JobPosting, UserJobMatch, utc_now
    from app.services.digest_service import collect_saved_search_digest

    client = TestClient(app)
    uid, headers = _register_and_headers(client, "audit_ghost_lvl@example.com", "Luka Beridze")
    client.post(
        "/api/skills-md",
        headers=headers,
        json={
            "content": (
                "# Luka Beridze\n"
                "Email: audit_ghost_lvl@example.com\n"
                "Location: Tbilisi, Georgia\n\n"
                "## Headline\n"
                "Backend Python Developer\n\n"
                "## Core Skills\n"
                "- Python, FastAPI, PostgreSQL, Docker, SQL\n"
            )
        },
    )

    now = utc_now()
    tag = uuid.uuid4().hex[:8]
    with Session(engine) as session:
        specs = [
            (
                f"Junior Python Developer {tag}",
                "TBC Bank",
                "Build reliable Python FastAPI services for Tbilisi banking squads with code reviews and SQL testing. Detailed role for entry engineers." * 2,
                1.0,
                now - timedelta(days=4),
                None,
            ),
            (
                f"Middle Python Backend Engineer {tag}",
                "Space International",
                "Own Python FastAPI microservices and PostgreSQL pipelines with 3+ years of production backend engineering in digital banking." * 2,
                3.0,
                now - timedelta(days=9),
                None,
            ),
            (
                f"Senior Principal Python Lead {tag}",
                "EPAM",
                "Lead platform architecture and mentor junior engineers across distributed Python services with 6+ years of experience." * 2,
                6.0,
                now - timedelta(days=2),
                None,
            ),
            (
                f"Junior Python Developer Stale35 {tag}",
                "TBC Bank",
                "Stale active listing open for 35 days that should already be hired and excluded automatically from discovery." * 2,
                1.0,
                now - timedelta(days=35),
                None,
            ),
            (
                f"Middle Python Engineer Ghost {tag}",
                "Unknown",
                "Pay registration fee upfront fee and contact on WhatsApp only for unlimited income!",
                3.0,
                now - timedelta(days=2),
                "recruiter123@gmail.com",
            ),
        ]
        for idx, (title, company, desc, exp_yrs, pub_dt, target_email) in enumerate(specs):
            jp = JobPosting(
                portal="jobs.ge",
                external_id=f"ghost-lvl-{tag}-{idx}",
                title=title,
                company=company,
                url=f"https://jobs.ge/ge/?view=jobs&id=990{idx}{tag}",
                market="GE_DOMESTIC",
                is_remote=False,
                description_raw=desc,
                experience_min_years=exp_yrs,
                target_email=target_email,
                published_at=pub_dt,
                scraped_at=pub_dt,
                suitability_score=88.0,
                status="STAGED",
            )
            session.add(jp)
            session.flush()
            session.add(
                UserJobMatch(
                    user_id=uid,
                    job_posting_id=jp.id,
                    suitability_score=88.0,
                    match_score=88.0,
                    match_tier="DIRECT",
                    status="STAGED",
                )
            )
        session.commit()

    # 1. Default feed excludes both >30d stale job and GHOST_RISK job
    res_all = client.get(f"/api/jobs?search={tag}&min_score=0&limit=50", headers=headers)
    assert res_all.status_code == 200, res_all.text
    titles_all = [it["title"] for it in res_all.json()["items"]]
    assert f"Junior Python Developer {tag}" in titles_all
    assert f"Middle Python Backend Engineer {tag}" in titles_all
    assert f"Senior Principal Python Lead {tag}" in titles_all
    assert f"Junior Python Developer Stale35 {tag}" not in titles_all
    assert f"Middle Python Engineer Ghost {tag}" not in titles_all

    # 2. Junior filter returns ONLY fresh Junior role (never Senior mentioning "mentor junior", never stale >30d)
    res_jr = client.get(f"/api/jobs?search={tag}&experience_level=junior&min_score=0&limit=50", headers=headers)
    assert res_jr.status_code == 200
    titles_jr = [it["title"] for it in res_jr.json()["items"]]
    assert titles_jr == [f"Junior Python Developer {tag}"], titles_jr

    # 3. Middle filter (both 'middle' and 'mid') returns ONLY fresh Middle role (never Ghost, never Senior)
    for mid_param in ("middle", "mid"):
        res_mid = client.get(f"/api/jobs?search={tag}&experience_level={mid_param}&min_score=0&limit=50", headers=headers)
        assert res_mid.status_code == 200
        titles_mid = [it["title"] for it in res_mid.json()["items"]]
        assert titles_mid == [f"Middle Python Backend Engineer {tag}"], titles_mid

    # 4. Combined Junior + Middle filter returns both fresh Junior & Middle and excludes Senior/Ghost/Stale
    res_jm = client.get(f"/api/jobs?search={tag}&experience_level=junior_mid&min_score=0&limit=50", headers=headers)
    assert res_jm.status_code == 200
    titles_jm = set(it["title"] for it in res_jm.json()["items"])
    assert titles_jm == {f"Junior Python Developer {tag}", f"Middle Python Backend Engineer {tag}"}, titles_jm

    # 4b. Lead / Principal / Executive filter returns ONLY Lead/Principal/Director roles
    res_lead = client.get(f"/api/jobs?search={tag}&experience_level=lead&min_score=0&limit=50", headers=headers)
    assert res_lead.status_code == 200
    titles_lead = [it["title"] for it in res_lead.json()["items"]]
    assert titles_lead == [f"Senior Principal Python Lead {tag}"], titles_lead

    # 5. Daily digest also excludes >30d stale and ghosted vacancies
    digest = collect_saved_search_digest(uid, min_score_override=0, include_all_vacancies=True)
    digest_titles = [m["title"] for grp in digest["groups"] for m in grp["matches"]]
    assert f"Junior Python Developer Stale35 {tag}" not in digest_titles
    assert f"Middle Python Engineer Ghost {tag}" not in digest_titles
    assert f"Junior Python Developer {tag}" in digest_titles


def test_remote_outside_georgia_b2b_cv_cover_letter_and_kanban_full_persistence():
    from app.services.narrative_fallback import build_deterministic_narrative_pack, is_remote_outside_georgia

    # 1. Non-Georgia Remote detection + B2B contract inquiry in Cover Letter & CV summary
    assert is_remote_outside_georgia(
        title="Backend Python Engineer (Remote EU)",
        description="Remote European Union B2B / Independent Contractor role.",
        portal="greenhouse.io",
        market="EU_REMOTE",
    )
    assert not is_remote_outside_georgia(
        title="Backend Developer",
        description="Onsite banking engineering role in Tbilisi, Georgia.",
        portal="jobs.ge",
        market="GE_DOMESTIC",
    )

    pack_intl = build_deterministic_narrative_pack(
        lang="en",
        company="NordicPay EU",
        title="Backend Python Engineer (Remote EU)",
        industry="software_engineering",
        matched_skills=["Python", "FastAPI", "PostgreSQL"],
        is_remote_outside_georgia=True,
    )
    assert "B2B" in pack_intl["cover_letter"] and "UTC+4" in pack_intl["cover_letter"]
    assert "B2B" in pack_intl["human_tone_summary"] and "UTC+4" in pack_intl["human_tone_summary"]

    pack_local = build_deterministic_narrative_pack(
        lang="en",
        company="TBC Bank",
        title="Backend Python Engineer",
        industry="software_engineering",
        matched_skills=["Python", "FastAPI"],
        is_remote_outside_georgia=False,
    )
    assert "Deel" not in pack_local["cover_letter"]

    # 2. Kanban Board full card create + edit + reload persistence (salary, recruiter, follow-up, notes)
    client = TestClient(app)
    _, headers = _register_and_headers(client, "audit_kanban_save@example.com", "Giorgi Kanban")
    cr = client.post(
        "/api/applications",
        headers=headers,
        json={
            "company": "NordicPay EU",
            "role": "Lead Python Engineer",
            "portal": "greenhouse.io",
            "url": "https://boards.greenhouse.io/nordicpay/jobs/9001",
            "status": "Discovered",
            "salary_estimate": "$4,500 B2B",
            "notes": "Initial discovery notes",
        },
    )
    assert cr.status_code in (200, 201), cr.text
    created = cr.json()
    assert created["salary_estimate"] == "$4,500 B2B"
    assert created["salary_expected"] == "$4,500 B2B"

    upd = client.patch(
        f"/api/applications/{created['id']}",
        headers=headers,
        json={
            "company": "NordicPay Europe GmbH",
            "role": "Staff Python Engineer",
            "status": "HR Screening",
            "salary_expected": "€5,000 B2B",
            "salary_offered": "€5,200 B2B",
            "recruiter_name": "Anna Recruiter",
            "recruiter_email": "anna@nordicpay.eu",
            "follow_up_date": "2026-12-10",
            "notes": "Confirmed B2B Deel contract supported",
        },
    )
    assert upd.status_code == 200, upd.text

    listed = client.get("/api/applications", headers=headers).json()
    reloaded = next(a for a in listed if a["id"] == created["id"])
    assert reloaded["company"] == "NordicPay Europe GmbH"
    assert reloaded["role"] == "Staff Python Engineer"
    assert reloaded["status"] == "HR Screening"
    assert reloaded["salary_expected"] == "€5,000 B2B"
    assert reloaded["salary_offered"] == "€5,200 B2B"
    assert reloaded["recruiter_name"] == "Anna Recruiter"
    assert reloaded["recruiter_email"] == "anna@nordicpay.eu"
    assert reloaded["follow_up_date"] == "2026-12-10"
    assert "Deel" in (reloaded["notes"] or "")
