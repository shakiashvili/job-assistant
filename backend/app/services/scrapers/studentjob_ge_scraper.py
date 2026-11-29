import hashlib
import logging
import re
from typing import Any, Dict, List, Optional
from urllib.parse import quote_plus, urljoin

from .base_scraper import (
    BasePortalScraper,
    evaluate_remote_and_language_gate,
    matches_domain_keywords,
    parse_portal_published_at,
    sanitize_company_name,
    sort_jobs_newest,
)

logger = logging.getLogger(__name__)


class StudentJobGeScraper(BasePortalScraper):
    """Scrapes StudentJob.ge for Georgian student internships, graduate programs, and entry-level roles."""

    portal_name = "studentjob.ge"
    market = "GE_DOMESTIC"
    BASE_URL = "https://studentjob.ge"

    def _parse_listing_html(
        self,
        html: str,
        domain_keywords: Optional[List[str]] = None,
        candidate_languages: Optional[List[str]] = None,
    ) -> List[Dict[str, Any]]:
        soup = self.make_soup(html)
        items: List[Dict[str, Any]] = []
        seen: set[str] = set()
        cards = soup.select("article, div.job-item, div.vacancy-card, li.job, a[href*='job'], a[href*='vacanc']")
        for el in cards:
            link = el if el.name == "a" else el.find("a", href=True)
            if not link or not link.get("href"):
                continue
            href = str(link["href"]).strip()
            if href.startswith("#") or href.lower().startswith("javascript:"):
                continue
            full_url = urljoin(self.BASE_URL, href)
            if full_url in seen:
                continue
            title_el = el.find(["h2", "h3", "h4"]) if el.name != "a" else None
            title = (title_el.get_text(" ", strip=True) if title_el else link.get_text(" ", strip=True)).strip()
            if len(title) < 4:
                continue
            if domain_keywords and not matches_domain_keywords(title, domain_keywords[:16] + ["სტაჟირ", "intern", "junior", "trainee", "დამწყები"]):
                continue
            seen.add(full_url)
            comp_el = el.find(class_=re.compile(r"company|employer|org", re.I)) if el.name != "a" else None
            company = sanitize_company_name(comp_el.get_text(" ", strip=True) if comp_el else "", fallback="Georgian Employer")
            date_el = el.find(["time", "span"], class_=re.compile(r"date|time|pub", re.I)) if el.name != "a" else None
            pub_dt, pub_str = parse_portal_published_at(date_el.get_text(" ", strip=True) if date_el else None)
            snippet = el.get_text(" ", strip=True)[:800] if el.name != "a" else title
            is_rem, gate_status, _, langs = evaluate_remote_and_language_gate(
                title=title,
                description=snippet,
                location_text="Tbilisi, Georgia",
                portal=self.portal_name,
                candidate_languages=candidate_languages,
            )
            if gate_status == "FILTERED_OUT":
                continue
            ext_id = f"studentjob-{hashlib.sha256(full_url.encode('utf-8')).hexdigest()[:12]}"
            items.append({
                "portal": self.portal_name,
                "external_id": ext_id,
                "title": title[:180],
                "company": company,
                "url": full_url,
                "market": self.market,
                "country": "Georgia",
                "city": "Tbilisi",
                "is_remote": is_rem,
                "remote_type": "REMOTE" if is_rem else "ONSITE",
                "channel": "WEB_FORM",
                "detected_languages": langs or ["Georgian", "English"],
                "language_requirements": langs or ["Georgian"],
                "description_raw": snippet or f"{title} at {company} (StudentJob.ge)",
                "posting_date": pub_str,
                "published_at": pub_dt,
                "match_tier": "PUBLIC_INTERNSHIP" if any(k in title.lower() for k in ("intern", "სტაჟ", "trainee")) else "DIRECT",
                "status": "DISCOVERED",
            })
        return sort_jobs_newest(items, cap=25)

    async def scrape(
        self,
        allow_network: bool = True,
        domain_keywords: Optional[List[str]] = None,
        candidate_languages: Optional[List[str]] = None,
    ) -> List[Dict[str, Any]]:
        if not allow_network:
            return []
        urls = [f"{self.BASE_URL}/jobs", f"{self.BASE_URL}/"]
        if domain_keywords:
            urls.append(f"{self.BASE_URL}/jobs?q={quote_plus(str(domain_keywords[0]))}")
        for u in urls[:2]:
            html = await self.fetch_html(u, timeout=7.0)
            if html:
                parsed = self._parse_listing_html(html, domain_keywords, candidate_languages)
                if parsed:
                    return parsed
        return []


studentjob_ge_scraper = StudentJobGeScraper()
