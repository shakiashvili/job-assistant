import uuid
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlmodel import Session

from app.db.database import engine, init_db
from app.db.models import JobPosting, User, UserJobMatch
from app.main import app
from app.services.auth_service import get_current_user, hash_password
from app.services.cv_generator_service import cv_generator_service
from app.services.gemini_service import GeminiService, _prioritize_jd_excerpt
from app.services.groundedness_guard import (
    check_groundedness,
    validate_generated_narrative,
    validate_tailored_bullets,
)
from app.services.matcher_service import matcher_service


def test_jd_excerpt_window_prioritizes_requirements_up_to_4200_chars():
    boilerplate = "About our company: " + ("We have a great office culture. " * 150)
    reqs = "Requirements:\n- Strong SQL and PostgreSQL query validation\n- REST API testing with Postman"
    full_jd = f"{boilerplate}\n\n{reqs}"
    assert len(full_jd) > 4200
    excerpt = _prioritize_jd_excerpt(full_jd, max_chars=4200)
    assert len(excerpt) <= 4200
    assert excerpt.startswith("Requirements:")
    assert "PostgreSQL" in excerpt


def test_groundedness_guard_catches_fabrications_cliches_and_bullet_number_drift():
    profile = {"skills_md": "SQL, Postman, Jira, Exactpro Systems", "work_history": [{"company": "Exactpro Systems"}]}
    assert check_groundedness("Worked at Google boosting coverage by 99%.", profile, company="Acme")
    issues = validate_generated_narrative(
        "I am writing to apply for this role. I am a passionate, results-driven engineer.",
        field_name="cover_letter",
        profile=profile,
        company="Acme",
        candidate_name="Giorgi",
        lang="en",
    )
    assert any("banned AI opening" in x for x in issues)
    assert any("banned AI cliché" in x for x in issues)
    assert any("missing candidate sign-off" in x for x in issues)

    verified, b_issues = validate_tailored_bullets(
        [
            {"source_bullet_id": "exp-0-b-0", "tailored_text": "Executed 50 REST API regression tests in Postman."},
            {"source_bullet_id": "exp-0-b-1", "tailored_text": "Cut latency by 80% across 500 microservices."},
            {"source_bullet_id": "exp-9-b-9", "tailored_text": "Hallucinated bullet ID."},
        ],
        {
            "exp-0-b-0": "Executed 50 API regression checks using Postman.",
            "exp-0-b-1": "Diagnosed staging SQL defects in Jira.",
        },
        profile=profile,
        company="Acme",
    )
    assert "exp-0-b-0" in verified
    assert "exp-0-b-1" not in verified
    assert any("unverified numbers" in x for x in b_issues)
    assert any("unknown source_bullet_id" in x for x in b_issues)


def test_split_llm_narrative_pipeline_runs_one_repair_retry_then_succeeds():
    svc = GeminiService()
    with patch.object(GeminiService, "is_available", new_callable=lambda: property(lambda self: True)):
        with patch.object(svc, "generate_json") as mock_gen:
            mock_gen.side_effect = [
                # Call 1 attempt 1: fails first-person + cliché rule -> triggers 1 repair retry
                {
                    "human_tone_summary": "I am a passionate QA engineer with SQL.",
                    "headline_suggestion": "QA Specialist",
                    "tailored_bullets": [],
                    "ats_alignment_note": "Strong SQL fit.",
                },
                # Call 1 repair retry: clean!
                {
                    "human_tone_summary": "QA specialist validating REST APIs and SQL schemas across banking systems.",
                    "headline_suggestion": "Junior QA Specialist",
                    "tailored_bullets": [
                        {"source_bullet_id": "exp-0-b-0", "tailored_text": "Validated 20 REST API endpoints in Postman.", "matched_keywords": ["REST API", "Postman"]}
                    ],
                    "ats_alignment_note": "Strong API fit; ramp on Docker.",
                },
                # Call 2 attempt 1: clean!
                {
                    "email_body": "Dear BankCo Hiring Team,\n\nYour QA role maps directly to my API and SQL testing at Exactpro.\n\nBest regards,\nGiorgi",
                    "cover_letter": "Dear BankCo Hiring Team,\n\nYour QA role maps directly to my verified API and SQL testing work at Exactpro.\n\nBest regards,\nGiorgi",
                    "motivation_statement": "My verified Postman and SQL background supports BankCo's release quality.",
                },
            ]
            out = svc.craft_human_tone_narratives(
                job_details={
                    "title": "Junior QA",
                    "company": "BankCo",
                    "description": "Requirements: REST API, Postman, SQL",
                    "work_history": [{"company": "Exactpro", "role": "QA Intern", "highlights": ["Tested 20 REST API endpoints using Postman."]}],
                },
                skills_md="# Giorgi\n- Exactpro\n- Postman, SQL",
                matched_skills=["Postman", "SQL"],
                missing_skills=["Docker"],
                candidate_name="Giorgi",
                user_id=55,
            )
            assert mock_gen.call_count == 3
            assert out["generation_mode"] == "llm"
            assert out["tailored_bullets"] == {"exp-0-b-0": "Validated 20 REST API endpoints in Postman."}
            assert "REPAIR REQUIRED" in mock_gen.call_args_list[1].args[0]


def test_generate_vacancy_cv_applies_verified_tailored_bullets():
    out = cv_generator_service.generate_vacancy_cv(
        job_title="Junior QA Engineer",
        company="BankCo",
        portal="jobs.ge",
        matched_skills=["Postman", "SQL"],
        missing_skills=[],
        human_summary="QA specialist validating REST APIs and SQL.",
        motivation_statement="Ready to support BankCo.",
        dou_motivational_letter="Dear BankCo Hiring Team...",
        cover_letter="Dear BankCo Hiring Team, full cover letter.",
        tailored_bullets={"exp-0-b-0": "Validated 20 REST API endpoints in Postman for core banking releases."},
        vault_override={
            "candidate": {"full_name": "Alex Example", "email": "alex.example@example.com"},
            "skills": {"core": ["Postman", "SQL"]},
            "work_history": [
                {
                    "company": "Exactpro",
                    "role": "QA Intern",
                    "start_date": "2025",
                    "end_date": "Present",
                    "highlights": ["Tested 20 REST API endpoints using Postman."],
                }
            ],
            "education": [],
            "projects": [],
        },
    )
    diffs = out["bullet_diffs"]
    assert any(d["source_bullet_id"] == "exp-0-b-0" and d["action"] == "tailored" for d in diffs)
    assert "core banking releases" in out["cv_sections"]["work_history"][0]["highlights"][0]


def test_prepare_email_package_defaults_pdf_skips_blank_to_and_reuses_draft_id():
    init_db()
    email = f"phase3.pkg.{uuid.uuid4().hex[:8]}@example.com"
    with Session(engine, expire_on_commit=False) as session:
        user = User(email=email, hashed_password=hash_password("StrongPass123!"), full_name="Alex Example")
        session.add(user)
        session.commit()
        session.refresh(user)

        job_email = JobPosting(
            portal="jobs.ge",
            external_id=f"p3-em-{uuid.uuid4().hex[:6]}",
            title="Junior QA Specialist",
            company="ProCredit",
            url=f"https://jobs.ge/en/?view=jobs&id={uuid.uuid4().hex[:8]}",
            channel="EMAIL",
            delivery_channel="EMAIL",
            target_email="hr@procredit-group.com",
            description_raw="Requirements: SQL, Postman, Jira",
            status="STAGED",
        )
        job_web = JobPosting(
            portal="hr.gov.ge",
            external_id=f"p3-web-{uuid.uuid4().hex[:6]}",
            title="Junior Analyst",
            company="State Agency",
            url=f"https://hr.gov.ge/job/{uuid.uuid4().hex[:8]}",
            channel="WEB_FORM",
            delivery_channel="WEB_FORM",
            target_email=None,
            description_raw="Apply on portal only.",
            status="STAGED",
        )
        session.add(job_email)
        session.add(job_web)
        session.commit()
        session.refresh(job_email)
        session.refresh(job_web)
        job_email_id = job_email.id
        job_web_id = job_web.id

        um = UserJobMatch(
            user_id=user.id,
            job_posting_id=job_email_id,
            suitability_score=90.0,
            match_score=90.0,
            status="STAGED",
            match_breakdown={},
        )
        session.add(um)
        session.commit()

    app.dependency_overrides[get_current_user] = lambda: user
    try:
        client = TestClient(app)
        with patch("app.services.gmail_service.gmail_service.create_gmail_draft") as mock_draft:
            mock_draft.return_value = {
                "draft_created": True,
                "draft_id": "draft-abc-123",
                "attached_files": ["cv.pdf"],
                "drafts_url": "https://mail.google.com/mail/u/0/#drafts",
                "mode_used": "gmail_oauth_api",
                "error": None,
            }
            # 1. Default PDF attachment + email_body used
            r1 = client.post(f"/api/jobs/{job_email_id}/prepare-email-package")
            assert r1.status_code == 200, r1.text
            d1 = r1.json()
            assert d1["attachment_format"] == "pdf"
            assert d1["gmail_draft_id"] == "draft-abc-123"
            assert mock_draft.call_count == 1
            att_paths = mock_draft.call_args.kwargs["attachment_paths"]
            assert len(att_paths) == 1 and att_paths[0].endswith(".pdf")
            assert mock_draft.call_args.kwargs["body_text"] == d1["email_body"]

            # 2. Second call reuses stored gmail_draft_id without creating duplicate draft
            r2 = client.post(f"/api/jobs/{job_email_id}/prepare-email-package")
            assert r2.status_code == 200
            d2 = r2.json()
            assert d2["gmail_draft_id"] == "draft-abc-123"
            assert d2["draft_mode_used"] == "reused_existing_draft"
            assert mock_draft.call_count == 1

            # 3. Empty recipient_email skips create_gmail_draft completely
            r3 = client.post(f"/api/jobs/{job_web_id}/prepare-email-package")
            assert r3.status_code == 200
            d3 = r3.json()
            assert d3["draft_mode_used"] == "skipped_no_recipient"
            assert mock_draft.call_count == 1
    finally:
        app.dependency_overrides.pop(get_current_user, None)


def test_stage2_semantic_reranker_batches_top_20_and_noops_offline():
    jobs = [
        {"id": i, "title": f"Junior QA {i}", "company": "Acme", "description_raw": "SQL Postman", "suitability_score": 80.0 + (i % 15), "status": "STAGED"}
        for i in range(25)
    ]
    with patch("app.services.matcher_service.gemini_service") as mock_gs:
        mock_gs.is_available = False
        assert matcher_service.rerank_shortlisted_jobs(jobs, {"all_skills": ["SQL"]}) == {}

        mock_gs.is_available = True
        mock_gs.generate_json.return_value = {
            "rankings": [{"job_key": "14", "semantic_score": 93.5, "fit_insight": "Direct API/SQL match; minor gap in Kubernetes."}]
        }
        res = matcher_service.rerank_shortlisted_jobs(jobs, {"all_skills": ["SQL", "Postman"]}, user_id=7, max_jobs=20)
        assert "14" in res
        assert res["14"]["semantic_score"] == 93.5
        assert "Kubernetes" in res["14"]["fit_insight"]
        mock_gs.generate_json.assert_called_once()
        assert mock_gs.generate_json.call_args.kwargs["model_tier"] == "fast"
        assert mock_gs.generate_json.call_args.kwargs["user_id"] == 7
