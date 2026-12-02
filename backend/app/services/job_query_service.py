import math
import re
from datetime import timedelta
from typing import Any, Dict, List, Optional, Tuple
from fastapi import Query
from sqlalchemy import String, case, cast, func
from sqlmodel import Session, and_, col, or_, select

from ..db.database import engine, init_db
from ..db.models import ApplicationRecord, ApplicationTracker, JobPosting, SavedJob, User, UserJobMatch, utc_now
from ..db.profile_repository import ground_truth_store
from .company_validator import MAX_ACTIVE_JOB_AGE_DAYS, company_validator
from .link_validator import is_vacancy_deadline_expired
from .matcher_service import matcher_service, skills_match_token
from .matching.gates import build_vacancy_gaps, run_gate_pipeline
from .salary_service import salary_service
from .scrapers.base_scraper import classify_georgia_b2b_suitability, sanitize_company_name
from .scrapers.scraper_orchestrator import scraper_orchestrator
from .url_dedup import cluster_cross_portal_jobs

_DJINNI_FIRE_RE = re.compile(r"🔥\s*|\s*⚡\s*")
_DJINNI_RESPONDS_RE = re.compile(r"\bResponds\s+to\s+\d+%.*$", re.I)
_DJINNI_SALARY_TAIL_RE = re.compile(r"\s+(?:to|up\s+to|from)?\s*[\$€£]\s*\d[\d,]*(?:\s*-\s*[\$€£]?\d[\d,]*)?.*$", re.I)
_WHITESPACE_RE = re.compile(r"\s+")
_EMAIL_IN_TEXT_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_LEGAL_SUFFIX_RE = re.compile(r"\b(?:ltd|llc|jsc|inc|corp|gmbh|შპს|სს)\b", re.I)
_JOBS_GE_ID_RE = re.compile(r"jobs\.ge/(?:ge|en)/?\?.*?\bid=(\d+)", re.I)
_IGNORED_EMAIL_DOMAINS = ("jobs.ge", "hr.ge", "headhunter.ge", "hr.gov.ge", "example.com", "sentry.io")

INDUSTRY_KEYWORDS: Dict[str, List[str]] = {
    "software_it": ["software", "qa", "developer", "engineer", "devops", "python", "java", "react", "frontend", "backend", "it ", "ტესტ", "პროგრამ"],
    "finance_banking": ["finance", "bank", "accountant", "audit", "ifrs", "credit", "treasury", "ფინანს", "ბანკ", "ბუღალტ", "აუდიტ"],
    "economics_analytics": ["econom", "business analyst", "data analyst", "bi ", "sql", "analytics", "ეკონომ", "ანალიტიკ"],
    "operations_admin": ["operations", "office manager", "administrator", "coordinator", "project manager", "ოპერაცი", "ადმინისტრ"],
    "marketing_sales": ["marketing", "sales", "seo", "smm", "account manager", "business development", "მარკეტინგ", "გაყიდვ"],
    "human_resources": ["hr", "human resource", "recruiter", "talent acquisition", "people operations", "რეკრუტ"],
    "customer_support": ["customer support", "customer service", "helpdesk", "client care", "call center", "მომხმარებ"],
    "logistics_supply": ["logistics", "supply chain", "procurement", "warehouse", "freight", "ლოგისტიკ", "შესყიდვ"],
    "legal_compliance": ["legal", "lawyer", "compliance", "aml", "kyc", "counsel", "იურისტ", "კომპლაენს"],
    "healthcare_education": ["medical", "clinic", "hospital", "nurse", "doctor", "teacher", "lecturer", "სამედიცინო", "კლინიკ"],
    "hospitality": ["hotel", "receptionist", "hospitality", "concierge", "tourism", "სასტუმრო", "ტურიზმ"],
    "public_sector": ["ministry", "agency", "municipality", "public", "state", "სამინისტრო", "სააგენტო", "საჯარო"],
}

EXPERIENCE_PATTERNS: Dict[str, List[str]] = {
    "intern": ["intern", "trainee", "სტაჟირ", "სტაჟიორ", "graduate", "entry"],
    "junior": ["junior", "jr.", "entry", "associate", "უმცროსი", "დამწყები", "ჯუნიორ", "0-2", "1-2", "1+ year"],
    "mid": ["mid", "middle", "mid-level", "regular", "intermediate", "საშუალო", "2-4", "2-5", "3-5", "2+ year", "3+ year"],
    "middle": ["mid", "middle", "mid-level", "regular", "intermediate", "საშუალო", "2-4", "2-5", "3-5", "2+ year", "3+ year"],
    "senior": ["senior", "sr.", "5+ year", "უფროსი"],
    "lead": ["lead", "team lead", "tech lead", "principal", "staff", "architect", "head of", "director", "vp", "chief", "manager", "ხელმძღვანელი", "დირექტორი", "ლიდი"],
}

_TITLE_LEAD_EXEC_RE = re.compile(
    r"(?:\b(?:lead|team\s+lead|tech\s+lead|principal|staff|architect|head\s+of|director|vp|vice\s+president|chief|cto|cfo|ceo|coo|ciso|engineering\s+manager|qa\s+manager|product\s+director)\b|ხელმძღვანელი|დირექტორი|ლიდი)",
    re.I,
)
_TITLE_SENIOR_RE = re.compile(
    r"(?:\b(?:senior|sr\.?|lead|team\s+lead|tech\s+lead|principal|staff|architect|head\s+of|director|vp|chief)\b|უფროსი|ხელმძღვანელი|დირექტორი|ლიდი)",
    re.I,
)
_TITLE_INTERN_RE = re.compile(
    r"(?:\b(?:intern|internship|trainee|apprentice|graduate\s+program)\b|სტაჟირ|სტაჟიორ)",
    re.I,
)
_TITLE_JUNIOR_RE = re.compile(
    r"(?:\b(?:junior|jr\.?|entry[\s-]?level|associate|grad(?:uate)?)\b|უმცროსი|დამწყები|ჯუნიორ)",
    re.I,
)
_TITLE_MIDDLE_RE = re.compile(
    r"(?:\b(?:middle|mid[\s-]?level|mid|regular|intermediate|specialist)\b|საშუალო|მიდლ)",
    re.I,
)
_JD_JUNIOR_YRS_RE = re.compile(r"\b(?:0\s*[-–]\s*[12]|1\s*[-–]\s*2|up\s+to\s+2|1\+?)\s*(?:years?|yrs?|წელი|წლიანი)\b", re.I)
_JD_MIDDLE_YRS_RE = re.compile(r"\b(?:2\s*[-–]\s*[45]|3\s*[-–]\s*5|[234]\+?)\s*(?:years?|yrs?|წელი|წლიანი)\b", re.I)
_JD_SENIOR_YRS_RE = re.compile(r"\b(?:[5-9]|1[0-5])\s*\+?\s*(?:years?|yrs?|წელი|წლიანი)\b", re.I)


_EXPLICIT_MIDDLE_TITLE_RE = re.compile(r"\b(?:middle|mid[\s-]?level|mid)\b|საშუალო|მიდლ", re.I)

_EXPERIENCE_TARGET_ALIASES: Dict[str, Tuple[str, ...]] = {
    "junior_mid": ("junior", "middle"),
    "junior_middle": ("junior", "middle"),
    "junior-mid": ("junior", "middle"),
    "junior-middle": ("junior", "middle"),
    "jr_mid": ("junior", "middle"),
    "mid": ("middle",),
    "middle": ("middle",),
    "mid_level": ("middle",),
    "mid-level": ("middle",),
    "regular": ("middle",),
    "intermediate": ("middle",),
    "junior": ("junior",),
    "jr": ("junior",),
    "entry": ("junior",),
    "entry_level": ("junior",),
    "entry-level": ("junior",),
    "intern": ("intern",),
    "internship": ("intern",),
    "trainee": ("intern",),
    "graduate": ("intern",),
    "senior": ("senior",),
    "sr": ("senior",),
    "lead": ("lead",),
    "lead_plus": ("lead",),
    "principal": ("lead",),
    "staff": ("lead",),
    "head": ("lead",),
    "director": ("lead",),
    "executive": ("lead",),
    "c_level": ("lead",),
    "manager": ("lead",),
    "senior_lead": ("senior", "lead"),
}


def _parse_exp_years(raw: Any) -> Optional[float]:
    if raw is None:
        return None
    try:
        return float(raw)
    except (TypeError, ValueError):
        return None


def _band_from_years_or_desc(exp_years: Optional[float], desc: str) -> str:
    if exp_years is not None:
        if exp_years <= 0.5:
            return "INTERN"
        if exp_years <= 2.0:
            return "JUNIOR"
        if exp_years < 5.0:
            return "MIDDLE"
        return "LEAD" if exp_years >= 7.0 else "SENIOR"
    if _JD_SENIOR_YRS_RE.search(desc) and not _JD_JUNIOR_YRS_RE.search(desc):
        return "SENIOR"
    if _JD_MIDDLE_YRS_RE.search(desc):
        return "MIDDLE"
    return "JUNIOR" if _JD_JUNIOR_YRS_RE.search(desc) else "MIDDLE"


def classify_experience_level_band(job_dict: Dict[str, Any]) -> str:
    """Classifies a vacancy into INTERN, JUNIOR, MIDDLE, SENIOR, or LEAD using title + structured years + JD cues."""
    title = str(job_dict.get("title") or "")
    desc = str(job_dict.get("description_raw") or "")
    emp = str(job_dict.get("employment_type") or "").upper()
    exp_years = _parse_exp_years(job_dict.get("experience_min_years"))

    if _TITLE_LEAD_EXEC_RE.search(title):
        return "LEAD"
    if _TITLE_SENIOR_RE.search(title):
        return "SENIOR"
    if emp == "INTERNSHIP" or _TITLE_INTERN_RE.search(title):
        return "INTERN"
    if _TITLE_JUNIOR_RE.search(title):
        return "JUNIOR"
    if _TITLE_MIDDLE_RE.search(title):
        if exp_years is not None and exp_years >= 5.0:
            return "SENIOR"
        if exp_years is not None and exp_years <= 1.5 and not _EXPLICIT_MIDDLE_TITLE_RE.search(title):
            return "JUNIOR"
        return "MIDDLE"
    return _band_from_years_or_desc(exp_years, desc)


def _expand_experience_targets(raw: str) -> set[str]:
    targets: set[str] = set()
    for tok in re.split(r"[,+/|]+", raw):
        clean = tok.strip()
        if clean:
            targets.update(_EXPERIENCE_TARGET_ALIASES.get(clean, (clean,)))
    return targets


def _matches_junior(title: str, desc: str, band: str, exp_years: Optional[float]) -> bool:
    if _TITLE_SENIOR_RE.search(title) or (exp_years is not None and exp_years >= 3.0):
        return False
    if band == "JUNIOR" or _TITLE_JUNIOR_RE.search(title):
        return True
    if _EXPLICIT_MIDDLE_TITLE_RE.search(title):
        return False
    if exp_years is not None and 0.0 < exp_years <= 2.5:
        return True
    return bool(_JD_JUNIOR_YRS_RE.search(desc) and not _JD_SENIOR_YRS_RE.search(desc))


def _matches_middle(title: str, desc: str, band: str, exp_years: Optional[float]) -> bool:
    if _TITLE_SENIOR_RE.search(title) or _TITLE_INTERN_RE.search(title):
        return False
    if exp_years is not None and (exp_years >= 5.0 or exp_years < 1.5):
        return False
    has_mid_title = _EXPLICIT_MIDDLE_TITLE_RE.search(title) is not None
    if _TITLE_JUNIOR_RE.search(title) and not has_mid_title:
        return False
    if band == "MIDDLE" or has_mid_title or (exp_years is not None and 1.5 <= exp_years < 5.0):
        return True
    return bool(_JD_MIDDLE_YRS_RE.search(desc) and not _JD_SENIOR_YRS_RE.search(desc))


def _matches_single_experience_target(
    target: str,
    title: str,
    desc: str,
    band: str,
    exp_years: Optional[float],
) -> bool:
    if target == "intern":
        return not _TITLE_SENIOR_RE.search(title) and (band == "INTERN" or _TITLE_INTERN_RE.search(title) is not None)
    if target == "junior":
        return _matches_junior(title, desc, band, exp_years)
    if target == "middle":
        return _matches_middle(title, desc, band, exp_years)
    if target == "senior":
        return band == "SENIOR" or (
            _TITLE_SENIOR_RE.search(title) is not None and _TITLE_LEAD_EXEC_RE.search(title) is None
        ) or (exp_years is not None and 5.0 <= exp_years < 7.0)
    if target == "lead":
        return band == "LEAD" or _TITLE_LEAD_EXEC_RE.search(title) is not None or (exp_years is not None and exp_years >= 7.0)
    return target in f"{title} {desc}".lower()


def matches_experience_level_filter(job_dict: Dict[str, Any], experience_level: Optional[str]) -> bool:
    """Accurately filters vacancies for Intern, Junior, Middle, Junior+Middle, or Senior without title/JD leaks."""
    raw = (experience_level or "").strip().lower()
    if not raw or raw == "all":
        return True
    title = str(job_dict.get("title") or "")
    desc = str(job_dict.get("description_raw") or "")
    band = str(job_dict.get("experience_level_band") or classify_experience_level_band(job_dict)).upper()
    exp_years = _parse_exp_years(job_dict.get("experience_min_years"))
    return any(
        _matches_single_experience_target(t, title, desc, band, exp_years)
        for t in _expand_experience_targets(raw)
    )


def is_excluded_ghost_or_stale_job(
    dumped: Dict[str, Any],
    *,
    max_age_days: int = MAX_ACTIVE_JOB_AGE_DAYS,
) -> bool:
    """Returns True if a vacancy is ghosted, expired, or active for more than max_age_days (default 30)."""
    if (
        dumped.get("is_expired")
        or str(dumped.get("trust_badge") or "").upper() == "GHOST_RISK"
        or dumped.get("is_ghosted")
        or dumped.get("is_stale_over_30d")
    ):
        return True
    age = dumped.get("posting_age_days")
    if age is not None:
        try:
            if int(age) > max_age_days:
                return True
        except (TypeError, ValueError):
            pass
    return is_vacancy_deadline_expired(dumped.get("deadline_text"), dumped.get("description_raw"))

EMPLOYMENT_PATTERNS: Dict[str, List[str]] = {
    "full_time": ["full-time", "full time", "სრული განაკვეთ"],
    "part_time": ["part-time", "part time", "ნახევარი განაკვეთ"],
    "contract": ["contract", "b2b", "freelance", "contractor"],
    "internship": ["intern", "internship", "სტაჟირ"],
}

B2B_PORTALS = [
    "linkedin.com", "remotive.com", "himalayas.app", "remoteok.com", "weworkremotely.com", "wellfound.com",
    "djinni.co", "dou.ua", "justjoin.it", "greenhouse.io", "lever.co",
    "ashbyhq.com", "workable.com", "smartrecruiters.com", "recruitee.com", "bamboohr.com",
]


class JobFilters:
    """FastAPI dependency encapsulating all 26 vacancy search, filter, sort, and pagination query params."""

    def __init__(
        self,
        page: int = Query(1, ge=1),
        limit: int = Query(12, ge=1, le=200),
        portal: Optional[str] = None,
        market: Optional[str] = None,
        status: Optional[str] = None,
        tier: Optional[str] = Query(None),
        min_score: Optional[float] = Query(60.0),
        include_filtered: bool = Query(False),
        include_dismissed: bool = Query(False),
        industry: Optional[str] = Query(None),
        search: Optional[str] = Query(None),
        country: Optional[str] = Query(None),
        city: Optional[str] = Query(None),
        remote_type: Optional[str] = Query(None),
        salary_min: Optional[float] = Query(None),
        language: Optional[str] = Query(None),
        technology: Optional[str] = Query(None),
        experience_level: Optional[str] = Query(None),
        employment_type: Optional[str] = Query(None),
        sort_by: str = Query("newest"),
        posted_within_days: Optional[int] = Query(None, ge=1, le=365),
        only_new: bool = Query(False),
        only_saved: bool = Query(False),
        b2b_only: bool = Query(False),
        geo_eligible_only: bool = Query(False),
    ) -> None:
        self.page = page
        self.limit = limit
        self.portal = portal
        self.market = market
        self.status = status
        self.tier = tier
        self.min_score = min_score
        self.include_filtered = include_filtered
        self.include_dismissed = include_dismissed
        self.industry = industry
        self.search = search
        self.country = country
        self.city = city
        self.remote_type = remote_type
        self.salary_min = salary_min
        self.language = language
        self.technology = technology
        self.experience_level = experience_level
        self.employment_type = employment_type
        self.sort_by = sort_by
        self.posted_within_days = posted_within_days
        self.only_new = only_new
        self.only_saved = only_saved
        self.b2b_only = b2b_only
        self.geo_eligible_only = geo_eligible_only


def _esc_like(val: str) -> str:
    return val.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _or_title_desc(patterns: List[str]) -> Any:
    return or_(
        *[
            or_(
                col(JobPosting.title).ilike(f"%{_esc_like(p)}%", escape="\\"),
                col(JobPosting.description_raw).ilike(f"%{_esc_like(p)}%", escape="\\"),
            )
            for p in patterns
        ]
    )


def _add_text_and_industry_conds(conds: List[Any], f: JobFilters) -> None:
    if f.industry and f.industry.strip().lower() not in ("all", ""):
        kws = INDUSTRY_KEYWORDS.get(f.industry.strip().lower(), [f.industry.strip().lower()])
        conds.append(
            or_(
                *[
                    or_(
                        col(JobPosting.title).ilike(f"%{_esc_like(k)}%", escape="\\"),
                        col(JobPosting.description_raw).ilike(f"%{_esc_like(k)}%", escape="\\"),
                        col(JobPosting.company).ilike(f"%{_esc_like(k)}%", escape="\\"),
                    )
                    for k in kws
                ]
            )
        )
    if f.search and f.search.strip():
        tokens = [t for t in re.split(r"[\s,;]+", f.search.strip()) if len(t) >= 2][:6] or [f.search.strip()]
        for tok in tokens:
            kw = f"%{_esc_like(tok)}%"
            conds.append(
                or_(
                    col(JobPosting.title).ilike(kw, escape="\\"),
                    col(JobPosting.company).ilike(kw, escape="\\"),
                    col(JobPosting.description_raw).ilike(kw, escape="\\"),
                    col(JobPosting.match_rationale).ilike(kw, escape="\\"),
                )
            )
    if f.technology and f.technology.strip():
        for tech_tok in [t for t in re.split(r"[,;]+", f.technology.strip()) if t.strip()][:5]:
            conds.append(_or_title_desc([tech_tok.strip()]))
    if f.language and f.language.strip().lower() not in ("all", ""):
        lkw = f"%{_esc_like(f.language.strip())}%"
        conds.append(or_(col(JobPosting.description_raw).ilike(lkw, escape="\\"), cast(col(JobPosting.language_requirements), String).ilike(lkw, escape="\\")))


def _add_location_and_scope_conds(conds: List[Any], f: JobFilters, user_id: Optional[int]) -> None:
    if f.country and f.country.strip():
        c_clean = f.country.strip()
        ckw = f"%{_esc_like(c_clean)}%"
        c_fallbacks = [col(JobPosting.market).ilike(ckw, escape="\\")]
        if c_clean.lower() in ("georgia", "ge", "sakartvelo"):
            c_fallbacks.extend([col(JobPosting.market).ilike("GE%", escape="\\"), col(JobPosting.country).ilike("%GE%", escape="\\")])
        conds.append(or_(col(JobPosting.country).ilike(ckw, escape="\\"), and_(or_(col(JobPosting.country).is_(None), col(JobPosting.country) == ""), or_(*c_fallbacks))))
    if f.city and f.city.strip():
        city_kw = f"%{_esc_like(f.city.strip())}%"
        conds.append(or_(col(JobPosting.city).ilike(city_kw, escape="\\"), and_(or_(col(JobPosting.city).is_(None), col(JobPosting.city) == ""), or_(col(JobPosting.market).ilike(city_kw, escape="\\"), col(JobPosting.description_raw).ilike(city_kw, escape="\\")))))
    if f.remote_type and f.remote_type.upper() != "ALL":
        rt_up = f.remote_type.strip().upper()
        conds.append((col(JobPosting.is_remote) == True) if rt_up == "REMOTE" else (col(JobPosting.remote_type) == rt_up))
    if f.salary_min is not None and f.salary_min > 0:
        conds.append(col(JobPosting.salary_max) >= f.salary_min)
    if f.employment_type and f.employment_type.strip().lower() not in ("all", ""):
        et_key = f.employment_type.strip().lower()
        et_col_map = {
            "full_time": "FULL_TIME",
            "part_time": "PART_TIME",
            "contract": "CONTRACT_B2B",
            "contract_b2b": "CONTRACT_B2B",
            "b2b": "CONTRACT_B2B",
            "internship": "INTERNSHIP",
        }
        et_patterns = EMPLOYMENT_PATTERNS.get(et_key, [et_key])
        if et_key in et_col_map:
            conds.append(or_(col(JobPosting.employment_type) == et_col_map[et_key], _or_title_desc(et_patterns)))
        else:
            conds.append(_or_title_desc(et_patterns))
    if f.only_saved and user_id is not None:
        conds.append(col(JobPosting.id).in_(select(SavedJob.job_posting_id).where(col(SavedJob.user_id) == user_id)))
    if f.only_new and user_id is not None:
        conds.append(col(JobPosting.id).not_in(select(ApplicationRecord.job_posting_id).where(col(ApplicationRecord.user_id) == user_id, col(ApplicationRecord.job_posting_id).is_not(None))))
    if f.b2b_only:
        conds.append(
            or_(
                col(JobPosting.portal).in_(B2B_PORTALS),
                col(JobPosting.market).in_(["GLOBAL_REMOTE", "INT_REMOTE", "EU_REMOTE"]),
                col(JobPosting.employment_type) == "CONTRACT_B2B",
            )
        )
    if not f.include_filtered:
        effective_max_days = min(f.posted_within_days, MAX_ACTIVE_JOB_AGE_DAYS) if f.posted_within_days is not None else MAX_ACTIVE_JOB_AGE_DAYS
        conds.append(func.coalesce(col(JobPosting.published_at), col(JobPosting.scraped_at)) >= utc_now() - timedelta(days=effective_max_days))
    elif f.posted_within_days is not None:
        conds.append(func.coalesce(col(JobPosting.published_at), col(JobPosting.scraped_at)) >= utc_now() - timedelta(days=f.posted_within_days))


PRE_APPLIED_TRACKER_STATUSES: Tuple[str, ...] = (
    "DISCOVERED", "SAVED", "STAGED", "AUDITED", "Discovered", "Saved",
)
POST_DISCOVERED_MATCH_STATUSES: Tuple[str, ...] = (
    "APPLIED", "SUBMITTED", "HR_SCREEN", "HR Screening",
    "INTERVIEW", "INTERVIEWING", "TECH_INTERVIEW", "Technical Interview",
    "Technical / Role Interview", "Cultural Fit / Final Round",
    "FINAL_INTERVIEW", "FINAL_ROUND", "ASSESSMENT", "Assessment", "Assessment / Case",
    "OFFER", "Offer", "REJECTED", "Rejected", "Applied", "Interviewing",
)


def _add_post_discovered_exclusion(conds: List[Any], f: JobFilters, status_col: Any, user_id: Optional[int]) -> None:
    """Hides vacancies already past Discovered (Applied, HR Screening, Interview, Offer, Rejected) with 0 extra queries."""
    if f.status and f.status.upper() not in ("ALL", "DISCOVERED", "STAGED", "AUDITED"):
        return
    conds.append(status_col.not_in(POST_DISCOVERED_MATCH_STATUSES))
    if user_id is None:
        return
    tracker_ids = select(ApplicationTracker.job_posting_id).where(
        col(ApplicationTracker.user_id) == user_id,
        col(ApplicationTracker.is_deleted) == False,
        col(ApplicationTracker.job_posting_id).is_not(None),
        col(ApplicationTracker.status).not_in(PRE_APPLIED_TRACKER_STATUSES),
    )
    tracker_urls = select(ApplicationTracker.job_url).where(
        col(ApplicationTracker.user_id) == user_id,
        col(ApplicationTracker.is_deleted) == False,
        col(ApplicationTracker.job_url).is_not(None),
        col(ApplicationTracker.job_url) != "",
        col(ApplicationTracker.status).not_in(PRE_APPLIED_TRACKER_STATUSES),
    )
    record_ids = select(ApplicationRecord.job_posting_id).where(
        col(ApplicationRecord.user_id) == user_id,
        col(ApplicationRecord.job_posting_id).is_not(None),
        col(ApplicationRecord.submission_status).not_in(PRE_APPLIED_TRACKER_STATUSES),
    )
    conds.append(col(JobPosting.id).not_in(tracker_ids))
    conds.append(col(JobPosting.id).not_in(record_ids))
    conds.append(col(JobPosting.url).not_in(tracker_urls))


def _build_base_conditions(f: JobFilters, use_user_matches: bool, score_col: Any, status_col: Any, user_id: Optional[int]) -> List[Any]:
    conds: List[Any] = [col(JobPosting.is_expired) == False]
    if use_user_matches and not f.include_dismissed:
        conds.append(col(UserJobMatch.is_ignored) == False)
    if not f.include_filtered:
        conds.append(status_col != "FILTERED_OUT")
    _add_post_discovered_exclusion(conds, f, status_col, user_id)
    if f.portal and f.portal.upper() != "ALL":
        conds.append(col(JobPosting.portal) == f.portal)
    if f.market and f.market.upper() != "ALL":
        conds.append(col(JobPosting.market) == f.market)
    if f.min_score is not None and f.min_score > 0:
        conds.append(score_col >= f.min_score)
    _add_text_and_industry_conds(conds, f)
    _add_location_and_scope_conds(conds, f, user_id)
    return conds


def _build_order_clauses(sort_by: str, score_col: Any) -> tuple[Any, Any]:
    freshness = func.coalesce(col(JobPosting.published_at), col(JobPosting.scraped_at))
    norm = (sort_by or "newest").strip().lower()
    if norm == "newest":
        return (freshness.desc(), score_col.desc())
    if norm == "deadline_soon":
        has_deadline = case(
            (and_(col(JobPosting.deadline_text).is_not(None), col(JobPosting.deadline_text) != ""), 0),
            else_=1,
        )
        return (has_deadline.asc(), func.coalesce(col(JobPosting.deadline_text), "9999-99-99").asc())
    if norm == "salary_desc":
        return (func.coalesce(col(JobPosting.salary_max), col(JobPosting.salary_min), -1).desc(), freshness.desc())
    if norm == "company_asc":
        return (col(JobPosting.company).asc(), freshness.desc())
    return (score_col.desc(), freshness.desc())


def _normalize_djinni_and_salary(dumped: Dict[str, Any]) -> None:
    if str(dumped.get("salary_currency") or "").lower() in ("gel", "ლარი", "ᲚᲐᲠᲘ", "₾"):
        dumped["salary_currency"] = "GEL"
    dumped["company"] = sanitize_company_name(dumped.get("company"), target_email=dumped.get("target_email"), fallback="Employer")
    if dumped.get("portal") == "djinni.co" and dumped.get("title"):
        raw_t = str(dumped["title"])
        clean_t = _DJINNI_SALARY_TAIL_RE.sub("", _DJINNI_RESPONDS_RE.sub("", _DJINNI_FIRE_RE.sub("", raw_t)))
        if dumped.get("company") and len(dumped["company"]) > 2 and (ci := clean_t.find(f" {dumped['company']}")) > 4:
            clean_t = clean_t[:ci]
        dumped["title"] = _WHITESPACE_RE.sub(" ", clean_t).strip() or raw_t
        if dumped.get("salary_min") is None:
            sal_ex = salary_service.extract_explicit_salary(f"{raw_t}\n{dumped.get('description_raw', '')}")
            if sal_ex:
                dumped["salary_min"], dumped["salary_max"], dumped["salary_currency"] = sal_ex
                dumped["salary_is_estimated"] = dumped["salary_estimated_by_ai"] = False
    dumped["salary_source"] = "missing" if (dumped.get("salary_min") is None and dumped.get("salary_max") is None) else ("ai_estimated" if (dumped.get("salary_is_estimated") or dumped.get("salary_estimated_by_ai")) else "verified")
    if not dumped.get("posting_date"):
        dumped["posting_date"] = dumped.get("published_at") or dumped.get("scraped_at")
    if not (dumped.get("target_email") or "").strip():
        desc_blob = f"{dumped.get('description_raw') or ''}"
        for m_em in _EMAIL_IN_TEXT_RE.findall(desc_blob):
            em_low = m_em.lower()
            if em_low.startswith("noreply@") or em_low.startswith("no-reply@"):
                continue
            if any(em_low.endswith(f"@{dom}") for dom in _IGNORED_EMAIL_DOMAINS):
                continue
            dumped["target_email"] = m_em
            dumped["delivery_channel"] = "EMAIL"
            break


def _resolve_parsed_skills(profile: Any) -> Optional[Dict[str, Any]]:
    """Extracts parsed skills directly from the already-loaded CandidateProfile (0 extra DB queries)."""
    if profile is None:
        return None
    ps = getattr(profile, "parsed_skills", None)
    if isinstance(ps, dict) and ps:
        parsed = dict(ps)
        exp = getattr(profile, "experience_years", None)
        if exp is not None:
            parsed.setdefault("experience_years", exp)
            parsed.setdefault("years_experience", exp)
            parsed.setdefault("years_of_experience", exp)
        parsed.setdefault("verified_skills", parsed.get("all_skills") or [])
        return parsed
    raw_md = getattr(profile, "raw_markdown", None) or ""
    if raw_md.strip():
        return matcher_service.parse_skills_markdown(raw_md)
    return None


def _compute_explainability(
    dumped: Dict[str, Any],
    um: Any,
    parsed_skills: Optional[Dict[str, Any]],
) -> Tuple[List[str], List[str], List[Dict[str, Any]], List[Dict[str, str]]]:
    matched = list(um.matched_skills or [])[:12] if um is not None else []
    missing = list(um.missing_skills or [])[:10] if um is not None else []
    title = str(dumped.get("title") or "")
    desc = str(dumped.get("description_raw") or "")
    if parsed_skills and not matched and not missing:
        req_skills = matcher_service.extract_job_requirements(title, desc)
        cand_skills = list(parsed_skills.get("all_skills") or parsed_skills.get("verified_skills") or [])
        cand_blob = " ".join(str(s) for s in cand_skills)
        for req in req_skills[:14]:
            if skills_match_token(req, cand_skills, cand_blob):
                if req not in matched:
                    matched.append(req)
            elif req not in missing:
                missing.append(req)
    gate_results = (
        run_gate_pipeline(
            title=title,
            description=desc,
            parsed_skills=parsed_skills,
            portal=str(dumped.get("portal") or "generic"),
            company=str(dumped.get("company") or ""),
        )
        if parsed_skills
        else []
    )
    gate_expl = [
        {
            "gate": g.gate_name,
            "passed": g.passed,
            "reason": g.reason,
            "penalty": g.penalty,
            "metadata": g.metadata or {},
        }
        for g in gate_results
    ]
    cand_years = parsed_skills.get("years_experience") if parsed_skills else None
    spoken_langs = list(parsed_skills.get("spoken_languages") or []) if parsed_skills else None
    gaps = build_vacancy_gaps(
        gate_results=gate_results,
        missing_skills=missing[:10],
        experience_min_years=dumped.get("experience_min_years"),
        candidate_years=float(cand_years) if cand_years is not None else None,
        language_requirements=list(dumped.get("language_requirements") or []),
        spoken_languages=spoken_langs,
        eligibility_note=str(dumped.get("eligibility_note") or ""),
        georgia_eligible=dumped.get("georgia_eligible"),
        match_tier=str(dumped.get("match_tier") or ""),
    )
    return matched[:12], missing[:10], gate_expl, gaps


def _serialize_job_row(
    entry: Any,
    use_user_matches: bool,
    parsed_skills: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    r, um = entry if use_user_matches else (entry, None)
    dumped = r.model_dump(mode="json")
    if um is not None:
        dumped.update({
            "suitability_score": um.suitability_score,
            "match_score": um.match_score,
            "match_tier": um.match_tier or dumped.get("match_tier"),
            "adjacent_role_tag": um.adjacent_role_tag,
            "skill_overlap_pct": um.skill_overlap_pct,
            "status": um.status,
            "match_rationale": um.match_rationale or dumped.get("match_rationale"),
        })
    _normalize_djinni_and_salary(dumped)

    loc_text = ", ".join(str(dumped.get(k) or "").strip() for k in ("city", "country", "market") if dumped.get(k))
    geo_info = classify_georgia_b2b_suitability(
        title=str(dumped.get("title") or ""),
        description=str(dumped.get("description_raw") or ""),
        location_text=loc_text,
        portal=str(dumped.get("portal") or ""),
        market=str(dumped.get("market") or ""),
        salary_currency=dumped.get("salary_currency"),
    )
    dumped.update(geo_info)
    sal_meta = salary_service.detect_salary_metadata(f"{dumped.get('title') or ''}\n{dumped.get('description_raw') or ''}", dumped.get("salary_min"), dumped.get("salary_max"))
    dumped.update({"salary_period": sal_meta["salary_period"], "salary_gross_net": sal_meta["gross_net"], "normalized_monthly_min": sal_meta["normalized_monthly_min"], "normalized_monthly_max": sal_meta["normalized_monthly_max"]})

    mb = dict(um.match_breakdown or {}) if um is not None and isinstance(um.match_breakdown, dict) else {}
    desc_len = len(str(dumped.get("description_raw") or ""))
    matched_sk, missing_sk, gate_expl, gaps = _compute_explainability(dumped, um, parsed_skills)
    dumped["is_ignored"] = bool(um.is_ignored) if um is not None else False
    dumped["dismiss_reason"] = mb.get("dismiss_reason")
    dumped["matched_skills"] = matched_sk
    dumped["missing_skills"] = missing_sk
    dumped["match_explanation"] = gate_expl
    dumped["gaps"] = gaps
    trust_info = company_validator.compute_vacancy_trust_score(dumped)
    dumped["trust_score"] = trust_info["trust_score"]
    dumped["trust_badge"] = trust_info["trust_badge"]
    dumped["is_ghosted"] = trust_info.get("is_ghosted", False)
    dumped["is_stale_over_30d"] = trust_info.get("is_stale_over_30d", False)
    dumped["ghost_job_flags"] = trust_info["ghost_job_flags"]
    dumped["posting_age_days"] = trust_info["posting_age_days"]
    dumped["verify_links"] = trust_info["verify_links"]
    dumped["experience_level_band"] = classify_experience_level_band(dumped)
    dumped["recommendation_breakdown"] = {
        "overall_relevance_score": round(float(dumped.get("suitability_score") or 0.0), 1),
        "score_disclaimer": "Heuristic profile-to-vacancy fit score (not a hiring probability).",
        "skills_match_pct": dumped.get("skill_overlap_pct"),
        "matched_skills": matched_sk,
        "missing_skills": missing_sk,
        "experience_compatibility": "Unknown experience requirement" if dumped.get("experience_min_years") is None else f"Requires ~{dumped.get('experience_min_years'):g}+ yr(s)",
        "location_compatibility": geo_info.get("contract_mode") or dumped.get("remote_type") or "UNKNOWN",
        "language_compatibility": ", ".join(dumped.get("language_requirements") or []) or "Not specified",
        "eligibility_restrictions": geo_info.get("eligibility_note") or "",
        "why_recommended": dumped.get("match_rationale") or "",
        "matching_confidence": "high" if desc_len >= 200 else ("medium" if desc_len >= 60 else "low"),
    }
    return dumped


def _maybe_rescore_first_time(session: Session, uid: int, owner: Optional[str]) -> bool:
    has_match = session.exec(select(UserJobMatch.id).where(UserJobMatch.user_id == uid).limit(1)).first()
    if has_match is None and session.exec(select(JobPosting.id).limit(1)).first() is not None:
        scraper_orchestrator.rescore_existing_jobs(owner_email=owner, user_id=uid)
        return True
    return False


def _assign_effective_display_tier(item: Dict[str, Any]) -> str:
    """Assigns a strictly mutually exclusive display tier to prevent double-counting across DIRECT, ADJACENT, and PUBLIC_INTERNSHIP."""
    portal = str(item.get("portal") or "").strip().lower()
    mt = str(item.get("match_tier") or "").strip().upper()
    emp = str(item.get("employment_type") or "").strip().upper()
    if portal == "hr.gov.ge" or mt == "PUBLIC_INTERNSHIP" or emp == "INTERNSHIP":
        eff = "PUBLIC_INTERNSHIP"
    elif mt == "ADJACENT":
        eff = "ADJACENT"
    else:
        eff = "DIRECT"
    item["_effective_display_tier"] = eff
    item["display_tier"] = eff
    item["match_tier"] = eff
    return eff


def _query_geo_eligible(
    session: Session,
    f: JobFilters,
    base_conds: List[Any],
    order_clauses: tuple[Any, Any],
    use_user_matches: bool,
    uid: Optional[int],
    owner: Optional[str],
    parsed_skills: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    join_cond = and_(col(UserJobMatch.job_posting_id) == col(JobPosting.id), col(UserJobMatch.user_id) == uid)
    stmt: Any = select(JobPosting, UserJobMatch).join(UserJobMatch, join_cond) if use_user_matches else select(JobPosting)
    if base_conds:
        stmt = stmt.where(*base_conds)
    raw_rows = session.exec(stmt.order_by(*order_clauses)).all()
    if use_user_matches and not raw_rows and not f.only_saved and uid is not None and _maybe_rescore_first_time(session, uid, owner):
        raw_rows = session.exec(stmt.order_by(*order_clauses)).all()

    effective_max_days = (
        min(f.posted_within_days, MAX_ACTIVE_JOB_AGE_DAYS)
        if f.posted_within_days is not None
        else MAX_ACTIVE_JOB_AGE_DAYS
    )
    items_geo = [
        d
        for e in raw_rows
        if (d := _serialize_job_row(e, use_user_matches, parsed_skills)).get("georgia_eligible")
        and (
            f.include_filtered
            or not is_excluded_ghost_or_stale_job(d, max_age_days=effective_max_days)
        )
        and matches_experience_level_filter(d, f.experience_level)
    ]

    deduped_active = cluster_cross_portal_jobs(items_geo)
    for it in deduped_active:
        _assign_effective_display_tier(it)

    all_cnt = len(deduped_active)
    direct_cnt = sum(1 for it in deduped_active if it["_effective_display_tier"] == "DIRECT")
    adjacent_cnt = sum(1 for it in deduped_active if it["_effective_display_tier"] == "ADJACENT")
    public_intern_cnt = sum(1 for it in deduped_active if it["_effective_display_tier"] == "PUBLIC_INTERNSHIP")
    staged_cnt = sum(1 for it in deduped_active if it.get("status") == "STAGED")
    audited_cnt = sum(1 for it in deduped_active if it.get("status") == "AUDITED")

    tier_counts = {
        "ALL": all_cnt,
        "DIRECT": direct_cnt,
        "ADJACENT": adjacent_cnt,
        "PUBLIC_INTERNSHIP": public_intern_cnt,
    }
    status_counts = {
        "ALL": all_cnt,
        "STAGED": staged_cnt,
        "AUDITED": audited_cnt,
    }

    t_low = (f.tier or "").strip().lower()
    filtered = [
        it for it in deduped_active
        if (not f.status or f.status.upper() == "ALL" or it.get("status") == f.status)
        and (
            not t_low or t_low == "all"
            or (t_low == "direct" and it["_effective_display_tier"] == "DIRECT")
            or (t_low == "adjacent" and it["_effective_display_tier"] == "ADJACENT")
            or (t_low in ("internship", "public_internship") and it["_effective_display_tier"] == "PUBLIC_INTERNSHIP")
        )
    ]
    total = len(filtered)
    offset = (f.page - 1) * f.limit
    return {
        "items": filtered[offset : offset + f.limit],
        "total": total,
        "page": f.page,
        "limit": f.limit,
        "total_pages": max(1, math.ceil(total / f.limit)),
        "requires_profile": False,
        "tier_counts": tier_counts,
        "status_counts": status_counts,
    }


def _serialize_and_filter_rows(
    raw_rows: List[Any],
    filters: JobFilters,
    use_um: bool,
    parsed_skills: Optional[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    effective_max_days = (
        min(filters.posted_within_days, MAX_ACTIVE_JOB_AGE_DAYS)
        if filters.posted_within_days is not None
        else MAX_ACTIVE_JOB_AGE_DAYS
    )
    active_list: List[Dict[str, Any]] = []
    for e in raw_rows:
        d = _serialize_job_row(e, use_um, parsed_skills)
        if filters.include_filtered:
            if is_vacancy_deadline_expired(d.get("deadline_text"), d.get("description_raw")):
                continue
        elif is_excluded_ghost_or_stale_job(d, max_age_days=effective_max_days):
            continue
        if matches_experience_level_filter(d, filters.experience_level):
            active_list.append(d)
    return active_list


def query_jobs_paginated(filters: JobFilters, current_user: User, is_profile_ready_fn: Any) -> Dict[str, Any]:
    """
    Executes user-scoped paginated job discovery with single-pipeline architecture:
    filters expired deadlines, clusters cross-portal duplicates once across full active set,
    assigns mutually exclusive display tiers, and computes reconciliated counts.
    """
    init_db()
    owner = current_user.email if current_user.email != "guest@talentflow.local" else None
    uid = current_user.id if owner else None
    profile = ground_truth_store.get_profile_record(owner_email=owner, user_id=current_user.id)

    with Session(engine) as session:
        if not is_profile_ready_fn(profile, current_user.email):
            return {
                "items": [],
                "total": 0,
                "page": filters.page,
                "limit": filters.limit,
                "total_pages": 1,
                "requires_profile": True,
                "tier_counts": {"ALL": 0, "DIRECT": 0, "ADJACENT": 0, "PUBLIC_INTERNSHIP": 0},
                "status_counts": {"ALL": 0, "STAGED": 0, "AUDITED": 0},
            }

        use_um = uid is not None
        score_col: Any = col(UserJobMatch.suitability_score) if use_um else col(JobPosting.suitability_score)
        status_col: Any = col(UserJobMatch.status) if use_um else col(JobPosting.status)
        join_cond = and_(col(UserJobMatch.job_posting_id) == col(JobPosting.id), col(UserJobMatch.user_id) == uid)

        parsed_skills = _resolve_parsed_skills(profile)
        base_conds = _build_base_conditions(filters, use_um, score_col, status_col, current_user.id)
        order_clauses = _build_order_clauses(filters.sort_by, score_col)
        if filters.geo_eligible_only:
            return _query_geo_eligible(session, filters, base_conds, order_clauses, use_um, uid, owner, parsed_skills)

        # Unified Single Pipeline: Fetch candidate active jobs once
        stmt: Any = select(JobPosting, UserJobMatch).join(UserJobMatch, join_cond) if use_um else select(JobPosting)
        if base_conds:
            stmt = stmt.where(*base_conds)

        raw_rows = session.exec(stmt.order_by(*order_clauses)).all()
        if use_um and not raw_rows and not filters.only_saved and uid is not None and _maybe_rescore_first_time(session, uid, owner):
            raw_rows = session.exec(stmt.order_by(*order_clauses)).all()

        # Step 1: Exclude ghosted, >30-day stale, or expired vacancies and apply accurate experience_level filter
        active_list = _serialize_and_filter_rows(raw_rows, filters, use_um, parsed_skills)

        # Step 2: Deduplicate across portals once on full candidate active set
        deduped_active = cluster_cross_portal_jobs(active_list)

        # Step 3: Assign strictly mutually exclusive effective display tier
        for it in deduped_active:
            _assign_effective_display_tier(it)

        # Step 4: Compute guaranteed reconciliated counts
        all_cnt = len(deduped_active)
        direct_cnt = sum(1 for it in deduped_active if it["_effective_display_tier"] == "DIRECT")
        adjacent_cnt = sum(1 for it in deduped_active if it["_effective_display_tier"] == "ADJACENT")
        public_intern_cnt = sum(1 for it in deduped_active if it["_effective_display_tier"] == "PUBLIC_INTERNSHIP")
        staged_cnt = sum(1 for it in deduped_active if it.get("status") == "STAGED")
        audited_cnt = sum(1 for it in deduped_active if it.get("status") == "AUDITED")

        tier_counts = {
            "ALL": all_cnt,
            "DIRECT": direct_cnt,
            "ADJACENT": adjacent_cnt,
            "PUBLIC_INTERNSHIP": public_intern_cnt,
        }
        status_counts = {
            "ALL": all_cnt,
            "STAGED": staged_cnt,
            "AUDITED": audited_cnt,
        }

        # Step 5: Filter by tab status or tier if selected
        filtered_items = deduped_active
        if filters.status and filters.status.upper() != "ALL":
            filtered_items = [it for it in filtered_items if it.get("status") == filters.status]

        t_low = (filters.tier or "").strip().lower()
        if t_low and t_low != "all":
            if t_low == "direct":
                filtered_items = [it for it in filtered_items if it["_effective_display_tier"] == "DIRECT"]
            elif t_low == "adjacent":
                filtered_items = [it for it in filtered_items if it["_effective_display_tier"] == "ADJACENT"]
            elif t_low in ("internship", "public_internship"):
                filtered_items = [it for it in filtered_items if it["_effective_display_tier"] == "PUBLIC_INTERNSHIP"]

        total = len(filtered_items)
        offset = (filters.page - 1) * filters.limit
        paginated_items = filtered_items[offset : offset + filters.limit]

        return {
            "items": paginated_items,
            "total": total,
            "page": filters.page,
            "limit": filters.limit,
            "total_pages": max(1, math.ceil(total / filters.limit)),
            "requires_profile": False,
            "tier_counts": tier_counts,
            "status_counts": status_counts,
        }
