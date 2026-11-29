import hashlib
import logging
import re
from typing import Dict, Any, List, Optional
from bs4 import BeautifulSoup

from .base_scraper import (
    BasePortalScraper,
    evaluate_remote_and_language_gate,
    matches_domain_keywords,
    parse_portal_published_at,
    sanitize_company_name,
    sort_jobs_newest as _sort_newest,
)

logger = logging.getLogger(__name__)
_FEED_HEADERS = {"User-Agent": "TalentFlowAI/2.0 (Remote Job Discovery)"}


def _strip_html(raw_html: str) -> str:
    if not raw_html:
        return ""
    if "<" not in raw_html:
        return re.sub(r"\s+", " ", raw_html).strip()
    soup = BeautifulSoup(raw_html, "html.parser")
    for tag in soup(["script", "style"]):
        tag.decompose()
    return re.sub(r"\s+", " ", soup.get_text(" ", strip=True)).strip()


def _matches_domain(title: str, tags_or_cat: str, domain_keywords: Optional[List[str]]) -> bool:
    """Matches strictly against title + category/tags with word boundaries (prevents body boilerplate false positives)."""
    if not domain_keywords:
        return True
    return matches_domain_keywords(f"{title} {tags_or_cat}", domain_keywords[:16])


class RemotiveScraper(BasePortalScraper):
    """Live Global Remote B2B Scraper using Remotive's public JSON feed."""

    portal_name = "remotive.com"
    API_URL = "https://remotive.com/api/remote-jobs?limit=100"

    async def scrape(
        self,
        allow_network: bool = True,
        domain_keywords: Optional[List[str]] = None,
        candidate_languages: Optional[List[str]] = None,
    ) -> List[Dict[str, Any]]:
        if not allow_network:
            return []
        payload = await self.fetch_json(self.API_URL, timeout=10.0, headers=_FEED_HEADERS)
        if not isinstance(payload, dict):
            return []

        results: List[Dict[str, Any]] = []
        for job in (payload.get("jobs") or [])[:100]:
            title = str(job.get("title") or "").strip()
            company = sanitize_company_name(job.get("company_name"), fallback="Remotive Employer")
            req_loc = str(job.get("candidate_required_location") or "Worldwide").strip()
            cat_tags = f"{job.get('category') or ''} {' '.join(str(t) for t in (job.get('tags') or []) if t)}"
            raw_desc = _strip_html(str(job.get("description") or ""))
            sal_raw = str(job.get("salary") or "").strip()
            if not title or not _matches_domain(title, cat_tags, domain_keywords):
                continue

            combined_desc = f"Location: {req_loc} | Contract: {job.get('job_type') or 'Remote'} | {sal_raw}\n{raw_desc}".strip()
            is_rem, gate_status, _, langs = evaluate_remote_and_language_gate(
                title=title, description=combined_desc, location_text=req_loc,
                portal=self.portal_name, candidate_languages=candidate_languages,
            )
            if gate_status == "FILTERED_OUT":
                continue

            pub_dt, pub_str = parse_portal_published_at(job.get("publication_date"))
            results.append({
                "portal": self.portal_name,
                "external_id": f"remotive-{job.get('id', '')}",
                "title": title,
                "company": company,
                "url": str(job.get("url") or "").strip(),
                "market": "GLOBAL_REMOTE",
                "is_remote": is_rem,
                "location": req_loc,
                "channel": "WEB_FORM",
                "detected_languages": langs,
                "language_requirements": langs,
                "description_raw": combined_desc[:4500],
                "posting_date": pub_str,
                "published_at": pub_dt,
                "status": "DISCOVERED",
            })
        return _sort_newest(results)[:30]


class HimalayasScraper(BasePortalScraper):
    """Live Global Remote B2B Scraper using Himalayas' public JSON API."""

    portal_name = "himalayas.app"
    API_URL = "https://himalayas.app/jobs/api?limit=50"

    async def scrape(
        self,
        allow_network: bool = True,
        domain_keywords: Optional[List[str]] = None,
        candidate_languages: Optional[List[str]] = None,
    ) -> List[Dict[str, Any]]:
        if not allow_network:
            return []
        payload = await self.fetch_json(self.API_URL, timeout=10.0, headers=_FEED_HEADERS)
        if not isinstance(payload, dict):
            return []

        results: List[Dict[str, Any]] = []
        for job in (payload.get("jobs") or [])[:50]:
            title = str(job.get("title") or "").strip()
            company = sanitize_company_name(job.get("companyName"), fallback="Himalayas Employer")
            locs = job.get("locationRestrictions") or []
            loc_str = ", ".join(str(x) for x in locs if x) if isinstance(locs, list) and locs else "Worldwide"
            tzs = job.get("timezoneRestrictions") or []
            tz_str = f"Timezones: {', '.join(str(t) for t in tzs)}" if isinstance(tzs, list) and tzs else ""
            cats = " ".join(str(c) for c in (job.get("categories") or []) if c)
            raw_desc = _strip_html(str(job.get("description") or job.get("excerpt") or ""))
            if not title or not _matches_domain(title, cats, domain_keywords):
                continue

            min_s, max_s = job.get("minSalary"), job.get("maxSalary")
            cur = str(job.get("currency") or "USD").strip().upper()
            sal_prefix = f"Salary: {min_s or max_s}-{max_s or min_s} {cur}. " if (min_s or max_s) else ""
            combined_desc = f"{sal_prefix}Allowed Locations: {loc_str}. {tz_str}\n{raw_desc}".strip()
            is_rem, gate_status, _, langs = evaluate_remote_and_language_gate(
                title=title, description=combined_desc, location_text=loc_str,
                portal=self.portal_name, candidate_languages=candidate_languages,
            )
            if gate_status == "FILTERED_OUT":
                continue

            url = str(job.get("guid") or job.get("applicationLink") or "").split("?")[0].strip()
            if not url or not url.startswith(("https://", "http://")):
                continue

            url_digest = hashlib.sha256(url.encode("utf-8")).hexdigest()[:12]
            pub_dt, pub_str = parse_portal_published_at(job.get("pubDate") or job.get("createdAt"))
            results.append({
                "portal": self.portal_name,
                "external_id": f"himalayas-{job.get('companySlug') or 'co'}-{url_digest}",
                "title": title,
                "company": company,
                "url": url,
                "market": "GLOBAL_REMOTE",
                "is_remote": is_rem,
                "location": loc_str,
                "channel": "WEB_FORM",
                "detected_languages": langs,
                "language_requirements": langs,
                "description_raw": combined_desc[:4500],
                "posting_date": pub_str,
                "published_at": pub_dt,
                "status": "DISCOVERED",
            })
        return _sort_newest(results)[:30]


class RemoteOkScraper(BasePortalScraper):
    """Live Global Remote & Contractor Scraper using RemoteOK's public JSON API."""

    portal_name = "remoteok.com"
    API_URL = "https://remoteok.com/api"

    async def scrape(
        self,
        allow_network: bool = True,
        domain_keywords: Optional[List[str]] = None,
        candidate_languages: Optional[List[str]] = None,
    ) -> List[Dict[str, Any]]:
        if not allow_network:
            return []
        items = await self.fetch_json(self.API_URL, timeout=10.0, headers=_FEED_HEADERS)
        if not isinstance(items, list):
            return []

        results: List[Dict[str, Any]] = []
        for job in items:
            if not isinstance(job, dict) or not job.get("position"):
                continue

            title = str(job.get("position") or "").strip()
            company = sanitize_company_name(job.get("company"), fallback="RemoteOK Employer")
            req_loc = str(job.get("location") or "Worldwide").strip() or "Worldwide"
            tags = " ".join(str(t) for t in (job.get("tags") or []) if t)
            raw_desc = _strip_html(str(job.get("description") or ""))
            if not _matches_domain(title, tags, domain_keywords):
                continue

            sal_min, sal_max = job.get("salary_min") or 0, job.get("salary_max") or 0
            sal_str = f"Compensation: ${int(sal_min):,} - ${int(sal_max):,} USD. " if sal_min and sal_max else ""
            combined_desc = f"{sal_str}Location: {req_loc}. Tags: {tags}.\n{raw_desc}".strip()
            is_rem, gate_status, _, langs = evaluate_remote_and_language_gate(
                title=title, description=combined_desc, location_text=req_loc,
                portal=self.portal_name, candidate_languages=candidate_languages,
            )
            if gate_status == "FILTERED_OUT":
                continue

            url = str(job.get("url") or job.get("apply_url") or "").strip()
            if url.startswith("/"):
                url = f"https://remoteok.com{url}"
            if not url:
                continue

            pub_dt, pub_str = parse_portal_published_at(job.get("date") or job.get("epoch"))
            results.append({
                "portal": self.portal_name,
                "external_id": f"remoteok-{job.get('id', '')}",
                "title": title,
                "company": company,
                "url": url,
                "market": "GLOBAL_REMOTE",
                "is_remote": is_rem,
                "location": req_loc,
                "channel": "WEB_FORM",
                "detected_languages": langs,
                "language_requirements": langs,
                "description_raw": combined_desc[:4500],
                "posting_date": pub_str,
                "published_at": pub_dt,
                "status": "DISCOVERED",
            })
        return _sort_newest(results)[:30]


class WeWorkRemotelyScraper(BasePortalScraper):
    """Live Global Remote Scraper using WeWorkRemotely's public RSS XML feed."""

    portal_name = "weworkremotely.com"
    RSS_URL = "https://weworkremotely.com/remote-jobs.rss"

    def _parse_rss(
        self, xml_text: str, domain_keywords: Optional[List[str]], candidate_languages: Optional[List[str]]
    ) -> List[Dict[str, Any]]:
        soup = BeautifulSoup(xml_text, "html.parser")
        results: List[Dict[str, Any]] = []
        for item in soup.find_all("item")[:80]:
            raw_title = item.find("title").get_text(" ", strip=True) if item.find("title") else ""
            if not raw_title:
                continue
            company, title = ("WeWorkRemotely Employer", raw_title)
            if ":" in raw_title:
                parts = raw_title.split(":", 1)
                company = sanitize_company_name(parts[0], fallback="WeWorkRemotely Employer")
                title = parts[1].strip() or raw_title
            cat = item.find("category").get_text(" ", strip=True) if item.find("category") else ""
            region = item.find("region").get_text(" ", strip=True) if item.find("region") else "Anywhere in the World"
            if not _matches_domain(title, cat, domain_keywords):
                continue
            link_el = item.find("link")
            url = (link_el.get_text(strip=True) if link_el else "") or (link_el.next_sibling.strip() if link_el and isinstance(link_el.next_sibling, str) else "")
            if not url.startswith(("http://", "https://")):
                continue
            desc_el = item.find("description")
            raw_desc = _strip_html(desc_el.get_text(" ", strip=True) if desc_el else "")
            is_rem, gate_status, _, langs = evaluate_remote_and_language_gate(
                title=title, description=f"Region: {region}\n{raw_desc}", location_text=region,
                portal=self.portal_name, candidate_languages=candidate_languages,
            )
            if gate_status == "FILTERED_OUT":
                continue
            pub_el = item.find("pubdate")
            pub_dt, pub_str = parse_portal_published_at(pub_el.get_text(strip=True) if pub_el else None)
            digest = hashlib.sha256(url.encode("utf-8")).hexdigest()[:12]
            results.append({
                "portal": self.portal_name,
                "external_id": f"wwr-{digest}",
                "title": title,
                "company": company,
                "url": url,
                "market": "GLOBAL_REMOTE",
                "is_remote": is_rem,
                "location": region,
                "channel": "WEB_FORM",
                "detected_languages": langs,
                "language_requirements": langs,
                "description_raw": f"Category: {cat} | Region: {region}\n{raw_desc}"[:4500],
                "posting_date": pub_str,
                "published_at": pub_dt,
                "status": "DISCOVERED",
            })
        return _sort_newest(results)[:25]

    async def scrape(
        self,
        allow_network: bool = True,
        domain_keywords: Optional[List[str]] = None,
        candidate_languages: Optional[List[str]] = None,
    ) -> List[Dict[str, Any]]:
        if not allow_network:
            return []
        xml_text = await self.fetch_html(self.RSS_URL, timeout=9.0)
        if not xml_text:
            return []
        return self._parse_rss(xml_text, domain_keywords, candidate_languages)


class WellfoundOttaScraper(BasePortalScraper):
    """Startup & Global Remote roles scraper for Wellfound / Welcome to the Jungle (formerly Otta)."""

    portal_name = "wellfound.com"
    PUBLIC_FEED_URL = "https://wellfound.com/jobs"

    def _parse_html(
        self, html: str, domain_keywords: Optional[List[str]], candidate_languages: Optional[List[str]]
    ) -> List[Dict[str, Any]]:
        soup = self.make_soup(html)
        results: List[Dict[str, Any]] = []
        seen: set[str] = set()
        for a in soup.select("a[href*='/jobs/'], a[href*='/l/']")[:80]:
            href = str(a.get("href") or "").strip()
            title = re.sub(r"\s+", " ", a.get_text(" ", strip=True)).strip()
            if len(title) < 4 or not _matches_domain(title, "", domain_keywords):
                continue
            url = href if href.startswith("http") else f"https://wellfound.com{href}"
            if url in seen:
                continue
            seen.add(url)
            parent_text = a.parent.get_text(" ", strip=True)[:600] if a.parent else title
            is_rem, gate_status, _, langs = evaluate_remote_and_language_gate(
                title=title, description=parent_text, location_text="Remote",
                portal=self.portal_name, candidate_languages=candidate_languages,
            )
            if gate_status == "FILTERED_OUT":
                continue
            digest = hashlib.sha256(url.encode("utf-8")).hexdigest()[:12]
            results.append({
                "portal": self.portal_name,
                "external_id": f"wellfound-{digest}",
                "title": title[:180],
                "company": "Startup Employer",
                "url": url,
                "market": "GLOBAL_REMOTE",
                "is_remote": is_rem,
                "location": "Remote",
                "channel": "WEB_FORM",
                "detected_languages": langs,
                "language_requirements": langs,
                "description_raw": parent_text,
                "status": "DISCOVERED",
            })
        return results[:20]

    async def scrape(
        self,
        allow_network: bool = True,
        domain_keywords: Optional[List[str]] = None,
        candidate_languages: Optional[List[str]] = None,
    ) -> List[Dict[str, Any]]:
        if not allow_network:
            return []
        html = await self.fetch_html(self.PUBLIC_FEED_URL, timeout=8.0)
        if not html:
            return []
        return self._parse_html(html, domain_keywords, candidate_languages)


remotive_scraper = RemotiveScraper()
himalayas_scraper = HimalayasScraper()
remoteok_scraper = RemoteOkScraper()
weworkremotely_scraper = WeWorkRemotelyScraper()
wellfound_scraper = WellfoundOttaScraper()
