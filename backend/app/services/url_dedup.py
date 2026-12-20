import re
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qsl, urlencode, urlparse

_TRACKING_PARAM_PREFIXES = ("utm_", "ref", "fbclid", "gclid", "trk", "source", "gh_src")
_NON_ALNUM_RE = re.compile(r"[^\w\u10A0-\u10FF]+", re.UNICODE)
_LEGAL_SUFFIX_RE = re.compile(r"\b(?:ltd|llc|jsc|inc|corp|gmbh|შპს|სს)\b", re.I)
_JOBS_GE_ID_RE = re.compile(r"jobs\.ge/(?:ge|en)/?\?.*?\bid=(\d+)", re.I)


def canonical_job_url_key(url: Any) -> str:
    """Normalizes job URL across /ge/ and /en/ paths and query tracking parameters."""
    raw = str(url or "").strip().lower()
    if not raw:
        return ""
    raw = re.sub(r"^https?://(?:www\.)?", "", raw).rstrip("/")
    m_jge = _JOBS_GE_ID_RE.search(raw)
    if m_jge:
        return f"jobs.ge/id={m_jge.group(1)}"
    try:
        parsed = urlparse("https://" + raw if "://" not in raw else raw)
        host = (parsed.netloc or "").lower()
        if host.startswith("www."):
            host = host[4:]
        path = re.sub(r"/+", "/", parsed.path or "").rstrip("/")
        kept = [
            (k, v)
            for k, v in parse_qsl(parsed.query, keep_blank_values=False)
            if not any(k.lower().startswith(p) for p in _TRACKING_PARAM_PREFIXES)
        ]
        kept.sort()
        q = urlencode(kept)
        return f"{host}{path}?{q}" if q else f"{host}{path}"
    except Exception:
        return raw


def canonical_company_title_key(company: Any, title: Any) -> Optional[Tuple[str, str]]:
    """Generates canonical (company, title) tuple stripped of legal suffixes and punctuation."""
    comp = _LEGAL_SUFFIX_RE.sub("", str(company or "").lower())
    comp = _NON_ALNUM_RE.sub(" ", comp).strip()
    t = _NON_ALNUM_RE.sub(" ", str(title or "").lower()).strip()
    if not comp or not t or comp in ("hiring company", "unknown", "confidential", "company", "employer"):
        return None
    return (comp, t)


def normalize_job_url(url: str) -> str:
    """Alias for canonical_job_url_key ensuring backward compatibility."""
    return canonical_job_url_key(url)


def cluster_cross_portal_jobs(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Deduplicates vacancies by canonical URL (including jobs.ge /ge/ vs /en/) AND normalized (company, title).
    Preserves target_email/EMAIL channel and higher suitability_score when merging duplicates.
    """
    clustered: List[Dict[str, Any]] = []
    by_url: Dict[str, Dict[str, Any]] = {}
    by_ct: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for raw in items:
        item = dict(raw)
        item.setdefault("also_on_portals", [])
        portal = str(item.get("portal") or "").strip()
        url_key = canonical_job_url_key(item.get("url"))
        ct_key = canonical_company_title_key(item.get("company"), item.get("title"))

        primary = by_url.get(url_key) if url_key else None
        if primary is None and ct_key is not None:
            primary = by_ct.get(ct_key)

        if primary is None:
            clustered.append(item)
            if url_key:
                by_url[url_key] = item
            if ct_key is not None:
                by_ct[ct_key] = item
        else:
            if portal and portal != primary.get("portal") and portal not in primary["also_on_portals"]:
                primary["also_on_portals"].append(portal)
            if not primary.get("target_email") and item.get("target_email"):
                primary["target_email"] = item["target_email"]
                primary["delivery_channel"] = "EMAIL"
            if float(item.get("suitability_score") or 0.0) > float(primary.get("suitability_score") or 0.0):
                primary["suitability_score"] = item["suitability_score"]
    return clustered


def job_dedup_key(item: Dict[str, Any]) -> Optional[Tuple[str, str]]:
    """Return the stable primary key used by cross-portal clustering."""
    url_key = canonical_job_url_key(item.get("url"))
    if url_key:
        return ("url", url_key)
    company_title = canonical_company_title_key(item.get("company"), item.get("title"))
    return ("company_title", "\0".join(company_title)) if company_title else None
