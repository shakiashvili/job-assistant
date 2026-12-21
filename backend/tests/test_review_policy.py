import uuid

import pytest
from sqlmodel import Session

from app.db.database import engine
from app.db.models import JobPosting, SavedSearch, User, UserJobMatch
from app.services.digest_service import _job_matches_saved_filter, collect_saved_search_digest
from app.services.job_query_service import (
    _serialize_job_row, matches_experience_level_filter, passes_policy,
)
from app.services.scrapers.base_scraper import (
    classify_georgia_b2b_suitability, infer_employment_type, infer_remote_type,
)
from app.services.url_dedup import cluster_cross_portal_jobs


@pytest.mark.parametrize("description,remote,eligible,review", [
    ("Fully remote, full-time independent contractor, worldwide", True, True, False),
    ("Remote B2B, EMEA", True, False, True),
    ("Remote contractor, Germany residents only", False, False, False),
    ("Remote permanent employee, no contractors", False, False, False),
    ("B2B sales manager, remote", False, False, True),
    ("Remote after mandatory office onboarding, worldwide contractor", False, False, True),
    ("Remote contractor, Atlanta, Georgia, US work authorization required", False, False, False),
    ("Tbilisi hybrid internship", False, False, False),
    ("დისტანციური სამუშაო, დამოუკიდებელი კონტრაქტორი, საქართველოდან", True, True, False),
    ("დისტანციური სამუშაო, დამოუკიდებელი კონტრაქტორი, მხოლოდ გერმანიის რეზიდენტები", False, False, False),
    ("Remote. Matched Query: contractor worldwide", False, False, True),
])
def test_evidence_policy(description, remote, eligible, review):
    mode = infer_remote_type(False, "", description)
    job = JobPosting(title="QA", portal="test", company="Acme", url="https://example.org/1",
                     external_id="1", description_raw=description, remote_type=mode,
                     is_remote=mode == "REMOTE", employment_type=infer_employment_type(None, "QA", description))
    card = _serialize_job_row(job, False, defer_details=True)
    match = UserJobMatch(user_id=1, job_posting_id=1, suitability_score=90)
    for filters, expected in [({"b2b_only": True}, remote),
                              ({"geo_eligible_only": True, "b2b_only": True}, eligible),
                              ({"needs_review": True}, review)]:
        assert passes_policy(card, filters) is expected
        assert _job_matches_saved_filter(job, match, filters, 10) is expected


def test_unknown_conflict_and_identity():
    assert infer_employment_type() == infer_remote_type(False) == "UNKNOWN"
    assert infer_remote_type(False, explicit_workplace="office") == "ONSITE"
    assert infer_employment_type("Full-time") == "FULL_TIME"
    assert not classify_georgia_b2b_suitability(portal="jobs.ge", title="Remote QA Engineer",
                                               description="Permanent full-time employee")["b2b_ready"]
    job = JobPosting(title="Junior Tester", description_raw="Requires 5+ years of experience",
                     company="Acme", portal="a", url="https://example.org/1", external_id="1")
    item = _serialize_job_row(job, False, defer_details=True)
    assert item["experience_level_band"] == "CONFLICT" and item["experience_evidence"] == "5+ years"
    assert not matches_experience_level_filter(item, "junior")
    second = dict(item, portal="b", url="https://example.org/2", target_email="second@example.org")
    mirror = dict(second, portal="c", url=item["url"] + "?utm_source=test", suitability_score=99)
    rows = cluster_cross_portal_jobs([item, second, mirror])
    assert len(rows) == 2 and len(rows[0]["source_urls"]) == 2
    assert not rows[0]["target_email"] and rows[0]["suitability_score"] != 99


def test_digest_past_shortlist():
    tag = uuid.uuid4().hex
    with Session(engine) as session:
        user = User(email=f"{tag}@example.org", hashed_password="unused")
        session.add(user)
        session.flush()
        uid = user.id
        session.add(SavedSearch(user_id=uid, name="Georgia", notify_on_new=True,
                                filters={"b2b_only": True, "geo_eligible_only": True}))
        for n in range(253):
            url = f"https://example.org/{tag}/{n}" if n != 252 else f"https://example.org/{tag}/251?utm_source=b"
            job = JobPosting(portal="a" if n != 252 else "b", external_id=f"{tag}-{n}",
                             title="QA Engineer", company="Acme Solutions", url=url, remote_type="REMOTE",
                             is_remote=True, employment_type="CONTRACT_B2B",
                             description_raw="Remote contractor, worldwide" if n >= 250 else "Germany residents only")
            session.add(job)
            session.flush()
            session.add(UserJobMatch(user_id=uid, job_posting_id=job.id, suitability_score=95 if n < 250 else 80))
        session.commit()
    from app.services.job_query_service import JobFilters, query_jobs_paginated
    with Session(engine) as session:
        current_user = session.get(User, uid)
    filters = JobFilters(page=1, limit=1, portal=None, min_score=0, include_filtered=False,
                         industry=None, search=None, technology=None, language=None, country=None, city=None,
                         remote_type=None, salary_min=None, employment_type=None, only_saved=False,
                         only_new=False, b2b_only=True, posted_within_days=None, sort_by="newest",
                         include_dismissed=False, status=None, tier=None, geo_eligible_only=True,
                         experience_level=None)
    first = query_jobs_paginated(filters, current_user, lambda *_: True)
    assert first["total"] == first["total_pages"] == 2
    assert query_jobs_paginated(filters, current_user, lambda *_: True)["items"][0]["id"] == first["items"][0]["id"]
    filters.page = 2
    second = query_jobs_paginated(filters, current_user, lambda *_: True)
    assert second["items"][0]["id"] != first["items"][0]["id"]
    result = collect_saved_search_digest(uid, include_all_vacancies=False)
    assert result["total_matches"] == 2
    assert any(row["url"].endswith("/250") for row in result["groups"][0]["matches"])


def test_separate_search_tracks():
    from urllib.parse import parse_qs, urlsplit
    from app.services.scrapers.query_builder import ROLE_FAMILIES, family_searches

    for family, terms in ROLE_FAMILIES.items():
        data = family_searches(family, 2)
        for source in ("linkedin_boolean_queries", "xray_queries"):
            strict = [entry for entry in data[source] if entry.get("remote_b2b")]
            assert strict
            for entry in strict:
                params = parse_qs(urlsplit(entry["search_url"]).query)
                if source == "linkedin_boolean_queries":
                    assert params["f_WT"] == ["2"] and params["f_JT"] == ["C"]
                    query = params["keywords"][0]
                else:
                    query = params["q"][0]
                    assert "site:" in query
                assert terms[0] in query and "remote" in query.lower() and "contractor" in query.lower()
                assert all(other[0] not in query for key, other in ROLE_FAMILIES.items() if key != family)
