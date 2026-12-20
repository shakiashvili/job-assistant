from app.services.matcher_service import matcher_service
from app.services.scrapers.query_builder import build_search_queries
from app.services.scrapers.linkedin_scraper import linkedin_scraper
from app.services.portal_detector import detect_portal, extract_json_ld_job_posting
from app.services.groundedness_guard import check_groundedness
from app.services.telegram_service import telegram_service
from app.services.job_query_service import _assign_effective_display_tier
from app.services.ai_vacancy_matcher import ai_vacancy_matcher


# ============================================================================
# Criterion 1: Customer Service Profile Never Receives QA Engineer Vacancies
# ============================================================================
def test_customer_service_profile_never_receives_qa_vacancies():
    """Verify that a Customer Service / Support profile never matches QA vacancies."""
    cs_profile = {
        "primary_role": "Customer Support Specialist",
        "detected_industry": "Customer Support & Operations",
        "target_industry": "Customer Support & Operations",
        "verified_skills": [
            "Customer Support", "Zendesk", "Intercom", "Live Chat",
            "Ticketing System", "Conflict Resolution", "CRM",
        ],
        "all_skills": [
            "Customer Support", "Zendesk", "Intercom", "Live Chat",
            "Ticketing System", "Conflict Resolution", "CRM",
        ],
        "search_queries_en": ["customer support", "client care specialist", "helpdesk agent"],
        "search_queries_ka": ["მომხმარებელთა მხარდაჭერა", "ქოლ-ცენტრის ოპერატორი"],
        "negative_keywords": ["qa", "quality assurance", "test automation", "tester", "sdet"],
        "experience_years": 3.0,
        "max_allowed_years": 3.0,
        "spoken_languages": ["English", "Georgian"],
    }

    # QA vacancies must be rejected (FILTERED_OUT or low score)
    qa_title_1 = "Senior QA Automation Engineer (Playwright & Python)"
    qa_desc_1 = "Develop test automation frameworks, write PyTest and Playwright scripts, CI/CD pipelines, regression testing."
    res_qa_1 = matcher_service.evaluate_job_tiered(
        title=qa_title_1,
        description=qa_desc_1,
        parsed_skills=cs_profile,
        portal="jobs.ge",
        company="Tech QA Corp",
    )
    assert res_qa_1["status"] == "FILTERED_OUT" or res_qa_1["suitability_score"] < 40.0, (
        f"QA vacancy leaked to Customer Service: {res_qa_1}"
    )

    qa_title_2 = "Manual QA Tester / Quality Assurance Specialist"
    qa_desc_2 = "Test design, writing test plans, bug tracking in Jira, API testing with Postman."
    res_qa_2 = matcher_service.evaluate_job_tiered(
        title=qa_title_2,
        description=qa_desc_2,
        parsed_skills=cs_profile,
        portal="hr.ge",
        company="Software Lab",
    )
    assert res_qa_2["status"] == "FILTERED_OUT" or res_qa_2["suitability_score"] < 40.0, (
        f"QA Tester leaked to Customer Service: {res_qa_2}"
    )

    # Legitimate Customer Service vacancies must be STAGED/AUDITED with high score
    cs_title_en = "Customer Support Representative (Zendesk & Live Chat)"
    cs_desc_en = "Provide fast client support through Zendesk and Intercom. Resolve customer issues, maintain high CSAT."
    res_cs_en = matcher_service.evaluate_job_tiered(
        title=cs_title_en,
        description=cs_desc_en,
        parsed_skills=cs_profile,
        portal="jobs.ge",
        company="Fintech Group",
    )
    assert res_cs_en["status"] in ("STAGED", "AUDITED"), f"Valid CS vacancy was rejected: {res_cs_en}"
    assert res_cs_en["suitability_score"] >= 60.0

    cs_title_ka = "მომხმარებელთა მხარდაჭერის სპეციალისტი"
    cs_desc_ka = "მომხმარებლებისთვის კონსულტაციის გაწევა, ჩათის და ზარების მართვა CRM სისტემაში, პრობლემების სწრაფი მოგვარება."
    res_cs_ka = matcher_service.evaluate_job_tiered(
        title=cs_title_ka,
        description=cs_desc_ka,
        parsed_skills=cs_profile,
        portal="jobs.ge",
        company="Geo Telecom",
    )
    assert res_cs_ka["status"] in ("STAGED", "AUDITED"), f"Valid Georgian CS vacancy was rejected: {res_cs_ka}"
    assert res_cs_ka["suitability_score"] >= 60.0


# ============================================================================
# Criterion 2: Query Builder Prioritizes AI-Generated EN/KA Search Queries
# ============================================================================
def test_query_builder_prioritizes_ai_generated_queries():
    """Verify that query_builder prioritizes search_queries_en and search_queries_ka."""
    parsed_skills = {
        "primary_role": "Customer Care Agent",
        "target_industry": "Customer Support",
        "search_queries_en": ["customer support representative", "client care agent"],
        "search_queries_ka": ["მომხმარებელთა მხარდაჭერა", "ქოლ ცენტრი"],
        "negative_keywords": ["qa", "testing", "developer"],
        "experience_years": 2.0,
    }

    pkg = build_search_queries(parsed_skills)
    assert pkg["search_queries_en"] == ["customer support representative", "client care agent"]
    assert pkg["search_queries_ka"] == ["მომხმარებელთა მხარდაჭერა", "ქოლ ცენტრი"]
    assert pkg["negative_keywords"] == ["qa", "testing", "developer"]

    # Verify that Georgian queries appear in jobs_ge_urls
    jobs_ge_urls = pkg.get("jobs_ge_urls") or []
    assert len(jobs_ge_urls) > 0
    # Zero QA default terms in jobs_ge_urls
    assert not any("q=QA" in u or "q=Tester" in u for u in jobs_ge_urls)


# ============================================================================
# Criterion 3: Portal Detector Identifies All 23+ Portals and JSON-LD
# ============================================================================
def test_portal_detector_identifies_all_23_portals_and_json_ld():
    """Verify portal detection covers all 23+ portals and extracts Schema.org JSON-LD."""
    portal_urls = {
        "jobs.ge": "https://jobs.ge/ge/?view=jobs&id=551234",
        "hr.ge": "https://www.hr.ge/search-posting/12345",
        "hr.gov.ge": "https://hr.gov.ge/JobPosting/123",
        "headhunter.ge": "https://headhunter.ge/vacancy/998",
        "studentjob.ge": "https://studentjob.ge/vacancies/456",
        "jobs.ss.ge": "https://jobs.ss.ge/ka/vakansia/789",
        "myjobs.ge": "https://myjobs.ge/vacancy/321",
        "djinni.co": "https://djinni.co/jobs/12345-support-specialist/",
        "dou.ua": "https://jobs.dou.ua/vacancies/78910/",
        "justjoin.it": "https://justjoin.it/offers/support-engineer",
        "remotive.com": "https://remotive.com/remote-jobs/support/1234",
        "himalayas.app": "https://himalayas.app/companies/tech/jobs/support",
        "remoteok.com": "https://remoteok.com/remote-jobs/12345",
        "weworkremotely.com": "https://weworkremotely.com/remote-jobs/1234",
        "wellfound.com": "https://wellfound.com/jobs/9999",
        "greenhouse": "https://boards.greenhouse.io/company/jobs/112233",
        "lever": "https://jobs.lever.co/company/abc-def-123",
        "ashby": "https://jobs.ashbyhq.com/company/45678",
        "workable": "https://apply.workable.com/company/j/XYZ123",
        "smartrecruiters": "https://jobs.smartrecruiters.com/company/789",
        "recruitee": "https://company.recruitee.com/o/support-agent",
        "bamboohr": "https://company.bamboohr.com/careers/55",
        "ge_direct_careers": "https://careers.bog.ge/vacancies/1234",
        "linkedin": "https://www.linkedin.com/jobs/view/4011223344/",
    }

    for expected_portal, url in portal_urls.items():
        detected = detect_portal(url)
        assert detected == expected_portal, f"Failed detecting {expected_portal} from {url}, got {detected}"

    # Verify Schema.org JSON-LD extraction
    sample_html = """
    <html>
      <head>
        <script type="application/ld+json">
        {
          "@context": "https://schema.org",
          "@type": "JobPosting",
          "title": "Senior Support Specialist",
          "hiringOrganization": {
            "@type": "Organization",
            "name": "Global Tech Services"
          },
          "description": "We are seeking a customer-oriented Senior Support Specialist with Zendesk and Intercom.",
          "jobLocation": {
            "@type": "Place",
            "address": {
              "addressLocality": "Tbilisi",
              "addressCountry": "GE"
            }
          }
        }
        </script>
      </head>
      <body><h1>Regular page</h1></body>
    </html>
    """
    extracted = extract_json_ld_job_posting(sample_html)
    assert extracted is not None, "JSON-LD JobPosting was not parsed from HTML"
    assert extracted.get("title") == "Senior Support Specialist"
    assert extracted.get("company") == "Global Tech Services"
    assert "Zendesk" in str(extracted.get("description_text") or extracted.get("description") or "")


# ============================================================================
# Criterion 4: Groundedness Guard Flags Hallucinations & Exaggerations
# ============================================================================
def test_groundedness_guard_anti_hallucination_and_anti_exaggeration():
    """Verify groundedness_guard flags inflation of years, headcount, metrics, and certifications."""
    ground_truth = {
        "candidate": {"full_name": "Alex Example"},
        "experience_years": 3.0,
        "max_allowed_years": 3.0,
        "verified_skills": ["Customer Support", "Zendesk", "SQL"],
        "education": [{"degree": "M.Sc. in Economics", "institution": "Tbilisi State University"}],
        "work_history": [
            {"company": "EPAM Systems", "role_title": "Support Specialist", "is_leadership": False}
        ],
    }

    # 1. Experience-year inflation (> 3 years)
    inflated_years_text = "Experienced professional with over 8 years of hands-on industry experience in technical support."
    violations_years = check_groundedness(inflated_years_text, ground_truth)
    assert any("year" in v.lower() for v in violations_years), f"Years inflation not caught: {violations_years}"

    # 2. Fabricated leadership headcount
    headcount_text = "Successfully led and managed a team of 15 customer support specialists across three shifts."
    violations_hc = check_groundedness(headcount_text, ground_truth)
    assert any("headcount" in v.lower() or "team" in v.lower() or "leadership" in v.lower() for v in violations_hc), f"Headcount fabrication not caught: {violations_hc}"

    # 3. Currency metric / multiplier fabrication
    multiplier_text = "Optimized queue processes saving $2.5M annually and achieving a 10x improvement in throughput."
    violations_mul = check_groundedness(multiplier_text, ground_truth)
    assert any("multiplier" in v.lower() or "currency" in v.lower() or "metric" in v.lower() for v in violations_mul), f"Multiplier fabrication not caught: {violations_mul}"

    # 4. Unverified certifications (candidate has no AWS or ISTQB)
    cert_text = "Certified professional holding ISTQB Advanced Test Manager and AWS Certified Solutions Architect certifications."
    violations_cert = check_groundedness(cert_text, ground_truth)
    assert any("certification" in v.lower() or "istqb" in v.lower() or "aws" in v.lower() for v in violations_cert), f"Unverified certification not caught: {violations_cert}"

    # 5. Clean, grounded text -> Zero violations
    clean_text = "Dedicated Support Specialist with 2.5 years of experience resolving complex customer inquiries in Zendesk and SQL."
    violations_clean = check_groundedness(clean_text, ground_truth)
    assert len(violations_clean) == 0, f"Clean text falsely flagged: {violations_clean}"


# ============================================================================
# Criterion 5: Telegram Format Vacancy Alert (Match %, Gap %, URL, EN & KA)
# ============================================================================
def test_telegram_format_vacancy_alert_bilingual_and_links():
    """Verify Telegram alert output contains Match %, Gap %, missing skills, and clickable URL."""
    sample_job = {
        "title": "Customer Support Representative",
        "company": "FastTech Inc.",
        "portal": "jobs.ge",
        "url": "https://jobs.ge/ge/?view=jobs&id=778899",
        "suitability_score": 85.0,
        "match_score": 85.0,
        "matched_skills": ["Zendesk", "Customer Service", "Live Chat"],
        "missing_skills": ["Salesforce CRM"],
        "mismatch_gap_summary": "Requires Salesforce CRM experience.",
    }

    # English format (Telegram HTML escapes & -> &amp; in href)
    alert_en = telegram_service.format_vacancy_alert(sample_job, language="en")
    assert "85%" in alert_en
    assert "15%" in alert_en
    assert "FastTech Inc." in alert_en
    assert "Zendesk" in alert_en
    assert "Salesforce CRM" in alert_en
    assert "https://jobs.ge/ge/?view=jobs&amp;id=778899" in alert_en

    # Georgian format
    alert_ka = telegram_service.format_vacancy_alert(sample_job, language="ka")
    assert "85%" in alert_ka
    assert "15%" in alert_ka
    assert "FastTech Inc." in alert_ka
    assert "Zendesk" in alert_ka
    assert "https://jobs.ge/ge/?view=jobs&amp;id=778899" in alert_ka


def test_telegram_alert_does_not_invent_work_mode_or_employment_type():
    from app.services.telegram_service import telegram_service

    alert = telegram_service.format_vacancy_alert(
        {"title": "Junior QA Tester", "company": "Example Co", "portal": "linkedin.com", "url": "https://linkedin.com/jobs/view/123"},
        language="en",
    )

    assert "Unknown" in alert
    assert "Full-Time" not in alert
    assert "Onsite" not in alert
    assert "Contractor / B2B" not in alert


# ============================================================================
# Criterion 6: Job Query Service Reconciled Counts & Mutually Exclusive Tiers
# ============================================================================
def test_job_query_service_reconciled_counts_and_mutually_exclusive_tiers():
    """
    Verify that _assign_effective_display_tier guarantees:
    1. Every job has exactly one mutually exclusive tier: DIRECT, ADJACENT, or PUBLIC_INTERNSHIP.
    2. DIRECT + ADJACENT + PUBLIC_INTERNSHIP == ALL.
    """
    test_jobs = [
        {"id": 1, "portal": "jobs.ge", "match_tier": "DIRECT", "title": "Customer Service", "employment_type": "FULL_TIME"},
        {"id": 2, "portal": "hr.ge", "match_tier": "DIRECT", "title": "Helpdesk Specialist", "employment_type": "FULL_TIME"},
        {"id": 3, "portal": "djinni.co", "match_tier": "ADJACENT", "title": "Operations Coordinator", "employment_type": "FULL_TIME"},
        {"id": 4, "portal": "hr.gov.ge", "match_tier": "DIRECT", "title": "Civil Service Support", "employment_type": "FULL_TIME"},
        {"id": 5, "portal": "jobs.ge", "match_tier": "PUBLIC_INTERNSHIP", "title": "Intern Support", "employment_type": "INTERNSHIP"},
    ]

    for j in test_jobs:
        _assign_effective_display_tier(j)

    # Job 4 is from hr.gov.ge -> must be assigned PUBLIC_INTERNSHIP, not DIRECT
    assert test_jobs[3]["_effective_display_tier"] == "PUBLIC_INTERNSHIP"
    # Job 5 is an internship -> must be PUBLIC_INTERNSHIP
    assert test_jobs[4]["_effective_display_tier"] == "PUBLIC_INTERNSHIP"
    # Job 3 is ADJACENT
    assert test_jobs[2]["_effective_display_tier"] == "ADJACENT"
    # Jobs 1 and 2 are DIRECT
    assert test_jobs[0]["_effective_display_tier"] == "DIRECT"
    assert test_jobs[1]["_effective_display_tier"] == "DIRECT"

    all_cnt = len(test_jobs)
    direct_cnt = sum(1 for j in test_jobs if j["_effective_display_tier"] == "DIRECT")
    adj_cnt = sum(1 for j in test_jobs if j["_effective_display_tier"] == "ADJACENT")
    intern_cnt = sum(1 for j in test_jobs if j["_effective_display_tier"] == "PUBLIC_INTERNSHIP")

    assert direct_cnt == 2
    assert adj_cnt == 1
    assert intern_cnt == 2
    assert direct_cnt + adj_cnt + intern_cnt == all_cnt, "Sum of mutually exclusive tiers must equal ALL count"


# ============================================================================
# Criterion 7: Decoupled Telegram and Gmail Dispatch
# ============================================================================
def test_decoupled_telegram_and_gmail_dispatch():
    """Verify that dispatching with channels=['telegram'] never invokes email, and vice versa."""
    from app.db.models import User
    from app.services.digest_service import dispatch_saved_search_digest

    mock_user = User(
        id=9999,
        email="test_user@example.com",
        email_hash="test_user_hash",
        hashed_password="pw",
        full_name="Test Candidate",
        telegram_chat_id="12345678",
        digest_channels="in_app,email,telegram",
    )

    # 1. Strictly Telegram
    res_tg = dispatch_saved_search_digest(
        mock_user,
        channels=["telegram"],
        dry_run=True,
    )
    delivery_tg = res_tg.get("delivery", {})
    assert "telegram" in delivery_tg, "Telegram channel was not included"
    assert "email" not in delivery_tg, "Email should NOT be executed when channels=['telegram']"
    assert "in_app" not in delivery_tg, "In-app should NOT be executed when channels=['telegram']"

    # 2. Strictly Email
    res_email = dispatch_saved_search_digest(
        mock_user,
        channels=["email"],
        dry_run=True,
    )
    delivery_email = res_email.get("delivery", {})
    assert "email" in delivery_email, "Email channel was not included"
    assert "telegram" not in delivery_email, "Telegram should NOT be executed when channels=['email']"
    assert "in_app" not in delivery_email, "In-app should NOT be executed when channels=['email']"


# ============================================================================
# Criterion 8: AI Vacancy Matcher Chunking, Fallback, and Role Demotion
# ============================================================================
def test_ai_vacancy_matcher_chunking_and_demotion():
    """Verify that AIVacancyMatcher evaluates vacancies, demotes negative keywords, and calculates blended scores."""
    candidate_profile = {
        "primary_role": "Customer Service Representative",
        "target_industry": "Customer Support",
        "verified_skills": ["Zendesk", "Customer Support", "Communication"],
        "negative_keywords": ["qa", "quality assurance", "sdet"],
    }

    test_vacancies = [
        {
            "id": "vac-1",
            "title": "Customer Support Specialist",
            "company": "Support Corp",
            "portal": "jobs.ge",
            "description_raw": "Handle customer inquiries via chat and Zendesk.",
            "suitability_score": 75.0,
            "match_tier": "DIRECT",
            "matched_skills": ["Zendesk", "Customer Support"],
            "missing_skills": [],
        },
        {
            "id": "vac-2",
            "title": "Lead QA Engineer",
            "company": "QA Tech",
            "portal": "jobs.ge",
            "description_raw": "Lead the test automation team using Selenium and PyTest.",
            "suitability_score": 70.0,
            "match_tier": "DIRECT",
            "matched_skills": [],
            "missing_skills": ["Selenium", "PyTest"],
        },
    ]

    results = ai_vacancy_matcher.batch_evaluate_vacancies(
        test_vacancies,
        candidate_profile,
        max_vacancies=10,
        chunk_size=6,
    )

    assert "vac-1" in results
    assert "vac-2" in results

    # vac-2 has negative keyword "QA" -> must be demoted
    assert results["vac-2"].is_role_match is False
    assert "qa" in results["vac-2"].mismatch_gap_summary.lower()

    # vac-1 matches Customer Support
    assert results["vac-1"].is_role_match is True


# ============================================================================
# Criterion 9: LinkedIn Boolean Search (EU & EMEA, Contractor/B2B, PT, FT, Experience)
# ============================================================================
def test_linkedin_boolean_search_eu_emea_contract_pt_ft_and_experience():
    """
    Verify LinkedIn Boolean Search builds EU & EMEA remote queries for:
    - Contractor/B2B, Part-Time, and Full-Time
    - Experience filtering (`f_E` + NOT Senior/Lead) for Junior QA / QA Engineer
    - Domain-agnostic B2B Boolean queries for non-QA professions (zero QA leakage)
    """
    # Case A: Junior QA Engineer (1.5 yrs) -> EU & EMEA with Junior QA / QA Engineer & experience filter
    qa_profile = {
        "primary_role": "QA Engineer (Test Design & API Quality)",
        "target_industry": "qa_tech",
        "years_of_experience": 1.5,
        "max_allowed_years": 2.0,
        "search_queries_en": ["Junior QA Engineer", "QA Engineer"],
        "negative_keywords": ["Sales", "Recruiter"],
    }
    qa_pkg = build_search_queries(qa_profile)
    li_qa = qa_pkg.get("linkedin_boolean_queries") or []
    assert len(li_qa) >= 8, f"Expected >= 8 LinkedIn Boolean queries across all 4 market strategies, got {len(li_qa)}"

    regions = {q["region"] for q in li_qa}
    assert {"European Union", "EMEA", "Tbilisi, Georgia"} <= regions
    f_jts = {q["f_jt"] for q in li_qa}
    assert "C" in f_jts and "P" in f_jts and "F,C,P" in f_jts

    for q in li_qa:
        if q.get("strategy") == "georgia_local":
            assert "geoId=106315325" in q["search_url"], "Georgia local strategy must target Tbilisi/Georgia geoId"
        else:
            assert "f_WT=2" in q["search_url"], "Remote strategies must enforce LinkedIn Remote filter (f_WT=2)"
        assert q["experience_filter"] in ("1,2", "2,3"), f"Junior QA must filter experience: {q}"
        assert "NOT (" in q["boolean_query"] and "Senior" in q["boolean_query"]
        assert "Junior QA" in q["boolean_query"] or "QA Engineer" in q["boolean_query"]
        if q.get("strategy") != "georgia_local":
            assert "B2B" in q["boolean_query"] or "contractor" in q["boolean_query"].lower() or "part-time" in q["boolean_query"].lower()

    # Case B: Non-QA profession (Customer Service) -> B2B/Contractor + PT + FT across EU & EMEA with ZERO QA terms
    cs_profile = {
        "primary_role": "Customer Support Specialist",
        "target_industry": "customer_service",
        "years_of_experience": 3.0,
        "search_queries_en": ["Customer Support Specialist", "Client Care Representative"],
        "negative_keywords": ["QA Engineer", "Software Developer"],
    }
    cs_pkg = build_search_queries(cs_profile)
    li_cs = cs_pkg.get("linkedin_boolean_queries") or []
    assert len(li_cs) >= 8
    for q in li_cs:
        # Must target Customer Support, and QA Engineer must ONLY appear in NOT (...) clause
        before_not = q["boolean_query"].split("NOT (")[0]
        assert "Customer Support" in before_not
        assert "QA" not in before_not, f"QA leaked into positive LinkedIn Boolean clause: {q['boolean_query']}"
        assert "QA Engineer" in q["boolean_query"].split("NOT (")[1]

    # Case C: LinkedInScraper card parsing enforces experience ceiling for junior candidates
    sample_linkedin_html = """
    <ul>
      <li>
        <div class="base-card job-search-card">
          <a class="base-card__full-link" href="https://www.linkedin.com/jobs/view/4011223344/?trk=public">Link</a>
          <h3 class="base-search-card__title">Junior QA Engineer (Remote B2B)</h3>
          <h4 class="base-search-card__subtitle">EuroTech GmbH</h4>
          <span class="job-search-card__location">European Union (Remote)</span>
          <time datetime="2026-11-30">2 days ago</time>
        </div>
      </li>
      <li>
        <div class="base-card job-search-card">
          <a class="base-card__full-link" href="https://www.linkedin.com/jobs/view/4099887766/?trk=public">Link</a>
          <h3 class="base-search-card__title">Senior Principal QA Lead</h3>
          <h4 class="base-search-card__subtitle">Enterprise Corp</h4>
          <span class="job-search-card__location">EMEA (Remote)</span>
          <time datetime="2026-11-30">1 day ago</time>
        </div>
      </li>
    </ul>
    """
    parsed_cards = linkedin_scraper.parse_cards_html(
        sample_linkedin_html,
        query_meta=li_qa[0],
        candidate_languages=["English"],
        max_allowed_years=2.0,
    )
    assert len(parsed_cards) == 1, f"Senior QA Lead should be filtered out for junior candidate: {parsed_cards}"
    assert parsed_cards[0]["title"] == "Junior QA Engineer (Remote B2B)"
    assert parsed_cards[0]["employment_type"] == "CONTRACT_B2B"
    assert parsed_cards[0]["portal"] == "linkedin.com"


# ============================================================================
# Criterion 10: Draft QA Engineer Profile Is Never Valid for Any User
# ============================================================================
def test_draft_qa_engineer_profile_is_never_valid():
    """Verify that blank drafts and QA Engineer placeholder drafts are rejected for any user."""
    from app.db.models import CandidateProfile
    from app.routers.jobs import _is_profile_uploaded_for_user

    # 1. Blank draft created on signup
    blank_draft = CandidateProfile(
        user_id=101,
        full_name="New User",
        email="newuser@example.com",
        raw_markdown="",
        parsed_skills={"user_uploaded": False, "profile_status": "draft", "owner_email": "newuser@example.com", "all_skills": []},
    )
    assert _is_profile_uploaded_for_user(blank_draft, "newuser@example.com") is False

    # 2. QA Engineer placeholder draft (even if skills were seeded)
    qa_draft = CandidateProfile(
        user_id=102,
        full_name="Sample QA Candidate",
        email="qa.candidate@example.com",
        raw_markdown="# Sample QA Automation & API Testing Engineer",
        parsed_skills={
            "user_uploaded": False,
            "profile_status": "draft",
            "owner_email": "alice@example.com",
            "all_skills": ["Playwright", "Python"],
        },
    )
    assert _is_profile_uploaded_for_user(qa_draft, "alice@example.com") is False

    # 3. AI Vacancy Matcher enforces experience ceiling for Junior QA candidate
    junior_qa_prof = {
        "primary_role": "Junior QA Engineer",
        "target_industry": "qa_tech",
        "years_of_experience": 1.0,
        "max_allowed_years": 2.0,
        "verified_skills": ["Playwright", "Python", "REST API"],
    }
    res_exp = ai_vacancy_matcher.batch_evaluate_vacancies(
        [
            {"id": "j1", "title": "Junior QA Engineer (B2B Remote)", "company": "EU Startup", "portal": "linkedin.com", "suitability_score": 82.0},
            {"id": "s1", "title": "Senior Staff QA Automation Lead", "company": "BigCorp", "portal": "linkedin.com", "suitability_score": 78.0},
        ],
        junior_qa_prof,
    )
    assert res_exp["j1"].is_role_match is True
    assert res_exp["s1"].is_role_match is False
    assert "experience" in res_exp["s1"].mismatch_gap_summary.lower()

