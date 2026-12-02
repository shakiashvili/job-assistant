import logging
import re
from typing import Any, Tuple, Optional
from urllib.parse import urlparse
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

HOSTNAME_PORTAL_MAP = {
    "jobs.dou.ua": "dou.ua",
    "dou.ua": "dou.ua",
    "djinni.co": "djinni.co",
    "jobs.ge": "jobs.ge",
    "www.jobs.ge": "jobs.ge",
    "hr.ge": "hr.ge",
    "www.hr.ge": "hr.ge",
    "hr.gov.ge": "hr.gov.ge",
    "www.hr.gov.ge": "hr.gov.ge",
    "headhunter.ge": "headhunter.ge",
    "hh.ge": "headhunter.ge",
    "studentjob.ge": "studentjob.ge",
    "www.studentjob.ge": "studentjob.ge",
    "jobs.ss.ge": "jobs.ss.ge",
    "myjobs.ge": "myjobs.ge",
    "www.myjobs.ge": "myjobs.ge",
    "justjoin.it": "justjoin.it",
    "boards.greenhouse.io": "greenhouse",
    "job-boards.greenhouse.io": "greenhouse",
    "greenhouse.io": "greenhouse",
    "jobs.lever.co": "lever",
    "lever.co": "lever",
    "jobs.ashbyhq.com": "ashby",
    "ashbyhq.com": "ashby",
    "apply.workable.com": "workable",
    "workable.com": "workable",
    "jobs.smartrecruiters.com": "smartrecruiters",
    "smartrecruiters.com": "smartrecruiters",
    "recruitee.com": "recruitee",
    "bamboohr.com": "bamboohr",
    "myworkdayjobs.com": "workday",
    "weworkremotely.com": "weworkremotely.com",
    "wellfound.com": "wellfound.com",
    "remotive.com": "remotive.com",
    "www.remotive.com": "remotive.com",
    "himalayas.app": "himalayas.app",
    "www.himalayas.app": "himalayas.app",
    "remoteok.com": "remoteok.com",
    "www.remoteok.com": "remoteok.com",
    "remoteok.io": "remoteok.com",
    "ss.ge": "jobs.ss.ge",
    "www.ss.ge": "jobs.ss.ge",
    "tbcbank.ge": "ge_direct_careers",
    "bog.ge": "ge_direct_careers",
    "bankofgeorgia.ge": "ge_direct_careers",
    "libertybank.ge": "ge_direct_careers",
    "credo.ge": "ge_direct_careers",
    "aversi.ge": "ge_direct_careers",
    "psp.ge": "ge_direct_careers",
    "gepha.com": "ge_direct_careers",
    "tegetamotors.ge": "ge_direct_careers",
    "m2.ge": "ge_direct_careers",
    "silknet.com": "ge_direct_careers",
    "magticom.ge": "ge_direct_careers",
    "epm.ge": "ge_direct_careers",
    "linkedin.com": "linkedin",
    "www.linkedin.com": "linkedin",
}


KNOWN_PORTALS = set(HOSTNAME_PORTAL_MAP.values())


def _extract_http_hostname(url: str) -> Optional[str]:
    """Extracts normalized hostname only for HTTP/HTTPS (or scheme-less web) URLs."""
    raw = (url or "").strip()
    if not raw or raw.lower().startswith(("file:", "javascript:", "data:", "mailto:", "about:")):
        return None

    parsed = urlparse(raw if "://" in raw else f"https://{raw}")
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return None

    return parsed.hostname.lower().strip().rstrip(".")


def detect_portal_from_url(url: str) -> str:
    """
    Detects portal strictly using canonical URL hostname parsing (urllib.parse.urlparse).
    """
    hostname = _extract_http_hostname(url)
    if not hostname:
        return "custom"

    if hostname in HOSTNAME_PORTAL_MAP:
        return HOSTNAME_PORTAL_MAP[hostname]

    for domain, portal in HOSTNAME_PORTAL_MAP.items():
        if hostname == domain or hostname.endswith(f".{domain}"):
            return portal

    return "custom"


def _extract_json_ld_job_posting(soup: BeautifulSoup) -> dict:
    """Extracts Schema.org JobPosting JSON-LD object when present."""
    import json
    for script in soup.find_all("script", type=re.compile(r"ld\+json", re.I)):
        try:
            content = (script.string or script.get_text() or "").strip()
            if not content:
                continue
            data = json.loads(content)
            candidates = data if isinstance(data, list) else [data]
            for c in candidates:
                if not isinstance(c, dict):
                    continue
                graph = c.get("@graph")
                items = graph if isinstance(graph, list) else [c]
                for item in items:
                    if not isinstance(item, dict):
                        continue
                    stype = str(item.get("@type") or "").strip().lower()
                    if stype == "jobposting" or "jobposting" in stype:
                        t = str(item.get("title") or item.get("name") or "").strip()
                        comp_raw = item.get("hiringOrganization")
                        comp = ""
                        if isinstance(comp_raw, dict):
                            comp = str(comp_raw.get("name") or "").strip()
                        elif isinstance(comp_raw, str):
                            comp = comp_raw.strip()
                        desc = str(item.get("description") or "").strip()
                        clean_d = BeautifulSoup(desc, "html.parser").get_text(separator="\n", strip=True) if desc else ""
                        return {
                            "title": t,
                            "company": comp,
                            "description_text": clean_d,
                            "date_posted": item.get("datePosted"),
                            "valid_through": item.get("validThrough"),
                            "employment_type": item.get("employmentType"),
                        }
        except Exception as exc:
            logger.debug("Ignoring malformed JSON-LD script block: %s", exc)
            continue
    return {}


def extract_json_ld_job_posting(html_or_soup: Any) -> dict:
    """Public helper to extract Schema.org JobPosting JSON-LD from raw HTML or BeautifulSoup."""
    if isinstance(html_or_soup, BeautifulSoup):
        return _extract_json_ld_job_posting(html_or_soup)
    soup = BeautifulSoup(str(html_or_soup or ""), "html.parser")
    return _extract_json_ld_job_posting(soup)


detect_portal = detect_portal_from_url

_DOM_FORM_PORTAL_MARKERS = (
    ("dou-apply-form", "dou.ua"),
    ("djinni-apply-form", "djinni.co"),
    ("jobsge-apply-form", "jobs.ge"),
    ("justjoin-apply-form", "justjoin.it"),
)


def _detect_portal_from_dom_markers(soup: BeautifulSoup) -> str:
    board_el = soup.find(True, attrs={"data-board": True})
    board_val = str(board_el.get("data-board", "")).strip().lower() if board_el else ""
    if board_val in KNOWN_PORTALS:
        return board_val
    if soup.find("input", attrs={"name": re.compile(r"^job_application\[", re.I)}):
        return "greenhouse"
    if soup.find("input", attrs={"name": "urls[LinkedIn]"}):
        return "lever"
    for form_id, portal_name in _DOM_FORM_PORTAL_MARKERS:
        if soup.find("form", id=form_id):
            return portal_name
    return "custom"


def detect_portal_from_html(html: str, url: Optional[str] = None) -> Tuple[str, dict]:
    """
    Extracts job metadata from HTML using semantic DOM selectors, Schema.org JSON-LD,
    and canonical URL hostname parsing. When an HTTP/HTTPS URL is provided, its hostname
    is authoritative and HTML metadata/links cannot spoof another portal.
    """
    hostname = _extract_http_hostname(url or "")
    portal_type = detect_portal_from_url(url or "")
    soup = BeautifulSoup(html or "", "html.parser")

    # 1. Try Schema.org JSON-LD JobPosting first
    json_ld = _extract_json_ld_job_posting(soup)

    if portal_type == "custom" and hostname is None:
        portal_type = _detect_portal_from_dom_markers(soup)

    # Extract Title via JSON-LD > semantic headings / OpenGraph metadata
    title = json_ld.get("title") or ""
    if not title:
        og_title = soup.find("meta", attrs={"property": "og:title"})
        h1_el = soup.find("h1")
        if h1_el and h1_el.get_text(strip=True):
            title = h1_el.get_text(strip=True)
        elif og_title and og_title.get("content"):
            title = str(og_title["content"]).strip()

    # Extract Company via JSON-LD > semantic selectors
    company = json_ld.get("company") or ""
    if not company:
        company_el = (
            soup.find(True, attrs={"itemprop": "hiringOrganization"})
            or soup.find("a", class_=re.compile(r"company", re.I))
            or soup.find("div", class_=re.compile(r"company|employer|posting-headline", re.I))
            or soup.find("span", class_=re.compile(r"company", re.I))
        )
        if company_el:
            company = company_el.get_text(strip=True).split("•")[0].strip()

    # Extract substantive description text
    desc_text = json_ld.get("description_text") or ""
    if not desc_text:
        main_el = (
            soup.find("main")
            or soup.find("article")
            or soup.find("div", class_=re.compile(r"description|vacancy|job-details|posting|b-typo|content", re.I))
            or soup.body
            or soup
        )
        desc_text = main_el.get_text(separator="\n", strip=True) if main_el else ""

    result_meta = {
        "title": title,
        "company": company,
        "description_text": desc_text[:15000],
    }
    for key in ("date_posted", "valid_through", "employment_type"):
        if json_ld.get(key):
            result_meta[key] = json_ld[key]

    return portal_type, result_meta
