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


def test_georgian_public_analytics_intern_generates_georgian_education_first_cv_without_qa_noise():
    giorgi_vault = {
        "candidate": {
            "full_name": "Giorgi Shakiashvili",
            "headline": "QA Engineer (Test Design & API Quality)",
            "email": "giorgi@example.com",
            "phone": "+995 571 15 68 07",
            "location": {"city": "Tbilisi", "country": "Georgia"},
            "languages": [{"language": "Georgian", "level": "Native"}, {"language": "English", "level": "Professional"}],
        },
        "skills": {
            "core": [
                "Playwright", "Selenium", "PyTest", "Python", "SQL", "PostgreSQL",
                "Test Plans", "Test Cases", "Regression Testing", "Requirements Analysis",
                "VIVIDUS", "Allure", "POM", "Jira", "Agile", "Scrum",
            ]
        },
        "work_history": [
            {
                "role": "Full-Stack QA Trainee (Lab)",
                "company": "Vention Teams",
                "start_date": "May 2026",
                "end_date": "Sep 2026",
                "highlights": [
                    "Executed 30+ REST API test cases and ran PostgreSQL queries to verify backend records and data consistency.",
                    "Analyzed functional and business specifications for a multi-tenant Policy Management System.",
                    "Worked with Playwright (TypeScript, POM) regression checks in GitHub Actions CI.",
                ],
            },
            {
                "role": "Junior Software Testing Engineer",
                "company": "EPAM Systems",
                "start_date": "Jan 2025",
                "end_date": "Jun 2025",
                "highlights": [
                    "Collaborated with developers and business analysts to analyze functional and business requirements.",
                    "Investigated UI defects using Chrome DevTools and maintained VIVIDUS web/API checks.",
                ],
            },
        ],
        "education": [
            {
                "degree": "M.Sc. in Economics",
                "institution": "Tbilisi State University (TSU)",
                "dates": "2026 – Present",
                "focus": "Focus on financial markets, macroeconomic policy, and empirical analysis.",
            },
            {
                "degree": "B.Sc. in Economics",
                "institution": "Tbilisi State University (TSU)",
                "dates": "Sep 2022 – Jul 2026",
                "focus": "Quantitative foundation in statistics, econometrics, financial logic, and business process analysis.",
            },
        ],
        "_parsed_skills": {
            "target_industry": "qa_tech",
            "primary_role": "QA Engineer",
            "all_skills": ["Playwright", "Selenium", "SQL", "PostgreSQL", "Python"],
        },
    }

    pkg = cv_generator_service.prepare_email_application_package(
        job_title="ანალიტიკური სამსახურის სტაჟიორი",
        company="სახელმწიფო საქვეუწყებო დაწესებულება - გარემოსდაცვითი ზედამხედველობის დეპარტამენტი",
        description="ანალიტიკური სამსახურის სტაჟიორი. ფუნქციები: მონაცემთა დამუშავება, ანალიტიკური ანგარიშების მომზადება, სტატისტიკური ანალიზი.",
        portal="hr.gov.ge",
        cv_language="auto",
        cv_style="tailored",
    )
    # 1. hr.gov.ge Georgian analytics vacancy MUST generate a Georgian CV automatically
    assert pkg["cv_language"] == "ka"

    # 2. Direct tailored CV with Giorgi's full QA+Economics vault MUST pivot to Education-first Georgian Analytics CV
    cv = cv_generator_service.generate_vacancy_cv(
        job_title="ანალიტიკური სამსახურის სტაჟიორი",
        company="გარემოსდაცვითი ზედამხედველობის დეპარტამენტი",
        portal="hr.gov.ge",
        matched_skills=["SQL", "PostgreSQL", "Python"],
        missing_skills=[],
        human_summary="QA Specialist skilled in Playwright, Selenium, PyTest.",
        motivation_statement="Short motiv",
        dou_motivational_letter="Letter",
        cover_letter="Letter",
        cv_language="ka",
        cv_style="tailored",
        vault_override=giorgi_vault,
        job_description="ანალიტიკური სამსახურის სტაჟიორი. მონაცემთა დამუშავება, სტატისტიკური ანალიზი, ანგარიშების მომზადება.",
    )
    sec = cv["cv_sections"]
    assert sec["education_first"] is True
    assert sec["target_domain"] == "data_analytics"
    # Headline is grounded in Economics M.Sc. + Analytics, NOT QA Engineer!
    assert "QA Engineer" not in sec["candidate"]["headline"]
    assert "ეკონომიკის მაგისტრანტი" in sec["candidate"]["headline"]
    # QA-only noise stripped from skills & summary!
    skills_blob = " ".join(sec["skills"]).lower()
    for qa_noise in ("playwright", "selenium", "vividus", "allure", "test plans"):
        assert qa_noise not in skills_blob
    assert "sql" in skills_blob and "python" in skills_blob
    assert "Playwright" not in sec["summary"]
    assert "ეკონომიკის" in sec["summary"]
    # Rendered HTML places Education ABOVE Experience!
    html = cv["rendered_html"]
    edu_pos = html.find("განათლება")
    exp_pos = html.find("რელევანტური პრაქტიკული გამოცდილება")
    assert edu_pos != -1 and exp_pos != -1 and edu_pos < exp_pos
    assert "Test Automation" not in html
    # Spoken language proficiencies, dates, and bullets are localized into Georgian (no raw English leakage)
    assert "Native" not in html
    assert "Professional Working Proficiency" not in html
    assert "მშობლიური" in html
    assert "Executed 30+ REST API test cases" not in html


def test_universal_language_detector_purity_validator_and_single_source_of_truth():
    from app.services.cv_pivot_adapter import detect_vacancy_language, resolve_auto_cv_language
    from app.services.groundedness_guard import check_language_purity

    # 1. >25% Georgian script sets target_language='ka' for BOTH CV and Cover Letter even on IT roles
    assert detect_vacancy_language(
        job_title="Python დეველოპერი",
        description="ვეძებთ პითონის დეველოპერს თბილისში. მოთხოვნები: Python, SQL, Django, გუნდური მუშაობა.",
        portal="jobs.ge",
    ) == "ka"
    assert resolve_auto_cv_language(
        requested_language="auto",
        job_title="QA Engineer / ტესტერი",
        description="ვეძებთ ტესტერს ჩვენს გუნდში. ფუნქციები: მონაცემთა შემოწმება, ხარვეზების აღრიცხვა.",
        portal="jobs.ge",
        candidate_industry="qa_tech",
    ) == ("ka", "ka")
    assert resolve_auto_cv_language(
        requested_language="auto",
        job_title="Senior QA Engineer",
        description="We are looking for a remote QA Engineer with Playwright, Python, and SQL.",
        portal="remotive.com",
    ) == ("en", "en")

    # 2. Language purity validator flags 5+ consecutive Latin prose words in `ka`, allows tech/brand terms
    dirty_ka = "ჩემი გამოცდილება: Executed 30+ REST API test cases and ran PostgreSQL queries to verify backend records."
    clean_ka = "ჩემი გამოცდილება მოიცავს მონაცემთა შემოწმებას SQL, PostgreSQL, Python და Jira ინსტრუმენტების გამოყენებით."
    assert len(check_language_purity(dirty_ka, target_language="ka")) >= 1
    assert check_language_purity(clean_ka, target_language="ka") == []

    # 3. Single Source of Truth + Zero Hardcoded QA Fallback + No 4x org repetition
    four_company_md = (
        "# Giorgi Shakiashvili\n"
        "QA Engineer | Tbilisi, Georgia | +995 571 15 68 07 | giorgi@example.com\n\n"
        "## Core Skills\n"
        "- Playwright, Selenium, PyTest, UAT, TypeScript, Postman, SQL, PostgreSQL, Python, Requirements Analysis, Jira\n\n"
        "## Work Experience\n"
        "### Full-Stack QA Trainee | Vention Teams\n"
        "*May 2026 – Sep 2026*\n"
        "- Ran PostgreSQL queries to verify backend records and data consistency.\n\n"
        "### Junior Software Testing Engineer | EPAM Systems\n"
        "*Jan 2025 – Jun 2025*\n"
        "- Analyzed functional and business requirements with stakeholders.\n\n"
        "### Data Validation Intern | Bank of Georgia\n"
        "*May 2024 – Dec 2024*\n"
        "- Prepared weekly operational reconciliation summaries in SQL and Excel.\n\n"
        "### Software QA Intern | Exactpro Systems\n"
        "*Sep 2023 – Jan 2024*\n"
        "- Executed regression checks for exchange matching engine.\n\n"
        "## Education\n"
        "### M.Sc. in Economics | Tbilisi State University (TSU)\n"
        "*2026 – Present*\n"
        "- Coursework: Statistics, Econometrics, Financial Markets, Macroeconomic Policy\n\n"
        "## Languages\n"
        "- Georgian: Native\n"
        "- English: Professional Working Proficiency\n"
    )
    long_org = "სახელმწიფო საქვეუწყებო დაწესებულება - გარემოსდაცვითი ზედამხედველობის დეპარტამენტი"
    pkg = cv_generator_service.prepare_email_application_package(
        job_title="ანალიტიკური სამსახურის სტაჟიორი",
        company=long_org,
        description="ანალიტიკური სამსახურის სტაჟიორი. მონაცემთა დამუშავება, ანალიტიკური ანგარიშების მომზადება, სტატისტიკური ანალიზი.",
        portal="hr.gov.ge",
        cv_language="auto",
        cv_style="tailored",
        skills_md_override=four_company_md,
    )
    assert pkg["cv_language"] == "ka"
    assert pkg["letter_language"] == "ka"
    assert pkg["language_purity_warnings"] == []
    letter = pkg["cover_letter"]
    # Zero hardcoded QA fallback phrases!
    assert "QA ავტომატიზაცი" not in letter
    assert "რეგრესიული ტესტების" not in letter
    assert "ვიყენებდი UAT" not in letter
    # Single Source of Truth: 4th omitted company (Exactpro Systems) is NOT in CV and NOT in Cover Letter!
    cv_companies = [w["company"] for w in pkg["cv_sections"]["work_history"]]
    assert "Exactpro Systems" not in cv_companies
    assert "Exactpro Systems" not in letter
    # Long org prefix is cleaned and not repeated 4 times
    assert letter.count("გარემოსდაცვითი ზედამხედველობის") <= 1
    assert "დეპარტამენტის" in letter
    assert "მოგესალმებით," in letter
    # Language proficiency localized in CV HTML
    assert "Native" not in pkg["rendered_html"]
    assert "Professional Working Proficiency" not in pkg["rendered_html"]
    assert "მშობლიური" in pkg["rendered_html"]
    assert "პროფესიული სამუშაო დონე" in pkg["rendered_html"]
    # Candidate signature in Georgian Cover Letter & CV uses Georgian script ('გიორგი შაკიაშვილი'), NOT Latin ALL CAPS!
    assert "გიორგი შაკიაშვილი" in letter
    assert "GIORGI SHAKIASHVILI" not in letter
    assert "გიორგი შაკიაშვილი" in pkg["rendered_html"]


def test_georgian_profile_auto_translate_editable_and_audit_title_company_backfill():
    from fastapi.testclient import TestClient
    from app.main import app
    from app.services.georgian_utils import build_georgian_profile_draft, transliterate_name_to_ka

    test_client = TestClient(app)

    assert transliterate_name_to_ka("GIORGI SHAKIASHVILI") == "გიორგი შაკიაშვილი"

    draft, _mode = build_georgian_profile_draft(
        {
            "candidate": {
                "full_name": "GIORGI SHAKIASHVILI",
                "headline": "QA Engineer",
                "location": {"city": "Tbilisi", "country": "Georgia"},
                "languages": [
                    {"language": "Georgian", "proficiency": "Native"},
                    {"language": "English", "proficiency": "Professional Working Proficiency"},
                ],
            },
            "skills": {"core": ["SQL", "PostgreSQL", "Python", "Requirements Analysis"]},
            "work_history": [
                {
                    "role": "Full-Stack QA Trainee",
                    "company": "Vention Teams",
                    "start_date": "May 2026",
                    "end_date": "Sep 2026",
                    "highlights": ["Ran PostgreSQL queries to verify backend records and data consistency."],
                }
            ],
            "education": [
                {
                    "degree": "M.Sc. in Economics",
                    "institution": "Tbilisi State University (TSU)",
                    "dates": "2026 – Present",
                    "field_of_study": "Statistics, Econometrics",
                }
            ],
            "parsed_skills_taxonomy": {"target_industry": "data_analytics"},
        },
        use_llm=False,
    )
    assert draft["full_name"] == "გიორგი შაკიაშვილი"
    assert draft["location"] == "თბილისი, საქართველო"
    assert draft["languages"] == [
        {"language": "ქართული", "proficiency": "მშობლიური"},
        {"language": "ინგლისური", "proficiency": "პროფესიული სამუშაო დონე"},
    ]
    assert "თბილისის სახელმწიფო უნივერსიტეტი" in draft["education"][0]["institution"]

    # Saved `profile_ka` flows directly into Georgian CV generation
    cv = cv_generator_service.generate_vacancy_cv(
        job_title="ანალიტიკური სამსახურის სტაჟიორი",
        company="გარემოსდაცვითი ზედამხედველობის დეპარტამენტი",
        portal="hr.gov.ge",
        matched_skills=["SQL", "Python"],
        missing_skills=[],
        human_summary="",
        motivation_statement="",
        dou_motivational_letter="",
        cv_language="ka",
        cv_style="tailored",
        vault_override={
            "candidate": {"full_name": "GIORGI SHAKIASHVILI", "email": "g@example.com"},
            "skills": {"core": ["SQL", "Python"]},
            "work_history": [],
            "education": [],
            "profile_ka": {
                "full_name": "გიორგი შაკიაშვილი",
                "headline": "ეკონომიკის მაგისტრანტი | ანალიტიკა",
                "location": "თბილისი, საქართველო",
                "summary": "თსუ ეკონომიკის მაგისტრანტი მონაცემთა ანალიზის გამოცდილებით.",
                "skills": ["SQL", "PostgreSQL", "Python", "სტატისტიკა"],
                "work_history": [
                    {
                        "role": "მონაცემთა ვალიდაციის სტაჟიორი",
                        "company": "Vention Teams",
                        "start_date": "მაისი 2026",
                        "end_date": "სექტემბერი 2026",
                        "highlights": ["მონაცემთა ბაზის ჩანაწერების შემოწმება PostgreSQL-ში."],
                    }
                ],
                "education": [
                    {
                        "degree": "ეკონომიკის მაგისტრი",
                        "institution": "თბილისის სახელმწიფო უნივერსიტეტი (თსუ)",
                        "dates": "2026 – დღემდე",
                        "field_of_study": "სტატისტიკა, ეკონომეტრიკა",
                    }
                ],
                "languages": [{"language": "ქართული", "proficiency": "მშობლიური"}],
            },
        },
        job_description="ანალიტიკური სამსახურის სტაჟიორი. მონაცემთა დამუშავება და სტატისტიკური ანალიზი.",
    )
    assert "გიორგი შაკიაშვილი" in cv["rendered_html"]
    assert "მონაცემთა ვალიდაციის სტაჟიორი" in cv["rendered_html"]
    assert "მონაცემთა ბაზის ჩანაწერების შემოწმება PostgreSQL-ში." in cv["rendered_html"]

    # Audit endpoint respects job_title/company hints and never prints 'Unknown Company' / 'Unknown Title'
    audit_res = test_client.post(
        "/api/audit-job",
        json={
            "raw_text": "ფუნქციები: მონაცემთა დამუშავება, ანალიტიკური ანგარიშების მომზადება, სტატისტიკური ანალიზი.",
            "job_title": "ანალიტიკური სამსახურის სტაჟიორი",
            "company": "გარემოსდაცვითი ზედამხედველობის დეპარტამენტი",
            "cv_language": "ka",
        },
    )
    assert audit_res.status_code == 200
    body = audit_res.json()
    assert body["job_details"]["title"] == "ანალიტიკური სამსახურის სტაჟიორი"
    assert body["job_details"]["company"] == "გარემოსდაცვითი ზედამხედველობის დეპარტამენტი"
    assert "Unknown Company" not in body["tailored_cv"]["dou_motivational_letter"]
    assert "Unknown Title" not in body["tailored_cv"]["dou_motivational_letter"]

