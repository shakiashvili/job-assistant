import asyncio
import logging
import re
from typing import Dict, Any, List, Optional
from urllib.parse import quote_plus
from html import unescape
from bs4 import BeautifulSoup
from .base_scraper import (
    BasePortalScraper,
    evaluate_remote_and_language_gate,
    infer_employment_type,
    infer_remote_type,
    matches_domain_keywords,
    parse_portal_published_at,
    sort_jobs_newest as _sort_newest,
)

logger = logging.getLogger(__name__)
_ASCII_Q_RE = re.compile(r"^[A-Za-z0-9 +#&./-]{2,28}$")


def _with_remote_hint(loc_name: str, is_remote_flag: bool) -> str:
    """Preserves explicit ATS remote boolean flags so remote EU/global roles are not dropped as onsite."""
    if is_remote_flag and "remote" not in (loc_name or "").lower():
        return f"{loc_name} (Remote)" if loc_name else "Remote"
    return loc_name or ("Remote" if is_remote_flag else "Global")


class WatchedATS(BasePortalScraper):
    # Instances are private to one refresh. Shared default connectors do not use mutable counters.
    watch = False
    offset = 0
    fetched = 0
    next_offset = 0
    previous_page = ""

    def rows(self, payload: Any, envelope: bool = True) -> List[Dict[str, Any]]:
        values = payload.get("jobs") if envelope and isinstance(payload, dict) else payload
        if not isinstance(values, list) or any(not isinstance(v, dict) for v in values):
            if self.watch:
                raise ValueError("Invalid provider response")
            return []
        if self.watch:
            self.fetched += len(values)
            if values and not any(v.get("title") or v.get("text") for v in values):
                raise ValueError("Job title missing")
        return values


class GreenhouseScraper(WatchedATS):
    """
    Scrapes public Greenhouse ATS job boards concurrently across ALL departments (Engineering, QA,
    Finance, Marketing, Sales, Operations, Legal, HR, Support) via official JSON API.
    """

    portal_name = "greenhouse.io"
    DEFAULT_BOARDS = ["stripe", "cloudflare", "gitlab", "canonical", "datadog", "grafanalabs", "airbnb", "coinbase"]

    async def _scrape_board(
        self,
        board: str,
        kw_lower: List[str],
        candidate_languages: Optional[List[str]],
    ) -> List[Dict[str, Any]]:
        api_url = f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs?content=true"
        data = await self.fetch_json(api_url, timeout=12.0)
        items: List[Dict[str, Any]] = []
        for job in self.rows(data):
            title = str(job.get("title") or "").strip()
            if not title:
                continue
            loc_name = str((job.get("location") or {}).get("name") or "").strip()
            depts = " ".join(str(d.get("name") or "") for d in (job.get("departments") or []) if isinstance(d, dict))
            content = str(job.get("content") or "").strip()
            content = BeautifulSoup(unescape(content), "html.parser").get_text(" ", strip=True)
            abs_url = str(job.get("absolute_url") or "").strip()
            if kw_lower and not matches_domain_keywords(f"{title} {depts}", kw_lower[:16]):
                continue
            desc_blob = content or f"{title} | Department: {depts or 'General'} | Location: {loc_name} ({board.capitalize()})"
            is_rem, gate_status, _, langs = evaluate_remote_and_language_gate(
                title=title,
                description=desc_blob,
                location_text=loc_name,
                portal=self.portal_name,
                candidate_languages=candidate_languages,
            )
            if gate_status == "FILTERED_OUT":
                continue
            pub_dt, pub_str = parse_portal_published_at(job.get("updated_at") or job.get("first_published"))
            items.append({
                "portal": self.portal_name,
                "external_id": f"gh-{board}-{job.get('id', '')}",
                "title": title,
                "company": board.capitalize(),
                "url": abs_url or api_url,
                "market": "GLOBAL_REMOTE",
                "is_remote": is_rem,
                "remote_type": infer_remote_type(is_rem, loc_name, desc_blob),
                "employment_type": infer_employment_type("", title, desc_blob),
                "location": loc_name,
                "description_raw": desc_blob[:4000],
                "detected_languages": langs,
                "posting_date": pub_str,
                "published_at": pub_dt,
                "status": "DISCOVERED",
            })
        return _sort_newest(items, cap=None if self.watch else 10)

    async def scrape(
        self,
        allow_network: bool = True,
        boards: Optional[List[str]] = None,
        domain_keywords: Optional[List[str]] = None,
        candidate_languages: Optional[List[str]] = None,
    ) -> List[Dict[str, Any]]:
        if not allow_network:
            return []
        target_boards = (boards or self.DEFAULT_BOARDS)[:8]
        kw_lower = [k.lower() for k in (domain_keywords or []) if k]
        batches = await asyncio.gather(
            *(self._scrape_board(b, kw_lower, candidate_languages) for b in target_boards),
            return_exceptions=True,
        )
        merged = [item for batch in batches if isinstance(batch, list) for item in batch]
        return _sort_newest(merged, cap=30)


class LeverScraper(WatchedATS):
    """
    Scrapes public Lever ATS job postings concurrently across ALL departments via official JSON API.
    """

    portal_name = "lever.co"
    DEFAULT_COMPANIES = ["palantir", "zoox", "spotify", "ro", "binance"]

    async def _scrape_company(
        self,
        comp: str,
        kw_lower: List[str],
        candidate_languages: Optional[List[str]],
    ) -> List[Dict[str, Any]]:
        api_url = f"https://api.lever.co/v0/postings/{comp}?mode=json"
        postings = []
        for page in range(3 if self.watch else 1):
            skip = self.offset + page * 100
            url = f"{api_url}&limit=100&skip={skip}" if self.watch else api_url
            batch = self.rows(await self.fetch_json(url, timeout=9.0), envelope=False)
            if self.watch and batch:
                from hashlib import sha256
                identities = [str(row.get("id") or row.get("hostedUrl") or "") for row in batch]
                if all(identities):
                    signature = sha256(repr(sorted(identities)).encode()).hexdigest()
                    if signature == self.previous_page:
                        raise ValueError("repeated_page")
                    self.previous_page = signature
            postings.extend(batch)
            if not self.watch or len(batch) < 100:
                break
        else:
            self.next_offset = skip + 100
        items: List[Dict[str, Any]] = []
        for post in postings:
            title = str(post.get("text") or "").strip()
            if not title:
                continue
            cats = post.get("categories") or {}
            dept_team = f"{cats.get('department') or ''} {cats.get('team') or ''}".strip()
            loc_name = _with_remote_hint(
                str(cats.get("location") or post.get("workplaceType") or "").strip(),
                str(post.get("workplaceType") or "").lower() == "remote",
            )
            desc = str(post.get("descriptionPlain") or post.get("description") or "").strip()
            hosted_url = str(post.get("hostedUrl") or "").strip()
            if kw_lower and not matches_domain_keywords(f"{title} {dept_team}", kw_lower[:16]):
                continue
            is_rem, gate_status, _, langs = evaluate_remote_and_language_gate(
                title=title,
                description=desc or f"{title} | {dept_team} | {loc_name}",
                location_text=loc_name,
                portal=self.portal_name,
                candidate_languages=candidate_languages,
            )
            if gate_status == "FILTERED_OUT":
                continue
            pub_dt, pub_str = parse_portal_published_at(post.get("createdAt"))
            items.append({
                "portal": self.portal_name,
                "external_id": f"lever-{comp}-{post.get('id', '')}",
                "title": title,
                "company": comp.capitalize(),
                "url": hosted_url or api_url,
                "market": "GLOBAL_REMOTE",
                "is_remote": is_rem,
                "remote_type": infer_remote_type(is_rem, loc_name, desc, explicit_workplace=post.get("workplaceType")),
                "employment_type": infer_employment_type(cats.get("commitment"), title, desc),
                "location": loc_name,
                "description_raw": (desc or f"{title} at {comp.capitalize()} ({dept_team})")[:4000],
                "detected_languages": langs,
                "posting_date": pub_str,
                "published_at": pub_dt,
                "status": "DISCOVERED",
            })
        return _sort_newest(items, cap=None if self.watch else 10)

    async def scrape(
        self,
        allow_network: bool = True,
        companies: Optional[List[str]] = None,
        domain_keywords: Optional[List[str]] = None,
        candidate_languages: Optional[List[str]] = None,
    ) -> List[Dict[str, Any]]:
        if not allow_network:
            return []
        target_companies = (companies or self.DEFAULT_COMPANIES)[:6]
        kw_lower = [k.lower() for k in (domain_keywords or []) if k]
        batches = await asyncio.gather(
            *(self._scrape_company(c, kw_lower, candidate_languages) for c in target_companies),
            return_exceptions=True,
        )
        merged = [item for batch in batches if isinstance(batch, list) for item in batch]
        return _sort_newest(merged, cap=30)


class AshbyScraper(WatchedATS):
    """Scrapes public Ashby ATS boards via official posting-api JSON endpoint."""

    portal_name = "ashbyhq.com"
    DEFAULT_BOARDS = ["linear", "vercel", "notion", "ramp", "deel", "posthog"]

    async def _scrape_board(
        self, board: str, kw_lower: List[str], candidate_languages: Optional[List[str]]
    ) -> List[Dict[str, Any]]:
        api_url = f"https://api.ashbyhq.com/posting-api/job-board/{board}?includeCompensation=true"
        data = await self.fetch_json(api_url, timeout=9.0)
        items: List[Dict[str, Any]] = []
        for job in self.rows(data):
            if job.get("isListed") is False:
                continue
            title = str(job.get("title") or "").strip()
            if not title:
                continue
            dept = str(job.get("department") or job.get("team") or "").strip()
            is_ashby_remote = bool(job.get("isRemote")) or str(job.get("workplaceType") or "").lower() == "remote"
            loc_name = _with_remote_hint(str(job.get("location") or "").strip(), is_ashby_remote)
            desc = str(job.get("descriptionPlain") or job.get("descriptionHtml") or "").strip()
            if kw_lower and not matches_domain_keywords(f"{title} {dept}", kw_lower[:16]):
                continue
            is_rem, gate_status, _, langs = evaluate_remote_and_language_gate(
                title=title, description=desc or f"{title} {dept} {loc_name}",
                location_text=loc_name, portal=self.portal_name, candidate_languages=candidate_languages,
            )
            if gate_status == "FILTERED_OUT":
                continue
            pub_dt, pub_str = parse_portal_published_at(job.get("publishedAt"))
            items.append({
                "portal": self.portal_name,
                "external_id": f"ashby-{board}-{job.get('id', '')}",
                "title": title,
                "company": board.capitalize(),
                "url": str(job.get("jobUrl") or job.get("applyUrl") or api_url).strip(),
                "market": "GLOBAL_REMOTE",
                "is_remote": is_ashby_remote or is_rem,
                "remote_type": infer_remote_type(is_ashby_remote or is_rem, loc_name, desc, explicit_workplace=job.get("workplaceType")),
                "employment_type": infer_employment_type(job.get("employmentType"), title, desc),
                "location": loc_name,
                "description_raw": (desc or f"{title} at {board.capitalize()} ({dept})")[:4000],
                "detected_languages": langs,
                "posting_date": pub_str,
                "published_at": pub_dt,
                "status": "DISCOVERED",
            })
        return _sort_newest(items, cap=None if self.watch else 10)

    async def scrape(
        self, allow_network: bool = True, boards: Optional[List[str]] = None,
        domain_keywords: Optional[List[str]] = None, candidate_languages: Optional[List[str]] = None,
    ) -> List[Dict[str, Any]]:
        if not allow_network:
            return []
        kw_lower = [k.lower() for k in (domain_keywords or []) if k]
        batches = await asyncio.gather(
            *(self._scrape_board(b, kw_lower, candidate_languages) for b in (boards or self.DEFAULT_BOARDS)[:6]),
            return_exceptions=True,
        )
        return _sort_newest([it for b in batches if isinstance(b, list) for it in b], cap=25)


class WorkableScraper(BasePortalScraper):
    """Scrapes public Workable ATS career boards via Workable's public accounts JSON API."""

    portal_name = "workable.com"
    DEFAULT_ACCOUNTS = ["preply", "hotjar", "payfit", "typeform", "workable"]

    async def _scrape_account(
        self, account: str, kw_lower: List[str], candidate_languages: Optional[List[str]]
    ) -> List[Dict[str, Any]]:
        api_url = f"https://apply.workable.com/api/v1/widget/accounts/{account}"
        data = await self.fetch_json(api_url, timeout=9.0)
        if not isinstance(data, dict):
            return []
        items: List[Dict[str, Any]] = []
        for job in data.get("jobs") or []:
            title = str(job.get("title") or "").strip()
            if not title:
                continue
            dept = str(job.get("department") or "").strip()
            is_tele = bool(job.get("telecommuting"))
            base_loc = ", ".join(str(x) for x in (job.get("city"), job.get("country")) if x)
            loc_name = _with_remote_hint(base_loc, is_tele)
            if kw_lower and not matches_domain_keywords(f"{title} {dept}", kw_lower[:16]):
                continue
            desc = f"{title} | Department: {dept or 'General'} | Location: {loc_name}"
            is_rem, gate_status, _, langs = evaluate_remote_and_language_gate(
                title=title, description=desc, location_text=loc_name,
                portal=self.portal_name, candidate_languages=candidate_languages,
            )
            if gate_status == "FILTERED_OUT":
                continue
            pub_dt, pub_str = parse_portal_published_at(job.get("published_on"))
            items.append({
                "portal": self.portal_name,
                "external_id": f"workable-{account}-{job.get('shortcode', '')}",
                "title": title,
                "company": account.capitalize(),
                "url": str(job.get("url") or f"https://apply.workable.com/{account}/j/{job.get('shortcode', '')}/").strip(),
                "market": "GLOBAL_REMOTE",
                "is_remote": is_tele or is_rem,
                "remote_type": infer_remote_type(is_tele or is_rem, loc_name, desc),
                "employment_type": infer_employment_type(job.get("employment_type"), title, desc),
                "location": loc_name,
                "description_raw": desc[:4000],
                "detected_languages": langs,
                "posting_date": pub_str,
                "published_at": pub_dt,
                "status": "DISCOVERED",
            })
        return _sort_newest(items, cap=10)

    async def scrape(
        self, allow_network: bool = True, accounts: Optional[List[str]] = None,
        domain_keywords: Optional[List[str]] = None, candidate_languages: Optional[List[str]] = None,
    ) -> List[Dict[str, Any]]:
        if not allow_network:
            return []
        kw_lower = [k.lower() for k in (domain_keywords or []) if k]
        batches = await asyncio.gather(
            *(self._scrape_account(a, kw_lower, candidate_languages) for a in (accounts or self.DEFAULT_ACCOUNTS)[:5]),
            return_exceptions=True,
        )
        return _sort_newest([it for b in batches if isinstance(b, list) for it in b], cap=25)


class SmartRecruitersScraper(BasePortalScraper):
    """Scrapes public SmartRecruiters enterprise posting APIs."""

    portal_name = "smartrecruiters.com"
    DEFAULT_COMPANIES = ["Wise", "BoschGroup", "Canva", "Skechers", "Adevinta"]

    async def _scrape_company(
        self, comp: str, kw_lower: List[str], candidate_languages: Optional[List[str]]
    ) -> List[Dict[str, Any]]:
        q_term = next((k for k in kw_lower if _ASCII_Q_RE.match(k)), "")
        q_suffix = f"&q={quote_plus(q_term)}" if q_term else ""
        api_url = f"https://api.smartrecruiters.com/v1/companies/{comp}/postings?limit=40{q_suffix}"
        data = await self.fetch_json(api_url, timeout=9.0)
        if not isinstance(data, dict):
            return []
        items: List[Dict[str, Any]] = []
        for post in data.get("content") or []:
            title = str(post.get("name") or "").strip()
            if not title:
                continue
            dept = str((post.get("department") or {}).get("label") or "").strip()
            loc_obj = post.get("location") or {}
            is_sr_remote = bool(loc_obj.get("remote")) or bool(loc_obj.get("hybrid"))
            base_loc = ", ".join(str(x) for x in (loc_obj.get("city"), loc_obj.get("country")) if x)
            loc_name = _with_remote_hint(base_loc, bool(loc_obj.get("remote")))
            if kw_lower and not matches_domain_keywords(f"{title} {dept}", kw_lower[:16]):
                continue
            desc = f"{title} | Department: {dept or 'General'} | Location: {loc_name}"
            is_rem, gate_status, _, langs = evaluate_remote_and_language_gate(
                title=title, description=desc, location_text=loc_name,
                portal=self.portal_name, candidate_languages=candidate_languages,
            )
            if gate_status == "FILTERED_OUT":
                continue
            raw_emp = str((post.get("typeOfEmployment") or {}).get("label") or "")
            pub_dt, pub_str = parse_portal_published_at(post.get("releasedDate"))
            items.append({
                "portal": self.portal_name,
                "external_id": f"sr-{comp.lower()}-{post.get('id', '')}",
                "title": title,
                "company": str((post.get("company") or {}).get("name") or comp),
                "url": f"https://jobs.smartrecruiters.com/{comp}/{post.get('id', '')}",
                "market": "GLOBAL_REMOTE",
                "is_remote": bool(loc_obj.get("remote")) or is_rem,
                "remote_type": infer_remote_type(
                    bool(loc_obj.get("remote")) or is_rem,
                    loc_name,
                    desc,
                    explicit_workplace="hybrid" if (loc_obj.get("hybrid") and not loc_obj.get("remote")) else ("remote" if is_sr_remote else None),
                ),
                "employment_type": infer_employment_type(raw_emp, title, desc),
                "location": loc_name,
                "description_raw": desc[:4000],
                "detected_languages": langs,
                "posting_date": pub_str,
                "published_at": pub_dt,
                "status": "DISCOVERED",
            })
        return _sort_newest(items, cap=10)

    async def scrape(
        self, allow_network: bool = True, companies: Optional[List[str]] = None,
        domain_keywords: Optional[List[str]] = None, candidate_languages: Optional[List[str]] = None,
    ) -> List[Dict[str, Any]]:
        if not allow_network:
            return []
        kw_lower = [k.lower() for k in (domain_keywords or []) if k]
        batches = await asyncio.gather(
            *(self._scrape_company(c, kw_lower, candidate_languages) for c in (companies or self.DEFAULT_COMPANIES)[:5]),
            return_exceptions=True,
        )
        return _sort_newest([it for b in batches if isinstance(b, list) for it in b], cap=25)


class RecruiteeScraper(BasePortalScraper):
    """Scrapes public Recruitee career JSON feeds."""

    portal_name = "recruitee.com"
    DEFAULT_COMPANIES = ["bunq", "personio", "miro", "hotjar"]

    async def _scrape_company(
        self, comp: str, kw_lower: List[str], candidate_languages: Optional[List[str]]
    ) -> List[Dict[str, Any]]:
        api_url = f"https://{comp}.recruitee.com/api/offers/"
        data = await self.fetch_json(api_url, timeout=8.0)
        if not isinstance(data, dict):
            return []
        items: List[Dict[str, Any]] = []
        for offer in data.get("offers") or []:
            title = str(offer.get("title") or "").strip()
            if not title:
                continue
            dept = str(offer.get("department") or "").strip()
            is_rec_remote = bool(offer.get("remote"))
            base_loc = str(offer.get("location") or offer.get("city") or "").strip()
            loc_name = _with_remote_hint(base_loc, is_rec_remote)
            if kw_lower and not matches_domain_keywords(f"{title} {dept}", kw_lower[:16]):
                continue
            desc = str(offer.get("description") or f"{title} at {comp.capitalize()} ({loc_name})")
            is_rem, gate_status, _, langs = evaluate_remote_and_language_gate(
                title=title, description=desc, location_text=loc_name,
                portal=self.portal_name, candidate_languages=candidate_languages,
            )
            if gate_status == "FILTERED_OUT":
                continue
            pub_dt, pub_str = parse_portal_published_at(offer.get("published_at") or offer.get("created_at"))
            items.append({
                "portal": self.portal_name,
                "external_id": f"recruitee-{comp}-{offer.get('id', '')}",
                "title": title,
                "company": comp.capitalize(),
                "url": str(offer.get("careers_url") or api_url).strip(),
                "market": "GLOBAL_REMOTE",
                "is_remote": is_rec_remote or is_rem,
                "remote_type": infer_remote_type(
                    is_rec_remote or is_rem,
                    loc_name,
                    desc,
                    explicit_workplace="hybrid" if (offer.get("hybrid") and not is_rec_remote) else ("remote" if is_rec_remote else None),
                ),
                "employment_type": infer_employment_type(offer.get("employment_type_code"), title, desc),
                "location": loc_name,
                "description_raw": desc[:4000],
                "detected_languages": langs,
                "posting_date": pub_str,
                "published_at": pub_dt,
                "status": "DISCOVERED",
            })
        return _sort_newest(items, cap=10)

    async def scrape(
        self, allow_network: bool = True, companies: Optional[List[str]] = None,
        domain_keywords: Optional[List[str]] = None, candidate_languages: Optional[List[str]] = None,
    ) -> List[Dict[str, Any]]:
        if not allow_network:
            return []
        kw_lower = [k.lower() for k in (domain_keywords or []) if k]
        batches = await asyncio.gather(
            *(self._scrape_company(c, kw_lower, candidate_languages) for c in (companies or self.DEFAULT_COMPANIES)[:4]),
            return_exceptions=True,
        )
        return _sort_newest([it for b in batches if isinstance(b, list) for it in b], cap=20)


class BambooHRScraper(BasePortalScraper):
    """Scrapes public BambooHR company career JSON lists."""

    portal_name = "bamboohr.com"
    DEFAULT_COMPANIES = ["bamboohr", "zapier", "doist", "buffer"]

    async def _scrape_company(
        self, comp: str, kw_lower: List[str], candidate_languages: Optional[List[str]]
    ) -> List[Dict[str, Any]]:
        api_url = f"https://{comp}.bamboohr.com/careers/list"
        data = await self.fetch_json(api_url, timeout=8.0, headers={"X-Requested-With": "XMLHttpRequest"})
        if not isinstance(data, dict):
            return []
        items: List[Dict[str, Any]] = []
        for job in data.get("result") or []:
            title = str(job.get("jobOpeningName") or "").strip()
            if not title:
                continue
            dept = str(job.get("departmentLabel") or "").strip()
            loc_obj = job.get("location") or {}
            is_b_remote = bool(job.get("isRemote"))
            base_loc = ", ".join(str(x) for x in (loc_obj.get("city"), loc_obj.get("state")) if x)
            loc_name = _with_remote_hint(base_loc, is_b_remote)
            if kw_lower and not matches_domain_keywords(f"{title} {dept}", kw_lower[:16]):
                continue
            desc = f"{title} | Department: {dept or 'General'} | Location: {loc_name}"
            is_rem, gate_status, _, langs = evaluate_remote_and_language_gate(
                title=title, description=desc, location_text=loc_name,
                portal=self.portal_name, candidate_languages=candidate_languages,
            )
            if gate_status == "FILTERED_OUT":
                continue
            items.append({
                "portal": self.portal_name,
                "external_id": f"bamboohr-{comp}-{job.get('id', '')}",
                "title": title,
                "company": comp.capitalize(),
                "url": f"https://{comp}.bamboohr.com/careers/{job.get('id', '')}",
                "market": "GLOBAL_REMOTE",
                "is_remote": is_b_remote or is_rem,
                "remote_type": infer_remote_type(is_b_remote or is_rem, loc_name, desc),
                "employment_type": infer_employment_type(job.get("employmentStatusLabel"), title, desc),
                "location": loc_name,
                "description_raw": desc[:4000],
                "detected_languages": langs,
                "status": "DISCOVERED",
            })
        return items[:10]

    async def scrape(
        self, allow_network: bool = True, companies: Optional[List[str]] = None,
        domain_keywords: Optional[List[str]] = None, candidate_languages: Optional[List[str]] = None,
    ) -> List[Dict[str, Any]]:
        if not allow_network:
            return []
        kw_lower = [k.lower() for k in (domain_keywords or []) if k]
        batches = await asyncio.gather(
            *(self._scrape_company(c, kw_lower, candidate_languages) for c in (companies or self.DEFAULT_COMPANIES)[:4]),
            return_exceptions=True,
        )
        return _sort_newest([it for b in batches if isinstance(b, list) for it in b], cap=20)


greenhouse_scraper = GreenhouseScraper()
lever_scraper = LeverScraper()
ashby_scraper = AshbyScraper()
workable_scraper = WorkableScraper()
smartrecruiters_scraper = SmartRecruitersScraper()
recruitee_scraper = RecruiteeScraper()
bamboohr_scraper = BambooHRScraper()
