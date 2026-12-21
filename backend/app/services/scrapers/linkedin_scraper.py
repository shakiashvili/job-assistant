import hashlib
import logging
import os
import re
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse, parse_qs, urlencode
from bs4 import BeautifulSoup

from .base_scraper import (
    BasePortalScraper,
    has_contractor_evidence,
    evaluate_remote_and_language_gate,
    parse_portal_published_at,
    sanitize_company_name,
    sort_jobs_newest as _sort_newest,
)

logger = logging.getLogger(__name__)

_LINKEDIN_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.linkedin.com/jobs/search/",
}

_SENIOR_TITLE_RE = re.compile(
    r"\b(senior|sr\.?|lead|principal|staff|architect|director|vp|head\s+of|manager)\b",
    re.IGNORECASE,
)


def _to_guest_api_url(url: str) -> str:
    """Converts a standard linkedin.com/jobs/search URL to LinkedIn's public guest search endpoint."""
    raw = str(url or "").strip()
    if not raw:
        return ""
    if "/jobs-guest/jobs/api/seeMoreJobPostings/search" in raw:
        return raw
    parsed = urlparse(raw)
    qs = parse_qs(parsed.query, keep_blank_values=False)
    flat_params = {k: v[0] for k, v in qs.items() if v}
    flat_params.setdefault("start", "0")
    return f"https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search?{urlencode(flat_params)}"


def _infer_employment_type(query_meta: Optional[Dict[str, Any]], title: str, text_blob: str) -> str:
    """Infer only from listing fields; LinkedIn query filters are not job evidence."""
    blob = f"{title} {text_blob}".lower()
    if has_contractor_evidence(blob):
        return "CONTRACT_B2B"
    if any(k in blob for k in ("part-time", "part time")):
        return "PART_TIME"
    if any(k in blob for k in ("full-time", "full time")):
        return "FULL_TIME"
    return "UNKNOWN"


def _select_fair_queries(entries: List[Dict[str, Any]], budget: int) -> List[Dict[str, Any]]:
    """Reserve budget for local, regional, global B2B and global part-time searches."""
    if budget <= 0 or not entries:
        return []
    local = next((q for q in entries if q.get("strategy") == "georgia_local"), None)
    regional = next(
        (q for q in entries if q.get("strategy") in ("eu_emea_remote", "european_union_remote") and str(q.get("region", "")).upper() == "EMEA"),
        None,
    ) or next((q for q in entries if q.get("strategy") in ("eu_emea_remote", "european_union_remote")), None)
    priorities = (
        lambda q: q is local,
        lambda q: q is regional,
        lambda q: q.get("strategy") == "us_global_b2b",
        lambda q: q.get("id") == "linkedin_global_part_time_freelance",
    )
    selected: List[Dict[str, Any]] = []
    selected_ids: set[str] = set()
    for matches in priorities:
        item = next((q for q in entries if matches(q) and str(q.get("id")) not in selected_ids), None)
        if item is not None and len(selected) < budget:
            selected.append(item)
            selected_ids.add(str(item.get("id")))
    for item in entries:
        if len(selected) >= budget:
            break
        if str(item.get("id")) not in selected_ids:
            selected.append(item)
            selected_ids.add(str(item.get("id")))
    return selected


class LinkedInScraper(BasePortalScraper):
    """
    Reactive LinkedIn Public Jobs Search Scraper using Boolean Queries for EU & EMEA:
    - Consumes ONLY dynamically generated `linkedin_boolean_queries` or `search_urls` from `query_builder.py`.
    - Zero hardcoded QA defaults: returns `[]` immediately when no profile-driven query is supplied.
    - Supports Contractor / B2B, Part-Time, and Full-Time remote searches across European Union and EMEA.
    - Enforces candidate experience ceiling (`max_allowed_years`) and remote/language gates.
    """

    portal_name = "linkedin.com"

    def parse_cards_html(
        self,
        html: str,
        *,
        query_meta: Optional[Dict[str, Any]] = None,
        candidate_languages: Optional[List[str]] = None,
        max_allowed_years: Optional[float] = None,
    ) -> List[Dict[str, Any]]:
        """Parses LinkedIn public guest job search cards cleanly without network I/O (unit-testable)."""
        if not html:
            return []
        soup = BeautifulSoup(html, "html.parser")
        cards = soup.select("li, div.base-card, div.job-search-card")
        seen_urls: set[str] = set()
        results: List[Dict[str, Any]] = []

        bool_q = str((query_meta or {}).get("boolean_query") or "").strip()

        for card in cards:
            link_el = card.select_one("a.base-card__full-link, a[href*='/jobs/view/']")
            title_el = card.select_one("h3.base-search-card__title, h3, .sr-only")
            comp_el = card.select_one("h4.base-search-card__subtitle, .hidden-nested-link")
            loc_el = card.select_one("span.job-search-card__location")
            time_el = card.select_one("time")

            if not link_el or not title_el:
                continue

            raw_href = str(link_el.get("href") or "").strip()
            if not raw_href:
                continue
            clean_url = raw_href.split("?")[0]
            if clean_url in seen_urls:
                continue
            seen_urls.add(clean_url)

            title = " ".join(title_el.get_text(" ", strip=True).split())
            if not title:
                continue

            # Enforce junior/early-career experience guard directly on LinkedIn titles
            if max_allowed_years is not None and max_allowed_years <= 2.5:
                if _SENIOR_TITLE_RE.search(title) and not re.search(r"\b(junior|jr\.?|intern|trainee|entry)\b", title, re.I):
                    continue

            company = sanitize_company_name(
                comp_el.get_text(" ", strip=True) if comp_el else "",
                fallback="LinkedIn Employer",
            )
            loc_text = loc_el.get_text(" ", strip=True) if loc_el else ""
            pub_raw = str(time_el.get("datetime") or time_el.get_text(" ", strip=True)) if time_el else None
            pub_dt, pub_str = parse_portal_published_at(pub_raw)

            emp_type = _infer_employment_type(query_meta, title, loc_text)
            is_rem, gate_status, _, langs = evaluate_remote_and_language_gate(
                title=title,
                description="",
                location_text=loc_text,
                portal=self.portal_name,
                candidate_languages=candidate_languages,
            )
            if gate_status == "FILTERED_OUT":
                continue

            ext_m = re.search(r"/jobs/view/(?:[^/]+-)?(\d+)", clean_url)
            ext_id = f"linkedin-{ext_m.group(1)}" if ext_m else f"linkedin-{hashlib.md5(clean_url.encode()).hexdigest()[:12]}"

            has_hybrid = bool(re.search(r"\bhybrid\b", f"{title} {loc_text}", re.I))
            has_onsite = bool(re.search(r"\b(on[- ]?site|in[- ]office)\b", f"{title} {loc_text}", re.I))
            if re.search(r"\b(?:non[- ]?|not |no )remote\b", f"{title} {loc_text}", re.I):
                is_rem = False
            remote_type = "HYBRID" if has_hybrid else ("ONSITE" if has_onsite else ("REMOTE" if is_rem else "UNKNOWN"))
            if query_meta and query_meta.get("remote_b2b"):
                if not re.search(r"\b(?:remote|work from anywhere|work from home)\b", f"{title} {loc_text}", re.I):
                    continue
                if remote_type != "REMOTE" or emp_type != "CONTRACT_B2B":
                    continue
            results.append({
                "portal": self.portal_name,
                "external_id": ext_id,
                "title": title,
                "company": company,
                "url": clean_url,
                "market": "UNKNOWN",
                "is_remote": remote_type == "REMOTE",
                "remote_type": remote_type,
                "employment_type": emp_type,
                "location": loc_text,
                "country": "",
                "channel": "WEB_FORM",
                "detected_languages": langs,
                "language_requirements": langs,
                "description_raw": "",
                "matched_query": bool_q,
                "capture_incomplete": True,
                "field_evidence": {"location": loc_text or None, "description": None, "employment_type": title if emp_type != "UNKNOWN" else None},
                "posting_date": pub_str,
                "published_at": pub_dt,
                "status": "DISCOVERED",
            })

        return _sort_newest(results)

    async def scrape(
        self,
        allow_network: bool = True,
        search_urls: Optional[List[str]] = None,
        linkedin_queries: Optional[List[Dict[str, Any]]] = None,
        domain_keywords: Optional[List[str]] = None,
        candidate_languages: Optional[List[str]] = None,
        max_allowed_years: Optional[float] = None,
    ) -> List[Dict[str, Any]]:
        """Fetches live remote EU/EMEA LinkedIn vacancies from profile-generated Boolean searches."""
        if not allow_network:
            return []

        query_entries: List[Dict[str, Any]] = []
        if linkedin_queries:
            strict = [q for q in linkedin_queries if q.get("remote_b2b")]
            # Preserve custom URL-only clients and offer an explicit mixed-market opt-in.
            mixed = os.getenv("LINKEDIN_SEARCH_MODE", "remote_b2b").lower() == "mixed"
            query_entries = list(linkedin_queries) if mixed or not strict else strict
        elif search_urls:
            query_entries = [
                {"search_url": u, "guest_api_url": _to_guest_api_url(u), "region": "EMEA"}
                for u in search_urls
                if str(u or "").strip()
            ]

        # Strict zero-hardcode rule: never fall back to any static QA query
        if not query_entries:
            return []

        all_jobs: List[Dict[str, Any]] = []
        seen_ids: set[str] = set()

        # Keep broad strategy coverage within a configurable upstream request budget.
        # Break early if LinkedIn guest endpoint returns consecutive empty/rate-limited responses (HTTP 429)
        consecutive_empty = 0
        try:
            request_budget = int(os.getenv("LINKEDIN_QUERY_BUDGET", "6"))
        except ValueError:
            request_budget = 6
        request_budget = max(1, min(20, request_budget))
        selected_queries = _select_fair_queries(query_entries, request_budget)
        for q_meta in selected_queries:
            api_url = str(q_meta.get("guest_api_url") or _to_guest_api_url(q_meta.get("search_url") or "")).strip()
            if not api_url:
                continue
            html = await self.fetch_html(api_url, timeout=10.0, headers=_LINKEDIN_HEADERS)
            if not html or "authwall" in html.lower() or "<meta http-equiv=\"refresh\"" in html.lower():
                consecutive_empty += 1
                if consecutive_empty >= 2:
                    logger.info("[linkedin.com] Guest API rate-limited or blocked; stopping remaining queries cleanly.")
                    break
                continue
            consecutive_empty = 0
            parsed = self.parse_cards_html(
                html,
                query_meta=q_meta,
                candidate_languages=candidate_languages,
                max_allowed_years=max_allowed_years,
            )
            for item in parsed:
                eid = item["external_id"]
                if eid not in seen_ids:
                    seen_ids.add(eid)
                    all_jobs.append(item)

        return _sort_newest(all_jobs)[:30]


linkedin_scraper = LinkedInScraper()
