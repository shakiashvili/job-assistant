import re
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qsl, urlencode, urlparse

_TRACKING_PARAM_PREFIXES = ("utm_", "ref", "fbclid", "gclid", "trk", "source", "gh_src")
_NON_ALNUM_RE = re.compile(r"[^\w\u10A0-\u10FF]+", re.UNICODE)
_LEGAL_SUFFIX_RE = re.compile(r"\b(?:ltd|llc|jsc|inc|corp|gmbh|შპს|სს)\b", re.I)
_JOBS_GE_ID_RE = re.compile(r"jobs\.ge/(?:ge|en)/?\?.*?\bid=([\w-]+)", re.I)


def canonical_job_url_key(url: Any) -> str:
    """Normalizes job URL across /ge/ and /en/ paths and query tracking parameters."""
    raw = str(url or "").strip()
    if not raw or "portal.local/" in raw.lower():
        return ""
    raw = re.sub(r"^https?://(?:www\.)?", "", raw, flags=re.I).rstrip("/")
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
            if not k.lower().startswith("utm_") and k.lower() not in _TRACKING_PARAM_PREFIXES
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
    """Keep the first ranked row intact. Similar names alone are inconclusive."""
    clustered: List[Dict[str, Any]] = []
    index: Dict[Tuple[str, str], Dict[str, Any]] = {}
    titles: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for raw in items:
        item = dict(raw, also_on_portals=[], source_urls=[])
        keys = _identity_keys(item)
        primary = next((index[key] for key in keys if key in index), None)
        if primary is None:
            primary = item
            clustered.append(primary)
            ct = canonical_company_title_key(item.get("company"), item.get("title"))
            if ct:
                if ct in titles:
                    primary["possible_duplicate"] = titles[ct]["possible_duplicate"] = True
                titles[ct] = primary
        for key in keys:
            index[key] = primary
        portal = item.get("portal")
        if portal and portal != primary.get("portal") and portal not in primary["also_on_portals"]:
            primary["also_on_portals"].append(portal)
        if item.get("url") and item["url"] not in primary["source_urls"]:
            primary["source_urls"].append(item["url"])
    return clustered


def _identity_keys(item: Dict[str, Any]) -> List[Tuple[str, str]]:
    keys = []
    if item.get("portal") and item.get("external_id"):
        keys.append((str(item["portal"]), str(item["external_id"])))
    url = canonical_job_url_key(item.get("application_url") or item.get("url"))
    if url:
        keys.append(("url", url))
    return keys


def job_dedup_key(item: Dict[str, Any]) -> Optional[Tuple[str, str]]:
    return next(iter(_identity_keys(item)), None)
