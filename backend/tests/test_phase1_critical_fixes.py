import inspect
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from app.config import GEMINI_FAST_MODEL, GEMINI_MODEL
from app.db.database import init_db
from app.db.models import ApplicationCreate, User
from app.db.tracker_repository import tracker_store
from app.main import app
from app.routers.answers import generate_answers_endpoint
from app.services.auth_service import get_current_user
from app.services.cv_generator_service import cv_generator_service
from app.services.gemini_service import GeminiService, _is_retryable_gemini_error
from app.services.matcher_service import matcher_service
from app.services.scrapers.base_scraper import parse_contact_method_and_email


def test_default_gemini_models_are_valid_and_retry_fails_fast_on_404():
    assert GEMINI_MODEL in ("gemini-3.5-flash", "gemini-3.5-flash-lite", "gemini-2.5-flash", "gemini-2.5-pro") or GEMINI_MODEL.startswith(("gemini-3.5", "gemini-2.5"))
    assert GEMINI_FAST_MODEL.startswith(("gemini-3.5", "gemini-2.5"))

    class _HttpErr(Exception):
        def __init__(self, msg: str, status_code: int):
            super().__init__(msg)
            self.status_code = status_code

    assert _is_retryable_gemini_error(_HttpErr("404 NOT_FOUND models/bad", 404)) is False
    assert _is_retryable_gemini_error(_HttpErr("400 INVALID_ARGUMENT", 400)) is False
    assert _is_retryable_gemini_error(_HttpErr("401 UNAUTHENTICATED", 401)) is False
    assert _is_retryable_gemini_error(_HttpErr("429 RESOURCE_EXHAUSTED", 429)) is True
    assert _is_retryable_gemini_error(_HttpErr("503 Service Unavailable", 503)) is True

    svc = GeminiService()
    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = _HttpErr("404 NOT_FOUND", 404)
    svc._client = mock_client

    try:
        svc._call_gemini_with_retry("hello", model_name="gemini-2.5-flash")
        assert False, "Expected 404 error to be raised"
    except _HttpErr:
        pass
    # Permanent 404 tries each distinct fallback model at most once (never retries the same 404 model 3x)
    called_models = [call.kwargs.get("model") for call in mock_client.models.generate_content.call_args_list]
    assert len(called_models) == len(set(called_models))
    assert 1 <= mock_client.models.generate_content.call_count <= 3


def test_followup_gmail_draft_uses_real_create_gmail_draft_signature():
    import uuid
    from sqlmodel import Session
    from app.db.database import engine
    from app.services.auth_service import hash_password

    init_db()
    email = f"phase1.followup.{uuid.uuid4().hex[:8]}@example.com"
    with Session(engine) as session:
        real_user = User(email=email, hashed_password=hash_password("StrongPass123!"), full_name="Phase One")
        session.add(real_user)
        session.commit()
        session.refresh(real_user)

    created = tracker_store.create(
        ApplicationCreate(
            company="ProCredit Bank",
            role="Junior QA Engineer",
            url=f"https://jobs.ge/en/?view=jobs&id={uuid.uuid4().hex[:8]}",
            status="Applied",
            recruiter_email="hr@procredit-group.com",
        ),
        user_id=real_user.id,
    )

    app.dependency_overrides[get_current_user] = lambda: real_user
    try:
        client = TestClient(app)
        with patch("app.routers.tracker.gmail_service.create_gmail_draft") as mock_draft:
            mock_draft.return_value = {"draft_created": True, "drafts_url": "https://mail.google.com/mail/u/0/#drafts"}
            resp = client.post(
                f"/api/applications/{created.id}/follow-up-draft",
                json={"save_to_gmail": True, "days_since_applied": 5, "language": "en"},
            )
            assert resp.status_code == 200, resp.text
            data = resp.json()
            assert data["gmail_draft_saved"] is True
            mock_draft.assert_called_once()
            _, kwargs = mock_draft.call_args
            assert kwargs["recipient_email"] == "hr@procredit-group.com"
            assert kwargs["user"] == real_user
            assert "to_email" not in kwargs
            assert "oauth_token" not in kwargs
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        tracker_store.delete(created.id, user_id=real_user.id, is_guest=False, hard=True)


def test_generate_vacancy_cv_preserves_full_cover_letter():
    full_letter = (
        "Dear Hiring Team,\n\n"
        "Testing payment flows with Postman and SQL has been my daily focus.\n\n"
        "Best regards,\nGiorgi"
    )
    out = cv_generator_service.generate_vacancy_cv(
        job_title="Junior QA Engineer",
        company="FinTech Lab",
        portal="jobs.ge",
        matched_skills=["SQL", "Postman", "Jira"],
        missing_skills=["Kubernetes"],
        human_summary="QA specialist focused on API and SQL validation.",
        motivation_statement="Short 2-sentence ATS blurb.",
        dou_motivational_letter="Longer portal letter.",
        cover_letter=full_letter,
        skills_md_override="# Alex Example\n## Skills\n- SQL, Postman, Jira\n",
    )
    assert out["cover_letter"] == full_letter
    assert out["motivation_statement"] == "Short 2-sentence ATS blurb."


def test_experience_gate_ignores_company_history_and_catches_real_requirements():
    # False positives that MUST pass for a junior candidate
    ok_market, _ = matcher_service.validate_seniority_gate(
        candidate_years=1.0,
        candidate_seniority="JUNIOR",
        job_title="Junior QA Specialist",
        job_description="Our bank has 25 years in banking and over 10 years on the market. Join our QA team using SQL and Postman.",
    )
    assert ok_market is True

    ok_georgian_history, _ = matcher_service.validate_seniority_gate(
        candidate_years=0.8,
        candidate_seniority="JUNIOR",
        job_title="უმცროსი QA სპეციალისტი",
        job_description="კომპანია 15 წელია ბაზარზე ოპერირებს და აქვს 20 წლიანი ისტორია. ვეძებთ დამწყებ QA სპეციალისტს.",
    )
    assert ok_georgian_history is True

    # True positives that MUST still be rejected
    bad_en, reason_en = matcher_service.validate_seniority_gate(
        candidate_years=1.0,
        candidate_seniority="JUNIOR",
        job_title="QA Engineer",
        job_description="Requirements: 4+ years of experience in QA automation with Playwright and Python.",
    )
    assert bad_en is False
    assert "Experience Gate" in reason_en

    bad_ka, reason_ka = matcher_service.validate_seniority_gate(
        candidate_years=1.0,
        candidate_seniority="JUNIOR",
        job_title="QA სპეციალისტი",
        job_description="მოთხოვნები: მინიმუმ 3 წლიანი გამოცდილება ტესტირებაში.",
    )
    assert bad_ka is False
    assert "Experience Gate" in reason_ka


def test_craft_human_tone_narratives_propagates_user_id():
    svc = GeminiService()
    with patch.object(GeminiService, "is_available", new_callable=lambda: property(lambda self: True)):
        with patch.object(svc, "generate_json") as mock_gen:
            mock_gen.side_effect = [
                SimpleNamespace(
                    model_dump=lambda mode="json": {
                        "human_tone_summary": "QA specialist focused on SQL and Postman validation across banking workflows.",
                        "headline_suggestion": "Junior QA Specialist",
                        "tailored_bullets": [],
                        "ats_alignment_note": "Strong SQL/Postman fit.",
                    }
                ),
                SimpleNamespace(
                    model_dump=lambda mode="json": {
                        "email_body": "Dear Acme Hiring Team,\n\nYour Junior QA scope matches my SQL and Postman work.\n\nBest regards,\nGiorgi",
                        "cover_letter": "Dear Acme Hiring Team,\n\nYour Junior QA role matches my verified SQL and Postman experience.\n\nBest regards,\nGiorgi",
                        "motivation_statement": "My verified SQL and Postman experience maps directly to Acme's QA goals.",
                    }
                ),
            ]
            out = svc.craft_human_tone_narratives(
                job_details={"title": "Junior QA", "company": "Acme", "description": "SQL and Postman"},
                skills_md="# Giorgi\n- SQL\n- Postman",
                matched_skills=["SQL", "Postman"],
                missing_skills=[],
                candidate_name="Giorgi",
                user_id=77,
            )
            assert mock_gen.call_count == 2
            assert all(call.kwargs.get("user_id") == 77 for call in mock_gen.call_args_list)
            assert out["generation_mode"] == "llm"


def test_parse_contact_method_filters_portal_and_footer_emails():
    html = (
        '<header><a href="mailto:info@jobs.ge">info@jobs.ge</a></header>'
        '<div class="job">გამოგვიგზავნეთ CV მისამართზე: '
        '<a href="mailto:geo.hr.recruiting@procredit-group.com">geo.hr.recruiting@procredit-group.com</a></div>'
        '<footer>დისკრიმინაციული მოპყრობის ვარაუდის შემთხვევაში: geo.info@procredit-group.com '
        'privacy@procredit-group.com noreply@jobs.ge</footer>'
    )
    text = (
        "Contact info@jobs.ge for site issues. "
        "Send your CV to geo.hr.recruiting@procredit-group.com. "
        "დისკრიმინაციული მოპყრობის შემთხვევაში მოგვმართეთ: geo.info@procredit-group.com"
    )
    channel, email, _ = parse_contact_method_and_email(text, html)
    assert channel == "EMAIL"
    assert email == "geo.hr.recruiting@procredit-group.com"

    # Portal-only email should NOT be treated as employer email
    ch2, em2, _ = parse_contact_method_and_email("Apply on portal. Support: info@jobs.ge, noreply@hr.ge", "<form></form>")
    assert ch2 == "WEB_FORM"
    assert em2 is None


def test_answers_endpoint_is_plain_sync_def():
    assert not inspect.iscoroutinefunction(generate_answers_endpoint)
