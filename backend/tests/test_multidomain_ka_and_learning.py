import uuid
from unittest.mock import patch

from sqlmodel import Session

from app.db.database import engine, init_db
from app.db.models import ApplicationTracker, JobPosting, User, UserJobMatch
from app.services.auth_service import hash_password
from app.services.cv_generator_service import cv_generator_service
from app.services.feedback_learning_service import (
    compute_learning_adjustment,
    load_user_learning_signals,
)
from app.services.gemini_service import GeminiService
from app.services.georgian_utils import (
    inflect_georgian_genitive,
    inflect_georgian_in,
    localize_degree_ka,
    localize_role_title_ka,
    localize_skill_ka,
)
from app.services.matcher_service import matcher_service
from app.services.profile_service import profile_service
from app.services.scrapers.query_builder import build_search_queries


def test_it_support_first_class_domain_queries_and_skills():
    it_md = """# Davit Kapanadze
Headline: IT Support Engineer & Helpdesk Specialist
Email: davit.it@example.com
## Core Skills
- Active Directory, Windows Server, Microsoft 365, TCP/IP, DNS, VPN, Linux, ServiceNow, ITIL, Jira Service Management
## Experience
- IT Support Engineer at Silknet (2024 - Present)
  - Resolved L1/L2 Active Directory, VPN, and Office 365 incidents within SLA.
"""
    prof = profile_service.extract_structured_profile(it_md)
    assert prof.target_industry == "technical_support"

    queries = build_search_queries(
        {"target_industry": "it_support", "primary_role": "IT Support Engineer", "verified_skills": ["Active Directory", "Linux", "VPN"]},
        headline="IT Support Engineer",
    )
    assert any("cid=6" in u for u in queries["jobs_ge_urls"])
    assert any("Helpdesk" in q or "IT Support" in q for q in queries["primary_queries_ge"])
    assert "active directory" in queries["domain_keywords"]

    extracted = matcher_service.extract_job_requirements(
        "IT Support Engineer (L1/L2 Helpdesk)",
        "Requirements: Active Directory, Windows Server, TCP/IP, VPN, Office 365, Linux, ITIL.",
    )
    low_ext = {s.lower() for s in extracted}
    assert {"active directory", "windows server", "tcp/ip", "vpn", "linux", "itil"}.issubset(low_ext)


def test_georgian_declension_and_offline_localization_glossary():
    assert inflect_georgian_genitive("მაგთი") == "მაგთის"
    assert inflect_georgian_genitive("თიბისი") == "თიბისის"
    assert inflect_georgian_genitive("ლიბერთი ბანკი") == "ლიბერთი ბანკის"
    assert inflect_georgian_genitive("საქართველო") == "საქართველოს"
    assert inflect_georgian_genitive("კომპანია") == "კომპანიის"
    assert inflect_georgian_genitive("GenofIT") == "GenofIT-ის"
    assert inflect_georgian_genitive("Glovo") == "Glovo-ს"

    assert inflect_georgian_in("მაგთი") == "მაგთიში"
    assert inflect_georgian_in("თიბისი") == "თიბისიში"
    assert inflect_georgian_in("ლიბერთი ბანკი") == "ლიბერთი ბანკში"
    assert inflect_georgian_in("ProCredit") == "ProCredit-ში"

    assert localize_role_title_ka("IT Support Engineer") == "IT მხარდაჭერის ინჟინერი"
    assert localize_role_title_ka("Customer Service Specialist") == "მომხმარებელთა მომსახურების სპეციალისტი"
    assert localize_degree_ka("Bachelor of Economics") == "ეკონომიკის ბაკალავრი"
    assert "Active Directory" in localize_skill_ka("Active Directory")
    assert "ადმინისტრირება" in localize_skill_ka("Active Directory")


def test_georgian_it_support_cv_and_letter_use_proper_declension_and_localized_roles():
    it_md = """# Nino Maisuradze
Headline: IT Support Engineer
Email: nino.it@example.com
## Core Skills
- Active Directory, Windows Server, VPN, Customer Support, ITIL
## Work Experience
### IT Support Engineer — Silknet
*2024 – Present*
- Managed Active Directory accounts and VPN troubleshooting.
## Education
- **Bachelor of Economics**, Ivane Javakhishvili Tbilisi State University (2020 – 2024)
"""
    pkg = cv_generator_service.prepare_email_application_package(
        job_title="ტექნიკური მხარდაჭერის სპეციალისტი (IT Support)",
        company="თიბისი",
        description="თიბისი აცხადებს ვაკანსიას IT მხარდაჭერის სპეციალისტის პოზიციაზე. მოთხოვნები: Active Directory, VPN, Windows Server, ITIL.",
        portal="jobs.ge",
        target_email="hr@tbc.ge",
        skills_md_override=it_md,
        cv_language="auto",
    )
    assert pkg["cv_language"] == "ka"
    assert "თიბისის გუნდს" in pkg["cover_letter"]
    assert "თიბისი-ის" not in pkg["cover_letter"]
    assert pkg["generation_mode"] == "deterministic_fallback"
    assert pkg["fallback_reason"] is not None
    # Offline localization translates headline, role title, and degree into Georgian
    sec = pkg["cv_sections"]
    assert "IT მხარდაჭერის ინჟინერი" in sec["candidate"]["headline"]
    assert "IT მხარდაჭერის ინჟინერი" in sec["work_history"][0]["role"]
    assert "ეკონომიკის ბაკალავრი" in sec["education"][0]["degree"]


def test_single_pass_llm_georgian_cv_localization_preserves_acronyms():
    svc = GeminiService()
    with patch.object(GeminiService, "is_available", new_callable=lambda: property(lambda self: True)):
        with patch.object(svc, "generate_json") as mock_gen:
            mock_gen.return_value = {
                "headline": "IT მხარდაჭერის ინჟინერი",
                "skills": ["Active Directory ადმინისტრირება", "SQL მონაცემთა ბაზები"],
                "work_history": [
                    {
                        "role": "IT მხარდაჭერის სპეციალისტი",
                        "highlights": ["ვმართავდი Active Directory ანგარიშებს და VPN კავშირებს SLA სტანდარტით."],
                    }
                ],
                "education": [{"degree": "ეკონომიკის ბაკალავრი"}],
                "projects": [{"name": "Helpdesk ავტომატიზაცია", "description": "ინციდენტების მონიტორინგი Zabbix-ით."}],
            }
            out = svc.localize_cv_to_georgian(
                headline="IT Support Engineer",
                skills=["Active Directory", "SQL"],
                work_history=[{"company": "Silknet", "role": "IT Support Specialist", "highlights": ["Managed Active Directory accounts and VPN within SLA."]}],
                education=[{"institution": "TSU", "degree": "Bachelor of Economics"}],
                projects=[{"name": "Helpdesk Automation", "description": "Incident monitoring with Zabbix."}],
                industry="technical_support",
                user_id=12,
            )
            mock_gen.assert_called_once()
            assert mock_gen.call_args.kwargs["task_type"] == "cv_localize_ka"
            assert mock_gen.call_args.kwargs["user_id"] == 12
            assert out["headline"] == "IT მხარდაჭერის ინჟინერი"
            assert "Active Directory" in out["work_history"][0]["highlights"][0]
            assert out["education"][0]["degree"] == "ეკონომიკის ბაკალავრი"


def test_feedback_learning_loop_boosts_interviewed_patterns_and_penalizes_dismissed():
    init_db()
    email = f"learn.{uuid.uuid4().hex[:8]}@example.com"
    with Session(engine) as session:
        user = User(email=email, hashed_password=hash_password("StrongPass123!"), full_name="Learner")
        session.add(user)
        session.commit()
        session.refresh(user)

        job_bad = JobPosting(
            portal="jobs.ge",
            external_id=f"learn-bad-{uuid.uuid4().hex[:6]}",
            title="Cold Calling Sales Representative",
            company="SpamSales Ltd",
            url=f"https://jobs.ge/en/?view=jobs&id={uuid.uuid4().hex[:8]}",
            status="DISCOVERED",
        )
        session.add(job_bad)
        session.commit()
        session.refresh(job_bad)

        session.add(
            UserJobMatch(
                user_id=user.id,
                job_posting_id=job_bad.id,
                suitability_score=65.0,
                match_score=65.0,
                status="IGNORED",
                is_ignored=True,
                match_breakdown={"dismiss_reason": "not_interested"},
            )
        )
        session.add(
            ApplicationTracker(
                user_id=user.id,
                company_name="ProCredit Bank",
                job_title="Junior QA Automation Specialist",
                status="Interview",
            )
        )
        session.commit()

        signals = load_user_learning_signals(session, user.id)
        boost, boost_reason = compute_learning_adjustment(
            signals,
            title="QA Automation Tester",
            company="ProCredit Bank",
        )
        assert boost >= 6.0
        assert boost_reason and "Feedback learning" in boost_reason

        penalty, pen_reason = compute_learning_adjustment(
            signals,
            title="Outbound Sales Representative",
            company="SpamSales Ltd",
        )
        assert penalty <= -6.0
        assert pen_reason and "Feedback learning" in pen_reason
