"""Regression coverage for profile search planning and listing evidence."""

from app.services.scrapers.linkedin_scraper import _select_fair_queries, linkedin_scraper


def test_linkedin_query_budget_keeps_all_market_strategies_represented():
    entries = [
        {"id": "local", "strategy": "georgia_local"},
        {"id": "eu_b2b", "strategy": "eu_emea_remote", "region": "European Union"},
        {"id": "emea_b2b", "strategy": "eu_emea_remote", "region": "EMEA"},
        {"id": "eu_pt", "strategy": "part_time_freelance"},
        {"id": "emea_full", "strategy": "eu_emea_remote"},
        {"id": "us_b2b", "strategy": "us_global_b2b"},
        {"id": "linkedin_global_part_time_freelance", "strategy": "part_time_freelance"},
    ]

    selected = _select_fair_queries(entries, 4)

    assert {item["id"] for item in selected} == {"local", "emea_b2b", "us_b2b", "linkedin_global_part_time_freelance"}
    assert len(_select_fair_queries(entries, 20)) == len(entries)


def test_linkedin_filters_are_not_listing_evidence():
    html = """
    <li>
      <a class="base-card__full-link" href="https://www.linkedin.com/jobs/view/1234567890/?trk=feed">Job</a>
      <h3 class="base-search-card__title">Junior QA Tester</h3>
      <h4 class="base-search-card__subtitle">Example Co</h4>
      <span class="job-search-card__location">Tbilisi, Georgia</span>
    </li>
    """

    job = linkedin_scraper.parse_cards_html(
        html,
        query_meta={"region": "Worldwide", "f_jt": "F,C,P", "boolean_query": "QA Tester"},
    )[0]

    assert job["market"] == "UNKNOWN"
    assert job["remote_type"] == "UNKNOWN"
    assert job["employment_type"] == "UNKNOWN"
    assert job["description_raw"] == ""
    assert job["matched_query"] == "QA Tester"
    assert job["capture_incomplete"] is True


def test_linkedin_hybrid_label_is_retained_as_listing_evidence():
    html = """
    <li>
      <a class="base-card__full-link" href="https://www.linkedin.com/jobs/view/1234567891/">Job</a>
      <h3 class="base-search-card__title">QA Tester (Hybrid)</h3>
      <h4 class="base-search-card__subtitle">Example Co</h4>
      <span class="job-search-card__location">Tbilisi, Georgia</span>
    </li>
    """

    job = linkedin_scraper.parse_cards_html(html)[0]

    assert job["remote_type"] == "HYBRID"
    assert job["market"] == "UNKNOWN"
