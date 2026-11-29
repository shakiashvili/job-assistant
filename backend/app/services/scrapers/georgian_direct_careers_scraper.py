import asyncio
import hashlib
import logging
import re
from typing import Any, Dict, List, Optional
from urllib.parse import urljoin

from .base_scraper import (
    BasePortalScraper,
    evaluate_remote_and_language_gate,
    matches_domain_keywords,
    parse_portal_published_at,
    sort_jobs_newest,
)

logger = logging.getLogger(__name__)


GEORGIAN_DIRECT_CAREER_PAGES: List[Dict[str, str]] = [
    {"company": "TBC Bank", "url": "https://careers.tbcbank.ge/vacancies", "city": "Tbilisi"},
    {"company": "Bank of Georgia", "url": "https://jobs.bog.ge/vacancies", "city": "Tbilisi"},
    {"company": "Space International", "url": "https://careers.spaceinternational.ge/vacancies", "city": "Tbilisi"},
    {"company": "Credo Bank", "url": "https://credobank.ge/careers/", "city": "Tbilisi"},
    {"company": "MagtiCom", "url": "https://www.magticom.ge/en/about-company/career", "city": "Tbilisi"},
    {"company": "Silknet", "url": "https://silknet.com/en/about-us/career", "city": "Tbilisi"},
    {"company": "Adjara Group", "url": "https://adjaragroup.com/careers", "city": "Tbilisi"},
    {"company": "Evex / GHG", "url": "https://evex.ge/ka/career", "city": "Tbilisi"},
]


class GeorgianDirectCareersScraper(BasePortalScraper):
    """Scrapes direct Georgian enterprise career pages (TBC, BOG, Space, Credo, Magti, Silknet, Adjara Group, Evex)."""

    portal_name = "ge_direct_careers"
    market = "GE_DOMESTIC"

    def _parse_company_html(
        self,
        html: str,
        *,
        company: str,
        base_url: str,
        city: str,
        domain_keywords: Optional[List[str]] = None,
        candidate_languages: Optional[List[str]] = None,
    ) -> List[Dict[str, Any]]:
        soup = self.make_soup(html)
        items: List[Dict[str, Any]] = []
        seen: set[str] = set()
        for link in soup.find_all("a", href=True):
            href = str(link["href"]).strip()
            if not any(tok in href.lower() for tok in ("vacanc", "job", "career", "position", "opening")):
                continue
            full_url = urljoin(base_url, href)
            if full_url in seen or full_url.rstrip("/") == base_url.rstrip("/"):
                continue
            title = re.sub(r"\s+", " ", link.get_text(" ", strip=True)).strip()
            if len(title) < 5 or len(title) > 150:
                continue
            if domain_keywords and not matches_domain_keywords(title, domain_keywords[:16]):
                continue
            seen.add(full_url)
            parent_text = link.parent.get_text(" ", strip=True)[:600] if link.parent else title
            pub_dt, pub_str = parse_portal_published_at(parent_text)
            is_rem, gate_status, _, langs = evaluate_remote_and_language_gate(
                title=title,
                description=parent_text,
                location_text=f"{city}, Georgia",
                portal=self.portal_name,
                candidate_languages=candidate_languages,
            )
            if gate_status == "FILTERED_OUT":
                continue
            ext_id = f"gedirect-{hashlib.sha256(full_url.encode('utf-8')).hexdigest()[:12]}"
            items.append({
                "portal": self.portal_name,
                "external_id": ext_id,
                "title": title,
                "company": company,
                "url": full_url,
                "market": self.market,
                "country": "Georgia",
                "city": city,
                "is_remote": is_rem,
                "remote_type": "REMOTE" if is_rem else "ONSITE",
                "channel": "WEB_FORM",
                "detected_languages": langs or ["Georgian", "English"],
                "language_requirements": langs or ["Georgian"],
                "description_raw": parent_text or f"{title} at {company}",
                "posting_date": pub_str,
                "published_at": pub_dt,
                "status": "DISCOVERED",
            })
        return items[:8]

    async def _scrape_one(
        self,
        entry: Dict[str, str],
        domain_keywords: Optional[List[str]],
        candidate_languages: Optional[List[str]],
    ) -> List[Dict[str, Any]]:
        html = await self.fetch_html(entry["url"], timeout=6.0)
        if not html:
            return []
        return self._parse_company_html(
            html,
            company=entry["company"],
            base_url=entry["url"],
            city=entry["city"],
            domain_keywords=domain_keywords,
            candidate_languages=candidate_languages,
        )

    async def scrape(
        self,
        allow_network: bool = True,
        domain_keywords: Optional[List[str]] = None,
        candidate_languages: Optional[List[str]] = None,
        targets: Optional[List[Dict[str, str]]] = None,
    ) -> List[Dict[str, Any]]:
        if not allow_network:
            return []
        pages = targets or GEORGIAN_DIRECT_CAREER_PAGES
        batches = await asyncio.gather(
            *(self._scrape_one(p, domain_keywords, candidate_languages) for p in pages[:8]),
            return_exceptions=True,
        )
        merged = [item for batch in batches if isinstance(batch, list) for item in batch]
        return sort_jobs_newest(merged, cap=30)


georgian_direct_careers_scraper = GeorgianDirectCareersScraper()
