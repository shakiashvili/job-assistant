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
