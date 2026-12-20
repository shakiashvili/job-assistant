"""Offline release checks shared across search, CV, digest and application workflows."""
from urllib.parse import parse_qs, urlparse

import pytest
from sqlmodel import SQLModel, Session, select, create_engine

from app.db.models import JobPosting, User, UserJobMatch
from app.services.cv_pivot_adapter import detect_vacancy_target_domain, _extract_academic_skills_from_education
from app.services.digest_service import _job_matches_saved_filter
from app.services.georgian_utils import transliterate_name_to_ka
from app.services.gmail_service import gmail_service
from app.services.job_query_service import JobFilters, _add_location_and_scope_conds, _build_order_clauses, matches_experience_level_filter
from app.services.scrapers.base_scraper import classify_georgia_b2b_suitability, infer_employment_type, infer_remote_type
from app.services.scrapers.linkedin_scraper import linkedin_scraper
from app.services.scrapers.query_builder import build_search_queries
from app.services.scrapers.scraper_orchestrator import ScraperOrchestrator


@pytest.mark.parametrize("source,expected", [
    ("Alex", "ალეხ"), ("EXAMPLE", "ექამპლე"), ("Alex Example", "ალეხ ექამპლე"),
    ("გიორგი", "გიორგი"), ("Xatia", "ხატია"),
])
def test_name_tokens(source, expected):
    assert transliterate_name_to_ka(source) == expected


def test_urls_and_query_evidence():
    plan = build_search_queries({"primary_role": "Financial Analyst", "target_industry": "finance_accounting"})
    li = [q for q in plan["linkedin_boolean_queries"] if q.get("remote_b2b")]
    assert len(li) == 3
    for q in li:
        for key in ("search_url", "guest_api_url"):
            params = parse_qs(urlparse(q[key]).query)
            assert params["f_WT"] == ["2"] and params["f_JT"] == ["C"]
            assert params["keywords"] == [q["boolean_query"]]
        pos, neg = q["boolean_query"].split("NOT (")
        assert '"remote"' in pos and "contractor" in pos and "QA" not in pos
        assert "onsite" in neg and "hybrid" in neg
    xrays = [q for q in plan["xray_queries"] if q.get("remote_b2b")]
    assert len(xrays) == 5
    for q in xrays:
        term = parse_qs(urlparse(q["search_url"]).query)["q"][0]
        assert '"remote" (' in term and '"contractor"' in term
        assert "-hybrid" in term and "-onsite" in term and "full-time" not in term


def test_remote_b2b_linkedin_queries_require_remote_and_contractor():
    plan = build_search_queries({"primary_role": "QA Engineer", "target_industry": "qa_tech"})
    for item in (q for q in plan["linkedin_boolean_queries"] if q.get("remote_b2b")):
        assert item["f_wt"] == "2" and item["f_jt"] == "C"
        query = item["boolean_query"].lower()
        assert '"remote"' in query and "contractor" in query and " and " in query
        assert "not (" in query and "hybrid" in query
    for item in (q for q in plan["xray_queries"] if q.get("remote_b2b")):
        term = parse_qs(urlparse(item["search_url"]).query)["q"][0].lower()
        assert '"remote"' in term and "contractor" in term


def test_linkedin_strict_cards_and_opt_in(monkeypatch):
    monkeypatch.delenv("ENABLE_LINKEDIN_PUBLIC_SCRAPE", raising=False)
    assert ScraperOrchestrator()._build_portal_coro("linkedin.com", {"linkedin_urls": ["test"]}, [], [], 2)[0] is None
    titles = ["QA Remote Contractor", "QA Hybrid Contractor", "QA On-site Contractor", "QA Remote",
              "QA Remote No Contractors", "QA Remote Contract", "QA Contractor", "QA Remote B2B Contractor"]
    html = "".join(f'<li><a href="https://www.linkedin.com/jobs/view/{i}">Job</a><h3>{title}</h3>'
                   '<span class="job-search-card__location">Tbilisi, Georgia</span></li>'
                   for i, title in enumerate(titles))
    strict = linkedin_scraper.parse_cards_html(html, query_meta={"remote_b2b": True})
    assert [j["title"] for j in strict] == [titles[0], titles[-1]]
    assert not linkedin_scraper.parse_cards_html(html)[1]["is_remote"]


def test_saved_digest_matches_database_filter():
    db = create_engine("sqlite://")
    JobPosting.__table__.create(db)
    with Session(db) as session:
        for i, (work, emp, desc) in enumerate([
            ("REMOTE", "CONTRACT_B2B", "Open to independent contractors"),
            ("HYBRID", "CONTRACT_B2B", ""), ("ONSITE", "CONTRACT_B2B", ""),
            ("REMOTE", "FULL_TIME", ""), ("REMOTE", "UNKNOWN", ""),
            ("REMOTE", "CONTRACT_B2B", "No contractors"), ("REMOTE", "CONTRACT_B2B", "Matched Query: contractor"),
        ]):
            session.add(JobPosting(title="Tester", company="Acme", portal="linkedin.com", is_remote=True,
                                   url=f"https://example.org/{i}", external_id=str(i), remote_type=work,
                                   employment_type=emp, description_raw=desc))
        session.commit()
        f = JobFilters(country=None, city=None, remote_type=None, salary_min=None, employment_type=None,
                       only_saved=False, only_new=False, b2b_only=True, include_filtered=True, posted_within_days=None)
        conds = []
        _add_location_and_scope_conds(conds, f, None)
        assert [j.external_id for j in session.exec(select(JobPosting).where(*conds))] == ["0"]
        match = UserJobMatch(user_id=1, job_posting_id=1, suitability_score=90)
        assert [j.external_id for j in session.exec(select(JobPosting))
                if _job_matches_saved_filter(j, match, {"b2b_only": True}, 50)] == ["0"]


def test_portal_signals():
    assert infer_remote_type(True, "Berlin", "Onsite only") == "ONSITE"


def test_discovery_order_has_stable_job_id_tiebreaker():
    from sqlmodel import col

    order = _build_order_clauses("newest", col(JobPosting.suitability_score))
    assert order[-1].element.name == "id"


def test_portal_discovery_pushes_page_and_total_to_sql(monkeypatch):
    from datetime import UTC, datetime, timedelta
    from unittest.mock import patch

    from app.services import job_query_service as query
    from app.services.job_query_service import JobFilters

    db = create_engine("sqlite://")
    SQLModel.metadata.create_all(db)
    with Session(db) as session:
        user = User(id=None, email="guest@talentflow.local", hashed_password="x", full_name="Bench")
        session.add(user)
        session.flush()
        user_id = user.id
        for i in range(9):
            session.add(JobPosting(
                title=f"Role {i}", company=f"Company {i}", portal="greenhouse.io", external_id=str(i),
                url=f"https://example.test/{i}", description_raw="", suitability_score=80,
                published_at=datetime.now(UTC) - timedelta(minutes=i),
            ))
        session.commit()

    filters = JobFilters(page=2, limit=3, portal="greenhouse.io", min_score=0, include_filtered=True,
                         industry=None, search=None, technology=None, language=None, country=None, city=None,
                         remote_type=None, salary_min=None, employment_type=None, only_saved=False,
                         only_new=False, b2b_only=False, posted_within_days=None, sort_by="newest",
                         include_dismissed=False, status=None, tier=None, geo_eligible_only=False,
                         experience_level=None)
    with patch.object(query, "engine", db), patch.object(query, "init_db"), \
         patch.object(query.ground_truth_store, "get_profile_record", return_value={}), \
         patch.object(query, "_serialize_and_filter_rows", side_effect=lambda rows, *_: [r.model_dump(mode="json") for r in rows]), \
         patch.object(query, "_assign_effective_display_tier", side_effect=lambda item: item.update(_effective_display_tier="DIRECT")):
        result = query.query_jobs_paginated(filters, User(id=None, email="guest@talentflow.local", hashed_password="x", full_name="Bench"), lambda *_: True)
    assert result["total"] == 9
    assert len(result["items"]) == 3
    assert result["items"][0]["external_id"] == "3"
    db.dispose()
    assert infer_remote_type(True, "Remote", explicit_workplace="hybrid") == "HYBRID"
    assert infer_employment_type("contract") == "CONTRACT"
    assert infer_employment_type("full_time", "B2B sales manager") == "FULL_TIME"
    assert infer_employment_type("", "QA", "Independent contractor") == "CONTRACT_B2B"
    assert not classify_georgia_b2b_suitability(location_text="EMEA", title="Remote Analyst")["georgia_eligible"]
    assert not classify_georgia_b2b_suitability(location_text="Worldwide", description="EU residents only")["georgia_eligible"]
    assert not matches_experience_level_filter({"title": "Team Lead", "experience_min_years": 5}, "senior")
    assert not matches_experience_level_filter({"title": "Junior Tester", "description_raw": "Requires 5+ years of experience"}, "junior")


def test_academic_alignment_and_specialization():
    edu = {"degree": "Economics", "coursework": "Econometrics, Macroeconomics"}
    plan = build_search_queries({"primary_role": "QA Engineer", "target_industry": "qa_tech", "education": [edu]})
    assert "econometrics" in plan["adjacent_keywords"]
    assert "Econometrics" in _extract_academic_skills_from_education([edu])
    for title, expected in [("QA Analyst", "qa_tech"), ("IT Support Analyst", "technical_support"),
                            ("Financial Analyst", "finance_accounting"), ("Data Analyst", "data_analytics")]:
        assert detect_vacancy_target_domain(job_title=title, description="") == expected


def test_ambiguous_email_does_not_trigger_second_transport(monkeypatch):
    user = User(id=1, email="test@example.org", hashed_password="x", gmail_oauth_token={"access_token": "fixture"})
    monkeypatch.setattr(gmail_service, "is_configured", lambda: True)
    monkeypatch.setattr(gmail_service, "_build_gmail_api_client", lambda user: None)
    monkeypatch.setattr(gmail_service, "send_email_smtp", lambda **kwargs: pytest.fail("second transport attempted"))
    monkeypatch.setattr("app.services.gmail_service.get_smtp_config", lambda: {"configured": True})
    args = dict(user=user, recipient_email="hr@example.org", subject="Role", body_text="Hello", mode="send")
    assert gmail_service.dispatch_email(**args)["status"] == "unconfirmed"
    res = gmail_service.dispatch_email(**args, pdf_path="/missing-cv.pdf")
    assert res["status"] == "attachment_missing" and not res["pdf_attached"]
