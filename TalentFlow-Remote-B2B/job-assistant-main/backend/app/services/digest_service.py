"""Daily deduplicated job digest alerts over Email (HTML + Plain) and Telegram Bot API (HTML)."""

import html as _html
import logging
import os
import re
from datetime import UTC, datetime, timedelta
from typing import Any, Callable, Dict, List, Optional, Set, Tuple
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from sqlmodel import Session, and_, col, select

from ..config import FRONTEND_URL, reload_env_files
from ..db.database import engine, init_db
from ..db.models import (
    ApplicationRecord,
    ApplicationTracker,
    DigestDeliveryLog,
    JobPosting,
    Notification,
    SavedSearch,
    User,
    UserJobMatch,
    utc_now,
)
from ..db.profile_repository import ground_truth_store
from .company_validator import MAX_ACTIVE_JOB_AGE_DAYS, company_validator
from .gmail_service import gmail_service
from .job_query_service import (
    POST_DISCOVERED_MATCH_STATUSES,
    PRE_APPLIED_TRACKER_STATUSES,
    matches_experience_level_filter,
    is_remote_b2b,
)
from .link_validator import is_vacancy_deadline_expired
from .matcher_service import matcher_service, skills_match_token
from .matching.gates import build_vacancy_gaps, run_gate_pipeline
from .scrapers.base_scraper import classify_georgia_b2b_suitability
from .telegram_service import escape_telegram_html, telegram_service
from .url_dedup import (
    canonical_company_title_key as _norm_company_title_key,
    canonical_job_url_key as _norm_url,
)

logger = logging.getLogger(__name__)

_TIER_LABELS_EN: Dict[str, str] = {
    "DIRECT": "Direct Matches",
    "ADJACENT": "Adjacent Roles",
    "PUBLIC_INTERNSHIP": "Public Sector & Internships",
}

_TIER_LABELS_KA: Dict[str, str] = {
    "DIRECT": "პირდაპირი შესაბამისობა",
    "ADJACENT": "მომიჯნავე პოზიციები",
    "PUBLIC_INTERNSHIP": "საჯარო სექტორი და სტაჟირება",
}

_NON_ALNUM_RE = re.compile(r"[^a-z0-9\u10A0-\u10FF]+", re.I)


def _maybe_reload_env() -> None:
    if not os.getenv("PYTEST_CURRENT_TEST"):
        reload_env_files()


def get_digest_timezone_name() -> str:
    _maybe_reload_env()
    return (os.getenv("DAILY_DIGEST_TIMEZONE") or "Asia/Tbilisi").strip() or "Asia/Tbilisi"


def get_local_digest_date(now_utc: Optional[datetime] = None, tz_name: Optional[str] = None) -> str:
    """Returns local calendar YYYY-MM-DD in the configured digest timezone (default Asia/Tbilisi)."""
    tz_label = tz_name or get_digest_timezone_name()
    base = now_utc or datetime.now(UTC)
    if base.tzinfo is None:
        base = base.replace(tzinfo=UTC)
    try:
        local_dt = base.astimezone(ZoneInfo(tz_label))
    except ZoneInfoNotFoundError:
        local_dt = base + timedelta(hours=4)
    return local_dt.strftime("%Y-%m-%d")


def _job_matches_saved_filter(
    job: JobPosting,
    match: UserJobMatch,
    filters: Dict[str, Any],
    min_score_floor: float,
) -> bool:
    score = float(match.suitability_score or 0.0)
    req_min = max(float(filters.get("min_score") or 0.0), min_score_floor)
    if score < req_min:
        return False
    portal = str(filters.get("portal") or "ALL").strip()
    if portal and portal.upper() != "ALL" and (job.portal or "").lower() != portal.lower():
        return False
    search_q = str(filters.get("search") or "").strip().lower()
    if search_q:
        haystack = f"{job.title or ''} {job.company or ''} {job.description_raw or ''}".lower()
        if search_q not in haystack:
            return False
    exp_lvl = str(filters.get("experience_level") or "").strip()
    if exp_lvl and exp_lvl.lower() != "all" and not matches_experience_level_filter(
        {
            "title": job.title or "",
            "description_raw": job.description_raw or "",
            "employment_type": job.employment_type,
            "experience_min_years": job.experience_min_years,
        },
        exp_lvl,
    ):
        return False
    mode = str(filters.get("remote_type") or "ALL").strip().upper()
    if mode != "ALL" and (job.remote_type != mode or (mode == "REMOTE" and not job.is_remote)):
        return False
    return not filters.get("b2b_only") or is_remote_b2b(job)


def _extract_skill_gaps(
    job: JobPosting,
    u_match: UserJobMatch,
    cand_skills: List[str],
    cand_blob: str,
) -> Tuple[List[str], List[str]]:
    matched = [str(s) for s in (u_match.matched_skills or []) if str(s).strip()][:8]
    missing = [str(s) for s in (u_match.missing_skills or []) if str(s).strip()][:8]
    if not matched and not missing and cand_skills:
        reqs = matcher_service.extract_job_requirements(job.title or "", job.description_raw or "")
        for req in reqs[:12]:
            if skills_match_token(req, cand_skills, cand_blob):
                if req not in matched:
                    matched.append(req)
            elif req not in missing:
                missing.append(req)
    return matched[:8], missing[:8]


def _format_salary_display(job: JobPosting) -> str:
    smin = job.salary_min
    smax = job.salary_max
    cur = (job.salary_currency or "").strip().upper()
    if not smin and not smax:
        return ""
    if smin and smax and smin != smax:
        return f"{int(smin):,}–{int(smax):,} {cur}".strip()
    val = int(smax or smin or 0)
    return f"{val:,} {cur}".strip()


def _compute_freshness_label(job: JobPosting, lang: str = "en") -> str:
    ref_dt = job.published_at or job.scraped_at
    if ref_dt is None:
        return "ახალი" if lang == "ka" else "Fresh"
    now = datetime.now(UTC)
    dt = ref_dt if ref_dt.tzinfo else ref_dt.replace(tzinfo=UTC)
    delta = now - dt
    hours = max(0, int(delta.total_seconds() // 3600))
    days = max(0, delta.days)
    if hours < 24:
        if hours <= 1:
            return "გამოქვეყნდა დღეს" if lang == "ka" else "Posted today"
        return f"ახალი ({hours}სთ წინ)" if lang == "ka" else f"New ({hours}h ago)"
    if days == 1:
        return "გუშინ" if lang == "ka" else "1d ago"
    return f"{days} დღის წინ" if lang == "ka" else f"{days}d ago"


def _compute_experience_fit(req_years: Optional[float], cand_years: Optional[float], lang: str = "en") -> str:
    if req_years is None:
        return "გამოცდილება: მოქნილი" if lang == "ka" else "Exp: Flexible"
    if cand_years is None:
        return f"საჭიროა {req_years:g}+ წელი" if lang == "ka" else f"Needs {req_years:g}+ yr"
    if cand_years + 0.5 >= req_years:
        return (
            f"OK ({cand_years:g} წ vs {req_years:g}+ წ)"
            if lang == "ka"
            else f"OK ({cand_years:g} yrs vs {req_years:g}+ yr)"
        )
    return (
        f"გამოწვევა (საჭიროა {req_years:g} წ, გაქვთ {cand_years:g} წ)"
        if lang == "ka"
        else f"Stretch (needs {req_years:g} yrs, you have {cand_years:g} yrs)"
    )


def _compute_language_fit(req_langs: List[str], spoken_langs: Optional[List[str]], lang: str = "en") -> str:
    cleaned = [str(x).strip() for x in (req_langs or []) if str(x).strip()]
    if not cleaned:
        return "OK"
    if not spoken_langs:
        return f"ენები: {', '.join(cleaned[:2])}" if lang == "ka" else f"Lang: {', '.join(cleaned[:2])}"
    spoken_low = {s.lower() for s in spoken_langs}
    unmatched = [r for r in cleaned if not any(r.lower()[:3] in sp or sp[:3] in r.lower() for sp in spoken_low)]
    if not unmatched:
        return f"OK ({'/'.join(cleaned[:2])})"
    return (
        f"ხარვეზი: საჭიროა {', '.join(unmatched[:2])}"
        if lang == "ka"
        else f"Gap: {', '.join(unmatched[:2])} required"
    )


def _compute_work_mode_location(job: JobPosting, geo_info: Dict[str, Any], lang: str = "en") -> str:
    mode = (job.remote_type or "UNKNOWN").title()
    if lang == "ka":
        mode = {"Remote": "დისტანციური", "Hybrid": "ჰიბრიდული", "Onsite": "ოფისი"}.get(mode, mode)
    if is_remote_b2b(job) and geo_info.get("georgia_eligible"):
        return f"{mode} · {'Remote B2B' if lang == 'en' else 'დისტანციური B2B (საქართველოდან)'}"
    loc = ", ".join(p for p in (job.city, job.country) if p) or ("თბილისი / საქართველო" if str(job.market or "").startswith("GE") and lang == "ka" else str(job.market or "Global"))
    return f"{loc} · {mode}"


def _build_action_tip(missing: List[str], gaps: List[Dict[str, str]], matched: List[str], lang: str = "en") -> str:
    if missing:
        top_miss = ", ".join(missing[:2])
        if lang == "ka":
            return f"ხაზი გაუსვით გადასატან გამოცდილებას და მოემზადეთ {top_miss}-ის საკითხებზე (ფაქტების გამოგონების გარეშე)."
        return f"Highlight transferable strengths and prep honest bridge examples for {top_miss}."
    non_skill = [g for g in gaps if str(g.get("category", "")).lower() != "skills" and g.get("detail")]
    if non_skill:
        detail = str(non_skill[0].get("detail") or "")[:95]
        return f"გასათვალისწინებელი: {detail}" if lang == "ka" else f"Address upfront: {detail}"
    if matched:
        top_hit = ", ".join(matched[:3])
        return (
            f"ძლიერი თანხვედრა: CV-ში წინა პლანზე გამოიტანეთ {top_hit}."
            if lang == "ka"
            else f"Strong fit: lead your CV summary with verified results in {top_hit}."
        )
    return (
        "მოარგეთ CV-ის შეჯამება ამ ვაკანსიის საკვანძო მოთხოვნებს."
        if lang == "ka"
        else "Tailor your CV summary to mirror this role's top verified deliverables."
    )


def _serialize_digest_job(
    job: JobPosting,
    u_match: UserJobMatch,
    cand_skills: List[str],
    cand_blob: str,
    parsed_profile: Optional[Dict[str, Any]] = None,
    lang: str = "en",
) -> Dict[str, Any]:
    score = round(float(u_match.suitability_score or 0.0), 1)
    mismatch_pct = round(max(0.0, 100.0 - score), 1)
    matched, missing = _extract_skill_gaps(job, u_match, cand_skills, cand_blob)
    tier = str(u_match.match_tier or ("PUBLIC_INTERNSHIP" if job.portal == "hr.gov.ge" else "DIRECT"))
    gate_results = (
        run_gate_pipeline(
            title=job.title or "",
            description=job.description_raw or "",
            parsed_skills=parsed_profile,
            portal=job.portal or "generic",
            company=job.company or "",
        )
        if parsed_profile
        else []
    )
    geo_info = classify_georgia_b2b_suitability(
        title=str(job.title or ""),
        description=str(job.description_raw or ""),
        location_text=str(job.market or ""),
        portal=str(job.portal or ""),
        market=str(job.market or ""),
        salary_currency=job.salary_currency,
    )
    cand_years = parsed_profile.get("years_experience") if parsed_profile else None
    spoken_langs = list(parsed_profile.get("spoken_languages") or []) if parsed_profile else None
    gaps = build_vacancy_gaps(
        gate_results=gate_results,
        missing_skills=missing,
        experience_min_years=job.experience_min_years,
        candidate_years=float(cand_years) if cand_years is not None else None,
        language_requirements=list(job.language_requirements or []),
        spoken_languages=spoken_langs,
        eligibility_note=str(geo_info.get("eligibility_note") or ""),
        georgia_eligible=geo_info.get("georgia_eligible"),
        match_tier=tier,
    )
    total_sk = len(matched) + len(missing)
    sk_pct = int(round((len(matched) / total_sk) * 100)) if total_sk > 0 else int(round(score))
    skills_ratio = f"{len(matched)}/{total_sk} ({sk_pct}%)" if total_sk > 0 else f"{int(round(score))}%"
    fe_base = (FRONTEND_URL or "http://localhost:5173").rstrip("/")
    tailor_url = f"{fe_base}/?tab=cv&job_id={job.id}" if job.id is not None else fe_base

    return {
        "job_id": job.id,
        "title": job.title,
        "company": job.company,
        "portal": job.portal,
        "url": job.url,
        "score": score,
        "match_pct": score,
        "mismatch_pct": mismatch_pct,
        "gap_pct": mismatch_pct,
        "tier": tier,
        "matched_skills": matched,
        "missing_skills": missing,
        "gaps": gaps,
        "skills_ratio": skills_ratio,
        "experience_fit": _compute_experience_fit(job.experience_min_years, float(cand_years) if cand_years is not None else None, lang),
        "language_fit": _compute_language_fit(list(job.language_requirements or []), spoken_langs, lang),
        "work_mode_and_location": _compute_work_mode_location(job, geo_info, lang),
        "salary_display": _format_salary_display(job),
        "freshness_label": _compute_freshness_label(job, lang),
        "deadline_text": (job.deadline_text or "").strip(),
        "action_tip": _build_action_tip(missing, gaps, matched, lang),
        "tailor_url": tailor_url,
    }


def _load_candidate_skill_context(user_id: int) -> Tuple[List[str], str, Optional[Dict[str, Any]]]:
    profile = ground_truth_store.get_profile_record(user_id=user_id)
    if profile is None:
        return [], "", None
    ps: Dict[str, Any] = dict(profile.parsed_skills) if isinstance(profile.parsed_skills, dict) else {}
    raw_skills = list(ps.get("all_skills") or ps.get("verified_skills") or [])
    if not raw_skills and (profile.raw_markdown or "").strip():
        parsed = matcher_service.parse_skills_markdown(profile.raw_markdown)
        ps.update(parsed)
        raw_skills = list(parsed.get("all_skills") or [])
    if profile.experience_years is not None:
        ps.setdefault("years_experience", profile.experience_years)
        ps.setdefault("experience_years", profile.experience_years)
    cleaned = [str(s).strip() for s in raw_skills if str(s).strip()]
    ps.setdefault("all_skills", cleaned)
    return cleaned, " ".join(cleaned), ps or None


def _load_progressed_applications(session: Session, user_id: int) -> Tuple[Set[int], Set[str]]:
    """Returns (job_posting_ids, normalized_urls) for vacancies already past Discovered."""
    progressed_ids: Set[int] = set()
    progressed_urls: Set[str] = set()
    trackers = session.exec(
        select(ApplicationTracker).where(
            col(ApplicationTracker.user_id) == user_id,
            col(ApplicationTracker.is_deleted) == False,
            col(ApplicationTracker.status).not_in(PRE_APPLIED_TRACKER_STATUSES),
        )
    ).all()
    for tr in trackers:
        if tr.job_posting_id is not None:
            progressed_ids.add(int(tr.job_posting_id))
        u_norm = _norm_url(tr.job_url)
        if u_norm:
            progressed_urls.add(u_norm)

    records = session.exec(
        select(ApplicationRecord.job_posting_id).where(
            col(ApplicationRecord.user_id) == user_id,
            col(ApplicationRecord.job_posting_id).is_not(None),
            col(ApplicationRecord.submission_status).not_in(PRE_APPLIED_TRACKER_STATUSES),
        )
    ).all()
    for rid in records:
        if rid is not None:
            progressed_ids.add(int(rid))
    return progressed_ids, progressed_urls


def _is_progressed(job: JobPosting, progressed_ids: Set[int], progressed_urls: Set[str]) -> bool:
    if job.id is not None and int(job.id) in progressed_ids:
        return True
    u_norm = _norm_url(job.url)
    return bool(u_norm and u_norm in progressed_urls)


def _load_previously_sent_and_yesterday(
    session: Session,
    user_id: int,
    today_date: str,
    progressed_ids: Set[int],
    progressed_urls: Set[str],
    channel: Optional[str] = None,
) -> Tuple[Set[int], Set[str], Set[Tuple[str, str]], List[Dict[str, Any]]]:
    """
    Returns (sent_job_ids, sent_urls, sent_company_title_keys, exact_yesterday_reminders).
    STRICT: Only vacancies delivered literally yesterday (today - 1 day) appear in yesterday_reminders.
    Jobs sent 2+ days ago are NEVER included in yesterday_reminders.
    Channel-scoped: When channel is passed (e.g. 'email' or 'telegram'), only logs delivered to that channel
    are counted as sent, so sending to Telegram never blocks email delivery.
    """
    prev_logs = session.exec(
        select(DigestDeliveryLog)
        .where(col(DigestDeliveryLog.user_id) == user_id)
        .order_by(col(DigestDeliveryLog.sent_at).desc())
    ).all()
    target_ch = channel.strip().lower() if channel else None
    matching_logs = [
        lg for lg in prev_logs
        if not target_ch or target_ch in [c.strip().lower() for c in (lg.channels or "").split(",") if c.strip()]
    ]
    sent_job_ids: Set[int] = {
        int(lg.job_posting_id) for lg in matching_logs if lg.job_posting_id is not None
    }
    sent_urls: Set[str] = set()
    sent_ct_keys: Set[Tuple[str, str]] = set()
    if sent_job_ids:
        sent_jobs = session.exec(
            select(JobPosting).where(col(JobPosting.id).in_(list(sent_job_ids)))
        ).all()
        for sj in sent_jobs:
            u = _norm_url(sj.url)
            if u:
                sent_urls.add(u)
            ct = _norm_company_title_key(sj.company, sj.title)
            if ct:
                sent_ct_keys.add(ct)

    # Exact calendar date for yesterday (NEVER fall back to 2+ days ago!)
    try:
        today_dt = datetime.strptime(today_date, "%Y-%m-%d")
    except ValueError:
        today_dt = datetime.now(UTC)
    yesterday_date = (today_dt - timedelta(days=1)).strftime("%Y-%m-%d")

    yest_job_ids = [
        int(lg.job_posting_id)
        for lg in matching_logs
        if lg.digest_date == yesterday_date and lg.job_posting_id is not None
    ]
    if not yest_job_ids:
        return sent_job_ids, sent_urls, sent_ct_keys, []

    pending_ids = [jid for jid in dict.fromkeys(yest_job_ids) if jid not in progressed_ids][:10]
    if not pending_ids:
        return sent_job_ids, sent_urls, sent_ct_keys, []

    yest_rows = session.exec(
        select(JobPosting, UserJobMatch)
        .join(
            UserJobMatch,
            and_(
                col(UserJobMatch.job_posting_id) == col(JobPosting.id),
                col(UserJobMatch.user_id) == user_id,
            ),
        )
        .where(
            col(JobPosting.id).in_(pending_ids),
            col(JobPosting.is_expired) == False,
            col(UserJobMatch.status).not_in(POST_DISCOVERED_MATCH_STATUSES),
        )
    ).all()
    reminders = [
        {
            "job_id": jp.id,
            "title": jp.title,
            "company": jp.company,
            "portal": jp.portal,
            "url": jp.url,
            "score": round(float(um.suitability_score or 0.0), 1),
            "mismatch_pct": round(max(0.0, 100.0 - float(um.suitability_score or 0.0)), 1),
            "sent_date": yesterday_date,
        }
        for jp, um in yest_rows
        if not _is_progressed(jp, progressed_ids, progressed_urls)
        and not is_vacancy_deadline_expired(jp.deadline_text, jp.description_raw)
    ][:5]
    return sent_job_ids, sent_urls, sent_ct_keys, reminders


def _is_already_sent_duplicate(
    job: JobPosting,
    sent_job_ids: Set[int],
    sent_urls: Set[str],
    sent_ct_keys: Set[Tuple[str, str]],
) -> bool:
    if job.id is not None and int(job.id) in sent_job_ids:
        return True
    u = _norm_url(job.url)
    if u and u in sent_urls:
        return True
    ct = _norm_company_title_key(job.company, job.title)
    return bool(ct and ct in sent_ct_keys)


def _group_all_vacancies(
    rows: List[Tuple[JobPosting, UserJobMatch]],
    sent_job_ids: Set[int],
    sent_urls: Set[str],
    sent_ct_keys: Set[Tuple[str, str]],
    floor: float,
    limit_per_group: int,
    cand_skills: List[str],
    cand_blob: str,
    parsed_profile: Optional[Dict[str, Any]] = None,
    lang: str = "en",
) -> Tuple[List[Dict[str, Any]], int, List[int]]:
    """Groups every fresh non-sent vacancy across Direct, Adjacent, and Public Sector tiers."""
    by_tier: Dict[str, List[Dict[str, Any]]] = {"DIRECT": [], "ADJACENT": [], "PUBLIC_INTERNSHIP": []}
    new_job_ids: List[int] = []
    seen_urls: Set[str] = set(sent_urls)
    seen_cts: Set[Tuple[str, str]] = set(sent_ct_keys)
    tier_labels = _TIER_LABELS_KA if lang == "ka" else _TIER_LABELS_EN

    for job, u_match in rows:
        if job.id is None or _is_already_sent_duplicate(job, sent_job_ids, seen_urls, seen_cts):
            continue
        if float(u_match.suitability_score or 0.0) < floor:
            continue
        item = _serialize_digest_job(job, u_match, cand_skills, cand_blob, parsed_profile, lang=lang)
        tier_key = item["tier"] if item["tier"] in by_tier else "DIRECT"
        if len(by_tier[tier_key]) < limit_per_group:
            by_tier[tier_key].append(item)
            new_job_ids.append(int(job.id))
            u = _norm_url(job.url)
            if u:
                seen_urls.add(u)
            ct = _norm_company_title_key(job.company, job.title)
            if ct:
                seen_cts.add(ct)

    groups: List[Dict[str, Any]] = []
    total = 0
    for tk in ("DIRECT", "ADJACENT", "PUBLIC_INTERNSHIP"):
        if by_tier[tk]:
            total += len(by_tier[tk])
            groups.append({
                "search_id": None,
                "tier_key": tk,
                "search_name": tier_labels[tk],
                "matches": by_tier[tk],
            })
    return groups, total, new_job_ids


def _group_saved_searches(
    session: Session,
    searches: List[SavedSearch],
    rows: List[Tuple[JobPosting, UserJobMatch]],
    sent_job_ids: Set[int],
    sent_urls: Set[str],
    sent_ct_keys: Set[Tuple[str, str]],
    floor: float,
    limit_per_search: int,
    cand_skills: List[str],
    cand_blob: str,
    parsed_profile: Optional[Dict[str, Any]] = None,
    lang: str = "en",
) -> Tuple[List[Dict[str, Any]], int, List[int]]:
    groups: List[Dict[str, Any]] = []
    seen_in_digest: Set[int] = set()
    seen_urls: Set[str] = set(sent_urls)
    seen_cts: Set[Tuple[str, str]] = set(sent_ct_keys)
    new_job_ids: List[int] = []
    total = 0
    for s_row in searches:
        filters = dict(s_row.filters or {})
        matched_jobs: List[Dict[str, Any]] = []
        for job, u_match in rows:
            if job.id is None or job.id in seen_in_digest or _is_already_sent_duplicate(job, sent_job_ids, seen_urls, seen_cts):
                continue
            if _job_matches_saved_filter(job, u_match, filters, floor):
                matched_jobs.append(_serialize_digest_job(job, u_match, cand_skills, cand_blob, parsed_profile, lang=lang))
                seen_in_digest.add(int(job.id))
                new_job_ids.append(int(job.id))
                u = _norm_url(job.url)
                if u:
                    seen_urls.add(u)
                ct = _norm_company_title_key(job.company, job.title)
                if ct:
                    seen_cts.add(ct)
                if len(matched_jobs) >= limit_per_search:
                    break
        if matched_jobs:
            total += len(matched_jobs)
            groups.append({"search_id": s_row.id, "search_name": s_row.name, "matches": matched_jobs})
            s_row.last_run_at = utc_now()
            session.add(s_row)
    return groups, total, new_job_ids


def collect_saved_search_digest(
    user_id: int,
    *,
    min_score_override: Optional[float] = None,
    limit_per_search: int = 15,
    include_all_vacancies: bool = True,
    digest_date: Optional[str] = None,
    language: str = "en",
    fresh_only: bool = True,
    max_age_days: int = 30,
    channel: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Collects ONLY fresh (never previously sent by ID, URL, or company+title) vacancies,
    computes deep Match % / Gap % / skill ratio / experience & language fit, and attaches strict yesterday-only reminders.
    """
    init_db()
    lang = "ka" if str(language or "en").lower().startswith("ka") else "en"
    today_date = digest_date or get_local_digest_date()
    floor = float(min_score_override) if min_score_override is not None else 0.0
    cand_skills, cand_blob, parsed_profile = _load_candidate_skill_context(user_id)
    stale_cutoff = datetime.now(UTC) - timedelta(days=max(1, max_age_days))

    with Session(engine) as session:
        searches = list(
            session.exec(
                select(SavedSearch).where(
                    col(SavedSearch.user_id) == user_id,
                    col(SavedSearch.notify_on_new) == True,
                )
            ).all()
        )
        progressed_ids, progressed_urls = _load_progressed_applications(session, user_id)
        sent_job_ids, sent_urls, sent_ct_keys, yesterday_reminders = _load_previously_sent_and_yesterday(
            session, user_id, today_date, progressed_ids, progressed_urls, channel=channel
        )

        raw_rows = list(
            session.exec(
                select(JobPosting, UserJobMatch)
                .join(
                    UserJobMatch,
                    and_(
                        col(UserJobMatch.job_posting_id) == col(JobPosting.id),
                        col(UserJobMatch.user_id) == user_id,
                    ),
                )
                .where(
                    col(JobPosting.is_expired) == False,
                    col(UserJobMatch.status) != "FILTERED_OUT",
                    col(UserJobMatch.status).not_in(POST_DISCOVERED_MATCH_STATUSES),
                    col(UserJobMatch.is_ignored) == False,
                )
                .order_by(col(UserJobMatch.suitability_score).desc(), col(JobPosting.scraped_at).desc())
                .limit(250)
            ).all()
        )
        effective_age_cap = min(max(1, max_age_days), MAX_ACTIVE_JOB_AGE_DAYS)
        stale_cutoff = datetime.now(UTC) - timedelta(days=effective_age_cap)
        rows: List[Tuple[JobPosting, UserJobMatch]] = []
        for jp, um in raw_rows:
            if _is_progressed(jp, progressed_ids, progressed_urls):
                continue
            if is_vacancy_deadline_expired(jp.deadline_text, jp.description_raw):
                continue
            ref_dt = jp.published_at or jp.scraped_at
            if fresh_only and ref_dt is not None:
                p_dt = ref_dt if ref_dt.tzinfo else ref_dt.replace(tzinfo=UTC)
                if p_dt < stale_cutoff:
                    continue
            trust_check = company_validator.compute_vacancy_trust_score(
                {
                    "company": jp.company,
                    "title": jp.title,
                    "description_raw": jp.description_raw,
                    "portal": jp.portal,
                    "market": jp.market,
                    "target_email": jp.target_email,
                    "published_at": jp.published_at,
                    "scraped_at": jp.scraped_at,
                    "salary_min": jp.salary_min,
                    "salary_max": jp.salary_max,
                }
            )
            if trust_check.get("is_ghosted") or trust_check.get("trust_badge") == "GHOST_RISK":
                continue
            rows.append((jp, um))

        if include_all_vacancies:
            groups, total_matches, new_job_ids = _group_all_vacancies(
                rows, sent_job_ids, sent_urls, sent_ct_keys, floor, limit_per_search, cand_skills, cand_blob, parsed_profile, lang=lang
            )
            mode = "all_vacancies"
        elif searches:
            groups, total_matches, new_job_ids = _group_saved_searches(
                session, searches, rows, sent_job_ids, sent_urls, sent_ct_keys, floor, limit_per_search, cand_skills, cand_blob, parsed_profile, lang=lang
            )
            mode = "saved_searches"
        else:
            groups, total_matches, new_job_ids = [], 0, []
            mode = "no_saved_search"
        session.commit()

    all_items = [m for grp in groups for m in grp["matches"]]
    top_picks = sum(1 for m in all_items if float(m.get("score") or 0) >= 80.0)
    avg_fit = round(sum(float(m.get("score") or 0) for m in all_items) / len(all_items), 1) if all_items else 0.0

    return {
        "digest_date": today_date,
        "language": lang,
        "mode": mode,
        "searches_evaluated": len(searches),
        "total_matches": total_matches,
        "top_picks_count": top_picks,
        "avg_fit_pct": avg_fit,
        "previously_sent_skipped": len(sent_job_ids),
        "new_job_ids": new_job_ids,
        "groups": groups,
        "yesterday_reminders": yesterday_reminders,
    }


def format_digest_text(digest: Dict[str, Any], lang: Optional[str] = None) -> str:
    """Renders a clean plain-text daily digest in EN or KA with match %, gap %, skill ratio, gaps, and tips."""
    active_lang = "ka" if str(lang or digest.get("language") or "en").lower().startswith("ka") else "en"
    date_lbl = digest.get("digest_date") or get_local_digest_date()
    groups = digest.get("groups") or []
    reminders = digest.get("yesterday_reminders") or []
    lines: List[str] = []

    if not groups:
        if active_lang == "ka":
            lines.append(
                f"TalentFlow ყოველდღიური მიმოხილვა ({date_lbl}): დღეს ახალი შესაბამისი ვაკანსია არ გამოჩენილა "
                f"({digest.get('previously_sent_skipped', 0)} ადრე გაგზავნილი ვაკანსია არ მეორდება)."
            )
        elif digest.get("mode") == "no_saved_search":
            lines.append(
                f"TalentFlow Daily Digest ({date_lbl}): No saved job search was configured for today. "
                "Enable 'All Vacancies' or save a search filter in Discovery Feed to receive daily matches."
            )
        else:
            lines.append(
                f"TalentFlow Daily Digest ({date_lbl}): No new matching vacancies were found today "
                f"({digest.get('previously_sent_skipped', 0)} previously sent vacancy(ies) were not resent)."
            )
    else:
        hdr = (
            f"TalentFlow ყოველდღიური ვაკანსიები ({date_lbl}) — {digest['total_matches']} ახალი ვაკანსია:"
            if active_lang == "ka"
            else f"TalentFlow Daily Job Digest ({date_lbl}) — {digest['total_matches']} NEW vacancy(ies):"
        )
        lines.append(hdr)
        for grp in groups:
            lines.append(f"\n[{grp['search_name']}]")
            for m in grp["matches"]:
                miss_txt = ", ".join((m.get("missing_skills") or [])[:5]) or ("არ გამოვლენილა" if active_lang == "ka" else "None detected")
                match_txt = ", ".join((m.get("matched_skills") or [])[:4]) or ("პროფილის თანხვედრა" if active_lang == "ka" else "Profile fit")
                meta = " · ".join(p for p in (m.get("portal"), m.get("work_mode_and_location"), m.get("freshness_label"), m.get("salary_display")) if p)
                dl = f" | Deadline: {m['deadline_text']}" if m.get("deadline_text") else ""
                structural_gaps = [
                    f"{gp.get('category', 'Gap')}: {gp.get('detail', '')}"
                    for gp in (m.get("gaps") or [])
                    if isinstance(gp, dict) and str(gp.get("category") or "").lower() != "skills"
                ]
                gaps_line = f"\n  Gaps: {'; '.join(structural_gaps[:3])}" if structural_gaps else ""
                lines.append(
                    f"• {m['title']} @ {m['company']} ({meta}{dl})\n"
                    f"  Match: {m['score']}% | Mismatch/Gap: {m['mismatch_pct']}% | Skills: {m.get('skills_ratio', '')} · {m.get('experience_fit', '')} · {m.get('language_fit', '')}\n"
                    f"  Matched: {match_txt}\n"
                    f"  Missing skills: {miss_txt}{gaps_line}\n"
                    f"  Tip: {m.get('action_tip', '')}\n"
                    f"  Apply: {m['url']} | Tailor CV: {m.get('tailor_url', '')}"
                )

    if reminders:
        sent_day = reminders[0].get("sent_date", "yesterday")
        r_hdr = (
            f"\nშეხსენება — გუშინდელი ვაკანსიები ({sent_day}):"
            if active_lang == "ka"
            else f"\nReminder — Yesterday's vacancies ({sent_day}, not re-sent in full):"
        )
        lines.append(r_hdr)
        for r in reminders[:5]:
            lines.append(f"- {r['title']} @ {r['company']} ({r['portal']}) — Match {r['score']}% | Gap {r['mismatch_pct']}% | {r.get('url', '')}")

    return "\n".join(lines)


def format_digest_telegram_html(digest: Dict[str, Any], lang: Optional[str] = None) -> str:
    """Formats daily digest as clean, HTML-escaped Telegram HTML (parse_mode='HTML')."""
    active_lang = "ka" if str(lang or digest.get("language") or "en").lower().startswith("ka") else "en"
    date_lbl = escape_telegram_html(digest.get("digest_date") or get_local_digest_date())
    groups = digest.get("groups") or []
    reminders = digest.get("yesterday_reminders") or []
    total_new = int(digest.get("total_matches") or 0)
    top_picks = int(digest.get("top_picks_count") or 0)
    lines: List[str] = []

    if not groups:
        skipped = int(digest.get("previously_sent_skipped") or 0)
        if active_lang == "ka":
            lines.append(f"📬 <b>TalentFlow ყოველდღიური ვაკანსიები ({date_lbl})</b>")
            lines.append(f"დღეს ახალი შესაბამისი ვაკანსიები არ დამატებულა ({skipped} ადრე გაგზავნილი გამოტოვებულია).")
        else:
            lines.append(f"📬 <b>TalentFlow Daily Jobs ({date_lbl})</b>")
            lines.append(f"No fresh matching vacancies today ({skipped} previously sent skipped).")
    else:
        badge = (
            f" · ⭐ <b>{top_picks} ტოპ არჩევანი (80%+)</b>" if active_lang == "ka" else f" · ⭐ <b>{top_picks} Top Pick(s) (80%+)</b>"
        ) if top_picks > 0 else ""
        if active_lang == "ka":
            lines.append(f"🚀 <b>TalentFlow ვაკანსიები ({date_lbl})</b> — <b>{total_new}</b> ახალი{badge}")
        else:
            lines.append(f"🚀 <b>TalentFlow Daily Jobs ({date_lbl})</b> — <b>{total_new}</b> Fresh{badge}")

        for grp in groups:
            lines.append(f"\n📌 <b>{escape_telegram_html(grp['search_name'])}</b>")
            for m in grp["matches"]:
                title = escape_telegram_html(m.get("title"))
                comp = escape_telegram_html(m.get("company"))
                meta_parts = [m.get("portal"), m.get("work_mode_and_location"), m.get("freshness_label")]
                if m.get("deadline_text"):
                    meta_parts.append(f"{'ვადა' if active_lang == 'ka' else 'Due'}: {m['deadline_text']}")
                if m.get("salary_display"):
                    meta_parts.append(m["salary_display"])
                meta_str = escape_telegram_html(" · ".join(str(p) for p in meta_parts if p))
                star = "⭐ " if float(m.get("score") or 0) >= 80.0 else "• "
                match_sk = escape_telegram_html(", ".join((m.get("matched_skills") or [])[:4]) or ("პროფილის თანხვედრა" if active_lang == "ka" else "Profile fit"))
                miss_sk = escape_telegram_html(", ".join((m.get("missing_skills") or [])[:4]) or ("არ გამოვლენილა" if active_lang == "ka" else "None"))
                tip = escape_telegram_html(m.get("action_tip") or "")
                apply_url = escape_telegram_html(m.get("url") or "")
                tailor_url = escape_telegram_html(m.get("tailor_url") or "")
                breakdown = escape_telegram_html(
                    f"Skills {m.get('skills_ratio', '')} · {m.get('experience_fit', '')} · {m.get('language_fit', '')}"
                )
                lbl_match = "თანხვედრა" if active_lang == "ka" else "Match"
                lbl_gap = "ხარვეზი" if active_lang == "ka" else "Gap"
                lbl_matched = "დაემთხვა" if active_lang == "ka" else "Matched"
                lbl_missing = "აკლია" if active_lang == "ka" else "Missing"
                lbl_tip = "რჩევა" if active_lang == "ka" else "Tip"
                lbl_apply = "განაცხადი" if active_lang == "ka" else "Apply"
                lbl_tailor = "CV-ს მორგება" if active_lang == "ka" else "Tailor CV"
                lines.append(
                    f"{star}<b>{title}</b> @ <b>{comp}</b>\n"
                    f"  <i>{meta_str}</i>\n"
                    f"  📊 <b>{lbl_match}: {m['score']}% | {lbl_gap}: {m['mismatch_pct']}%</b> ({breakdown})\n"
                    f"  ✅ {lbl_matched}: {match_sk} | ⚠️ {lbl_missing}: {miss_sk}\n"
                    f"  💡 {lbl_tip}: {tip}\n"
                    f"  🔗 <a href=\"{apply_url}\">{lbl_apply}</a> · <a href=\"{tailor_url}\">{lbl_tailor}</a>"
                )

    if reminders:
        y_date = escape_telegram_html(reminders[0].get("sent_date") or "")
        hdr_y = (
            f"\n🕒 <b>გუშინდელი შეხსენება ({y_date})</b>:"
            if active_lang == "ka"
            else f"\n🕒 <b>Yesterday-Only Reminder ({y_date})</b>:"
        )
        lines.append(hdr_y)
        for r in reminders[:5]:
            r_url = escape_telegram_html(r.get("url") or "")
            r_title = escape_telegram_html(r.get("title"))
            r_comp = escape_telegram_html(r.get("company"))
            lines.append(
                f"• <a href=\"{r_url}\">{r_title}</a> @ {r_comp} — {r['score']}% / {r['mismatch_pct']}%"
            )

    return "\n".join(lines)


def format_digest_email_html(digest: Dict[str, Any], lang: Optional[str] = None) -> str:
    """Renders a clean, mobile-friendly inline-CSS HTML email digest in EN or KA."""
    active_lang = "ka" if str(lang or digest.get("language") or "en").lower().startswith("ka") else "en"
    e = lambda v: _html.escape(str(v or ""), quote=True)  # noqa: E731
    date_lbl = e(digest.get("digest_date") or get_local_digest_date())
    total_new = int(digest.get("total_matches") or 0)
    top_picks = int(digest.get("top_picks_count") or 0)
    avg_fit = digest.get("avg_fit_pct", 0.0)
    groups = digest.get("groups") or []
    reminders = digest.get("yesterday_reminders") or []

    title_hdr = f"TalentFlow ყოველდღიური ვაკანსიები ({date_lbl})" if active_lang == "ka" else f"TalentFlow Daily Job Digest ({date_lbl})"
    cards_html: List[str] = []
    for grp in groups:
        cards_html.append(
            f"<h3 style='margin:20px 0 10px;color:#0f172a;font-size:15px;border-bottom:2px solid #e2e8f0;padding-bottom:4px;'>{e(grp['search_name'])}</h3>"
        )
        for m in grp["matches"]:
            score = float(m.get("score") or 0)
            gap = float(m.get("mismatch_pct") or 0)
            pill_bg = "#059669" if score >= 80 else ("#0284c7" if score >= 65 else "#d97706")
            meta_txt = " · ".join(str(x) for x in (m.get("portal"), m.get("work_mode_and_location"), m.get("freshness_label"), m.get("salary_display")) if x)
            dl_html = f" &middot; <strong>{'ვადა' if active_lang == 'ka' else 'Deadline'}:</strong> {e(m['deadline_text'])}" if m.get("deadline_text") else ""
            matched_str = ", ".join((m.get("matched_skills") or [])[:5]) or ("პროფილის თანხვედრა" if active_lang == "ka" else "Profile fit")
            missing_str = ", ".join((m.get("missing_skills") or [])[:5]) or ("არ გამოვლენილა" if active_lang == "ka" else "None")
            cards_html.append(
                "<div style='border:1px solid #cbd5e1;border-radius:10px;padding:14px;margin-bottom:12px;background:#ffffff;'>"
                f"<div style='font-size:15px;font-weight:700;color:#0f172a;'>{e(m['title'])} <span style='color:#059669;'>@ {e(m['company'])}</span></div>"
                f"<div style='font-size:12px;color:#475569;margin:4px 0 8px;'>{e(meta_txt)}{dl_html}</div>"
                "<div style='margin-bottom:8px;'>"
                f"<span style='display:inline-block;background:{pill_bg};color:#ffffff;font-size:12px;font-weight:700;padding:3px 9px;border-radius:999px;margin-right:6px;'>Match {score}%</span>"
                f"<span style='display:inline-block;background:#fef3c7;color:#92400e;font-size:12px;font-weight:700;padding:3px 9px;border-radius:999px;'>Gap {gap}%</span>"
                f"<span style='font-size:12px;color:#334155;margin-left:8px;'>{e(m.get('skills_ratio', ''))} &middot; {e(m.get('experience_fit', ''))} &middot; {e(m.get('language_fit', ''))}</span>"
                "</div>"
                f"<div style='font-size:12px;color:#1e293b;margin:4px 0;'><strong>{'დაემთხვა' if active_lang == 'ka' else 'Matched'}:</strong> {e(matched_str)}</div>"
                f"<div style='font-size:12px;color:#9a3412;margin:4px 0;'><strong>{'აკლია' if active_lang == 'ka' else 'Missing / Gaps'}:</strong> {e(missing_str)}</div>"
                f"<div style='font-size:12px;color:#0369a1;margin:6px 0 10px;'><em>{e(m.get('action_tip', ''))}</em></div>"
                f"<a href='{e(m['url'])}' style='display:inline-block;background:#059669;color:#ffffff;text-decoration:none;font-size:12px;font-weight:700;padding:7px 14px;border-radius:6px;margin-right:8px;'>{'განაცხადი' if active_lang == 'ka' else 'Apply Now'}</a>"
                f"<a href='{e(m.get('tailor_url', m['url']))}' style='display:inline-block;background:#1e293b;color:#ffffff;text-decoration:none;font-size:12px;font-weight:700;padding:7px 14px;border-radius:6px;'>{'CV-ს მორგება' if active_lang == 'ka' else 'Tailor CV'}</a>"
                "</div>"
            )

    if not cards_html:
        empty_msg = (
            "დღეს ახალი შესაბამისი ვაკანსიები არ დამატებულა."
            if active_lang == "ka"
            else "No fresh matching vacancies were found today (previously sent roles are never repeated)."
        )
        cards_html.append(f"<p style='color:#475569;font-size:13px;'>{e(empty_msg)}</p>")

    rem_html = ""
    if reminders:
        y_date = e(reminders[0].get("sent_date") or "")
        rows_y = "".join(
            f"<tr><td style='padding:6px 8px;border-bottom:1px solid #e2e8f0;'><a href='{e(r.get('url', ''))}' style='color:#0369a1;text-decoration:none;font-weight:600;'>{e(r['title'])}</a> @ {e(r['company'])}</td>"
            f"<td style='padding:6px 8px;border-bottom:1px solid #e2e8f0;text-align:right;font-size:12px;'>{r['score']}% / {r['mismatch_pct']}%</td></tr>"
            for r in reminders[:5]
        )
        rem_hdr = f"გუშინდელი შეხსენება ({y_date})" if active_lang == "ka" else f"Yesterday-Only Reminder ({y_date})"
        rem_html = (
            f"<div style='margin-top:20px;padding:12px;background:#f8fafc;border:1px solid #e2e8f0;border-radius:8px;'>"
            f"<div style='font-size:13px;font-weight:700;color:#334155;margin-bottom:6px;'>{rem_hdr}</div>"
            f"<table style='width:100%;border-collapse:collapse;font-size:12px;'>{rows_y}</table></div>"
        )

    return (
        "<div style='font-family:Segoe UI,Arial,sans-serif;max-width:680px;margin:0 auto;padding:20px;background:#f1f5f9;'>"
        "<div style='background:#0f172a;color:#ffffff;padding:18px 20px;border-radius:12px 12px 0 0;'>"
        f"<h2 style='margin:0 0 6px;font-size:18px;'>{title_hdr}</h2>"
        f"<div style='font-size:12px;color:#cbd5e1;'>Fresh Today: <strong>{total_new}</strong> &middot; Top Matches (80%+): <strong>{top_picks}</strong> &middot; Avg Fit: <strong>{avg_fit}%</strong></div>"
        "</div>"
        f"<div style='background:#f8fafc;padding:18px;border-radius:0 0 12px 12px;border:1px solid #e2e8f0;'>{''.join(cards_html)}{rem_html}</div>"
        "</div>"
    )


def send_telegram_message(
    bot_token: str,
    chat_id: str,
    text: str,
    *,
    parse_mode: Optional[str] = "HTML",
    http_post: Optional[Callable[..., Any]] = None,
) -> Dict[str, Any]:
    """Delegates Telegram dispatch to unified TelegramService (HTML parse mode + safe chunking)."""
    return telegram_service.send_message(
        chat_id=chat_id,
        text=text,
        parse_mode=parse_mode,
        bot_token=bot_token,
        http_post=http_post,
        disable_web_page_preview=True,
    )


def _record_delivered_digest(
    user_id: int,
    digest_date: str,
    job_ids: List[int],
    channels_label: str,
) -> None:
    with Session(engine) as session:
        session.add(
            DigestDeliveryLog(
                user_id=user_id,
                job_posting_id=None,
                digest_date=digest_date,
                channels=channels_label,
            )
        )
        for jid in job_ids:
            session.add(
                DigestDeliveryLog(
                    user_id=user_id,
                    job_posting_id=jid,
                    digest_date=digest_date,
                    channels=channels_label,
                )
            )
        session.commit()


def has_daily_digest_run_today(user_id: int, digest_date: Optional[str] = None, channel: Optional[str] = None) -> bool:
    """Checks whether today's digest run has already been logged for user_id (optionally channel-scoped)."""
    init_db()
    target_date = digest_date or get_local_digest_date()
    target_ch = channel.strip().lower() if channel else None
    with Session(engine) as session:
        logs = session.exec(
            select(DigestDeliveryLog)
            .where(
                col(DigestDeliveryLog.user_id) == user_id,
                col(DigestDeliveryLog.digest_date) == target_date,
                col(DigestDeliveryLog.job_posting_id).is_(None),
            )
        ).all()
        if not target_ch:
            return len(logs) > 0
        return any(
            target_ch in [c.strip().lower() for c in (lg.channels or "").split(",") if c.strip()]
            for lg in logs
        )


def get_user_digest_status(user_id: int) -> Dict[str, Any]:
    """Returns daily 09:00 AM schedule metadata, per-user settings, and delivery history stats."""
    init_db()
    _maybe_reload_env()
    tz_name = get_digest_timezone_name()
    hour = int(os.getenv("DAILY_DIGEST_HOUR", "9") or "9")
    minute = int(os.getenv("DAILY_DIGEST_MINUTE", "0") or "0")
    enabled = (os.getenv("DAILY_DIGEST_ENABLED", "true") or "true").strip().lower() not in ("0", "false", "no", "off")
    with Session(engine) as session:
        user = session.get(User, user_id)
        logs = list(
            session.exec(
                select(DigestDeliveryLog)
                .where(col(DigestDeliveryLog.user_id) == user_id)
                .order_by(col(DigestDeliveryLog.sent_at).desc())
            ).all()
        )
    sent_jobs = len({lg.job_posting_id for lg in logs if lg.job_posting_id is not None})
    last_date = logs[0].digest_date if logs else None
    return {
        "enabled": enabled,
        "schedule_time": f"{hour:02d}:{minute:02d}",
        "timezone": tz_name,
        "last_digest_date": last_date,
        "total_unique_vacancies_sent": sent_jobs,
        "telegram_configured": bool((os.getenv("TELEGRAM_BOT_TOKEN") or "").strip()),
        "telegram_default_chat_id_set": bool((os.getenv("TELEGRAM_DEFAULT_CHAT_ID") or "").strip()),
        "user_telegram_chat_id": (user.telegram_chat_id if user else None) or "",
        "digest_min_score": float(user.digest_min_score) if user and user.digest_min_score is not None else 55.0,
        "digest_channels": (user.digest_channels if user and user.digest_channels else "in_app,email,telegram"),
        "digest_language": (user.digest_language if user and user.digest_language else "en"),
    }


def dispatch_saved_search_digest(
    user: User,
    *,
    channels: Optional[List[str]] = None,
    telegram_chat_id: Optional[str] = None,
    min_score: Optional[float] = None,
    include_all_vacancies: bool = True,
    dry_run: bool = False,
    digest_date: Optional[str] = None,
    language: Optional[str] = None,
    allow_global_telegram_fallback: bool = True,
    http_post: Optional[Callable[..., Any]] = None,
) -> Dict[str, Any]:
    """
    Collects fresh deduplicated matches, renders HTML Email + Telegram HTML (EN/KA),
    and ONLY records DigestDeliveryLog when at least one delivery channel succeeded.
    """
    if user.id is None:
        return {"status": "skipped", "reason": "no_user_id"}

    lang = "ka" if str(language or getattr(user, "digest_language", None) or getattr(user, "preferred_language", None) or "en").lower().startswith("ka") else "en"
    eff_min_score = min_score if min_score is not None else float(getattr(user, "digest_min_score", 55.0) or 55.0)
    default_channels = [c.strip().lower() for c in str(getattr(user, "digest_channels", "in_app,email,telegram") or "in_app,email,telegram").split(",") if c.strip()]
    active_channels = [c.lower() for c in (channels if channels is not None else default_channels)]
    target_channel_for_scope = active_channels[0] if len(active_channels) == 1 else None

    digest = collect_saved_search_digest(
        user.id,
        min_score_override=eff_min_score,
        include_all_vacancies=include_all_vacancies,
        digest_date=digest_date,
        language=lang,
        channel=target_channel_for_scope,
    )
    body_text = format_digest_text(digest, lang=lang)
    email_html = format_digest_email_html(digest, lang=lang)
    telegram_html = format_digest_telegram_html(digest, lang=lang)

    delivery: Dict[str, Any] = {}
    date_lbl = digest["digest_date"]
    total_new = int(digest["total_matches"])
    if lang == "ka":
        subject = (
            f"TalentFlow ყოველდღიური ვაკანსიები ({date_lbl}): {total_new} ახალი ვაკანსია"
            if total_new > 0
            else f"TalentFlow ყოველდღიური ვაკანსიები ({date_lbl}): დღეს ახალი ვაკანსია არ არის"
        )
    else:
        subject = (
            f"TalentFlow Daily Job Digest ({date_lbl}): {total_new} Fresh Vacancy(ies)"
            if total_new > 0
            else f"TalentFlow Daily Job Digest ({date_lbl}): No New Vacancies Today"
        )

    if "in_app" in active_channels:
        if dry_run:
            delivery["in_app"] = {"sent": False, "dry_run": True}
        else:
            with Session(engine) as session:
                session.add(
                    Notification(
                        user_id=user.id,
                        title=subject[:180],
                        message=body_text[:450],
                        is_read=False,
                    )
                )
                session.commit()
            delivery["in_app"] = {"sent": True}

    if "email" in active_channels:
        if dry_run:
            delivery["email"] = {"sent": False, "dry_run": True}
        else:
            res = gmail_service.dispatch_email(
                user=user,
                recipient_email=user.email,
                subject=subject,
                body_text=body_text,
                html_body=email_html,
                mode="send",
            )
            delivery["email"] = {
                "sent": res.get("status") == "success",
                "mode": res.get("channel") or res.get("action") or res.get("mode"),
            }

    if "telegram" in active_channels:
        _maybe_reload_env()
        bot_token = (os.getenv("TELEGRAM_BOT_TOKEN") or "").strip()
        fallback_chat = (os.getenv("TELEGRAM_DEFAULT_CHAT_ID") or "").strip() if allow_global_telegram_fallback else ""
        chat_id = (telegram_chat_id or getattr(user, "telegram_chat_id", None) or fallback_chat).strip()
        if dry_run:
            delivery["telegram"] = {"sent": False, "dry_run": True, "configured": bool(bot_token and chat_id)}
        else:
            delivery["telegram"] = send_telegram_message(
                bot_token,
                chat_id,
                telegram_html,
                parse_mode="HTML",
                http_post=http_post,
            )

    any_delivered = any(bool(ch.get("sent")) for ch in delivery.values() if isinstance(ch, dict))
    if not dry_run and any_delivered:
        succeeded_channels = [k for k, v in delivery.items() if isinstance(v, dict) and v.get("sent")]
        _record_delivered_digest(
            user_id=user.id,
            digest_date=date_lbl,
            job_ids=list(digest.get("new_job_ids") or []),
            channels_label=",".join(succeeded_channels),
        )

    return {
        "status": (
            "preview"
            if dry_run
            else ("failed" if not any_delivered else ("dispatched" if total_new > 0 else "dispatched_empty_notice"))
        ),
        "digest": digest,
        "preview_text": body_text,
        "preview_telegram_html": telegram_html,
        "preview_email_html": email_html,
        "delivery": delivery,
    }
