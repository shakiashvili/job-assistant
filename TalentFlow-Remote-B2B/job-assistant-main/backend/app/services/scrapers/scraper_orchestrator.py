import asyncio
from datetime import timedelta, UTC
import hashlib
import json
import logging
import os
import re
import time
from typing import Dict, Any, List, Optional, Tuple
from sqlalchemy import inspect as sa_inspect
from sqlmodel import Session, select
from ...db.database import engine, init_db
from ...db.models import (
    JobPosting,
    User,
    UserJobMatch,
    SavedSearch,
    Notification,
    utc_now,
)
from ...db.profile_repository import ground_truth_store
from ..salary_service import salary_service
from ..feedback_learning_service import compute_learning_adjustment, load_user_learning_signals
from ..matcher_service import matcher_service
from ..ai_vacancy_matcher import ai_vacancy_matcher
from ..profile_service import normalize_profile_experience_bounds, profile_service
from ..link_validator import is_vacancy_deadline_expired, parse_vacancy_deadline, parse_vacancy_published_date
from .base_scraper import infer_employment_type, infer_remote_type, sanitize_company_name
from .jobs_ge_scraper import jobs_ge_scraper
from .hr_ge_scraper import hr_ge_scraper
from .hr_gov_scraper import hr_gov_scraper
from .dou_scraper import dou_scraper
from .djinni_scraper import djinni_scraper
from .justjoin_scraper import justjoin_scraper
from .headhunter_scraper import headhunter_scraper
from .studentjob_ge_scraper import studentjob_ge_scraper
from .ss_jobs_scraper import ss_jobs_scraper
from .myjobs_ge_scraper import myjobs_ge_scraper
from .georgian_direct_careers_scraper import georgian_direct_careers_scraper
from .ats_board_scraper import (
    ashby_scraper,
    bamboohr_scraper,
    greenhouse_scraper,
    lever_scraper,
    recruitee_scraper,
    smartrecruiters_scraper,
    workable_scraper,
)
from .remote_b2b_scrapers import (
    himalayas_scraper,
    remoteok_scraper,
    remotive_scraper,
    wellfound_scraper,
    weworkremotely_scraper,
)
from .linkedin_scraper import linkedin_scraper
from ..url_dedup import canonical_company_title_key, normalize_job_url

logger = logging.getLogger(__name__)

_TRACKING_PARAM_PREFIXES = ("utm_", "ref", "fbclid", "gclid", "trk", "source", "gh_src")
_NON_ALNUM_RE = re.compile(r"[^\w\u10A0-\u10FF]+", re.UNICODE)
MATCHER_ALGO_VERSION = "v3"


def compute_profile_fingerprint(parsed_skills: Optional[Dict[str, Any]]) -> str:
    """Deterministic fingerprint of candidate matching inputs so per-user cache invalidates on any profile edit."""
    ps = parsed_skills or {}
    payload = {
        "skills": sorted(str(s).strip().lower() for s in (ps.get("all_skills") or []) if str(s).strip()),
        "industry": str(ps.get("target_industry") or "").strip().lower(),
        "role": str(ps.get("primary_role") or ps.get("headline") or "").strip().lower(),
        "exp": ps.get("years_of_experience"),
        "max_yrs": ps.get("max_allowed_years"),
        "langs": sorted(str(l).strip().lower() for l in (ps.get("spoken_languages") or []) if str(l).strip()),
        "edu_cnt": len(ps.get("education") or []),
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]


def canonical_title_company(title: str, company: str) -> Optional[Tuple[str, str]]:
    ct = canonical_company_title_key(company, title)
    return (ct[1], ct[0]) if ct else None


class ScraperOrchestrator:
    """
    Universal Domain-Agnostic Multi-Portal Scraper Orchestrator:
    1. Builds primary, adjacent, public-sector, and remote B2B queries dynamically from CandidateProfile.
    2. Dispatches configured scrapers via SCRAPER_MAP with per-portal health & timing telemetry.
    3. Deduplicates across normalized URL, (portal, external_id), and canonical (title, company).
    4. Commits all JobPosting and UserJobMatch upserts in a single database transaction.
    """

    SCRAPER_MAP = {
        "jobs.ge": jobs_ge_scraper,
        "hr.ge": hr_ge_scraper,
        "hr.gov.ge": hr_gov_scraper,
        "headhunter.ge": headhunter_scraper,
        "studentjob.ge": studentjob_ge_scraper,
        "jobs.ss.ge": ss_jobs_scraper,
        "myjobs.ge": myjobs_ge_scraper,
        "ge_direct_careers": georgian_direct_careers_scraper,
        "remotive.com": remotive_scraper,
        "himalayas.app": himalayas_scraper,
        "remoteok.com": remoteok_scraper,
        "weworkremotely.com": weworkremotely_scraper,
        "wellfound.com": wellfound_scraper,
        "dou.ua": dou_scraper,
        "djinni.co": djinni_scraper,
        "justjoin.it": justjoin_scraper,
        "greenhouse.io": greenhouse_scraper,
        "lever.co": lever_scraper,
        "ashbyhq.com": ashby_scraper,
        "workable.com": workable_scraper,
        "smartrecruiters.com": smartrecruiters_scraper,
        "recruitee.com": recruitee_scraper,
        "bamboohr.com": bamboohr_scraper,
        "linkedin.com": linkedin_scraper,
    }

    PORTAL_ALIASES = {
        "greenhouse": "greenhouse.io",
        "lever": "lever.co",
        "ashby": "ashbyhq.com",
        "workable": "workable.com",
        "smartrecruiters": "smartrecruiters.com",
        "recruitee": "recruitee.com",
        "bamboohr": "bamboohr.com",
        "ss.ge": "jobs.ss.ge",
        "weworkremotely": "weworkremotely.com",
        "wellfound": "wellfound.com",
        "otta": "wellfound.com",
        "linkedin": "linkedin.com",
    }

    DEFAULT_PORTALS = [
        "jobs.ge",
        "hr.ge",
        "hr.gov.ge",
        "headhunter.ge",
        "studentjob.ge",
        "jobs.ss.ge",
        "myjobs.ge",
        "ge_direct_careers",
        "linkedin.com",
        "remotive.com",
        "himalayas.app",
        "remoteok.com",
        "weworkremotely.com",
        "wellfound.com",
        "dou.ua",
        "djinni.co",
        "justjoin.it",
        "greenhouse.io",
        "lever.co",
        "ashbyhq.com",
        "workable.com",
        "smartrecruiters.com",
        "recruitee.com",
        "bamboohr.com",
    ]

    def __init__(self) -> None:
        self._source_health: Dict[str, Dict[str, Any]] = {}

    def get_source_health(self) -> List[Dict[str, Any]]:
        """Returns per-portal health and latest scrape telemetry for all known sources."""
        items: List[Dict[str, Any]] = []
        for portal in self.SCRAPER_MAP:
            entry = self._source_health.get(portal)
            if entry:
                items.append(dict(entry))
            else:
                items.append({
                    "portal": portal,
                    "status": "idle",
                    "last_run_at": None,
                    "last_count": 0,
                    "last_latency_ms": 0,
                    "last_error": None,
                    "consecutive_failures": 0,
                    "consecutive_zero_runs": 0,
                    "zero_run_alert": False,
                })
        return items

    def _record_source_health(
        self,
        portal: str,
        status: str,
        count: int,
        latency_ms: int,
        error: Optional[str] = None,
    ) -> None:
        prev = self._source_health.get(portal) or {}
        failures = 0 if status in ("ok", "disabled") else int(prev.get("consecutive_failures", 0)) + 1
        zero_runs = int(prev.get("consecutive_zero_runs", 0)) + 1 if count == 0 else 0
        self._source_health[portal] = {
            "portal": portal,
            "status": status,
            "last_run_at": utc_now().isoformat(),
            "last_count": count,
            "last_latency_ms": latency_ms,
            "last_error": error,
            "consecutive_failures": failures,
            "consecutive_zero_runs": zero_runs,
            "zero_run_alert": zero_runs >= 3,
        }

    def _build_portal_coro(
        self,
        portal: str,
        search_cfg: Dict[str, Any],
        combined_kw: List[str],
        cand_langs: List[str],
        max_allowed_years: float,
    ):
        canonical = self.PORTAL_ALIASES.get(portal, portal)
        scraper = self.SCRAPER_MAP.get(canonical)
        if not scraper:
            return None, canonical

        if canonical == "jobs.ge":
            return scraper.scrape(allow_network=True, search_urls=search_cfg.get("jobs_ge_urls"), domain_keywords=combined_kw), canonical
        if canonical == "hr.ge":
            return scraper.scrape(allow_network=True, search_urls=search_cfg.get("hr_ge_urls"), domain_keywords=combined_kw), canonical
        if canonical == "hr.gov.ge":
            return scraper.scrape(allow_network=True, queries=search_cfg.get("hr_gov_queries"), domain_keywords=combined_kw), canonical
        if canonical == "headhunter.ge":
            hh_urls = search_cfg.get("headhunter_urls") or ([search_cfg["headhunter_url"]] if search_cfg.get("headhunter_url") else [])
            return (scraper.scrape(allow_network=True, search_urls=hh_urls, domain_keywords=combined_kw, candidate_languages=cand_langs) if hh_urls else None), canonical
        if canonical == "dou.ua":
            url = search_cfg.get("dou_url")
            return (scraper.scrape(allow_network=True, search_url=url, candidate_languages=cand_langs) if url else None), canonical
        if canonical == "djinni.co":
            url = search_cfg.get("djinni_exp_url") or search_cfg.get("djinni_url")
            return (scraper.scrape(allow_network=True, search_url=url, candidate_languages=cand_langs) if url else None), canonical
        if canonical == "justjoin.it":
            url = search_cfg.get("justjoin_url")
            return (scraper.scrape(allow_network=True, search_url=url, candidate_languages=cand_langs) if url else None), canonical
        if canonical == "linkedin.com":
            if os.getenv("ENABLE_LINKEDIN_PUBLIC_SCRAPE", "false").strip().lower() not in {"1", "true", "yes", "on"}:
                self._record_source_health(canonical, "disabled", 0, 0)
                return None, canonical
            li_queries = search_cfg.get("linkedin_boolean_queries") or []
            li_urls = search_cfg.get("linkedin_urls") or []
            return (
                scraper.scrape(
                    allow_network=True,
                    search_urls=li_urls,
                    linkedin_queries=li_queries,
                    domain_keywords=combined_kw,
                    candidate_languages=cand_langs,
                    max_allowed_years=max_allowed_years,
                )
                if (li_queries or li_urls)
                else None
            ), canonical
        # Greenhouse, Lever, Remotive, Himalayas, RemoteOK share a unified signature
        return scraper.scrape(allow_network=True, domain_keywords=combined_kw, candidate_languages=cand_langs), canonical

    async def run_scrapers(
        self,
        portals: Optional[List[str]] = None,
        allow_network: bool = True,
        owner_email: Optional[str] = None,
        user_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        init_db()
        target_portals = portals or self.DEFAULT_PORTALS

        if not allow_network:
            return self.ingest_scraped_jobs([], owner_email=owner_email, user_id=user_id)

        profile = ground_truth_store.get_profile_record(owner_email=owner_email, user_id=user_id)
        parsed_skills = dict(profile.parsed_skills) if (profile and isinstance(profile.parsed_skills, dict)) else {}
        is_qa_placeholder_draft = bool(
            profile
            and str(parsed_skills.get("profile_status") or "").strip().lower() == "draft"
            and not bool(parsed_skills.get("user_uploaded", False))
            and (
                str(profile.email or "").strip().lower() == "qa.candidate@example.com"
                or "sample qa" in str(profile.full_name or "").strip().lower()
                or "sample qa automation" in str(profile.raw_markdown or "").strip().lower()
            )
        )
        has_uploaded_profile = bool(
            profile
            and not is_qa_placeholder_draft
            and (
                bool(parsed_skills.get("user_uploaded", False))
                or bool((profile.raw_markdown or "").strip())
                or bool(parsed_skills.get("all_skills"))
            )
        )
        if not has_uploaded_profile:
            return {
                "profile_required": True,
                "total_processed": 0,
                "staged_ready_count": 0,
                "filtered_out_count": 0,
                "cache_hits": 0,
                "rejection_reasons": [],
                "jobs": [],
                "message": "Upload your CV or skills file first so TalentFlow targets vacancies matching your actual skills and experience.",
            }
        max_allowed_years = normalize_profile_experience_bounds(
            parsed_skills,
            raw_markdown=profile.raw_markdown if profile else "",
        )
        headline = parsed_skills.get("headline", "")
        cand_langs = parsed_skills.get("spoken_languages") or []
        search_cfg = profile_service.get_search_queries_for_profile(parsed_skills, headline=headline)

        combined_kw = list(dict.fromkeys(
            (search_cfg.get("domain_keywords") or []) + (search_cfg.get("adjacent_keywords") or [])
        ))

        scheduled: List[Tuple[str, Any]] = []
        for p in target_portals:
            coro, canonical = self._build_portal_coro(p, search_cfg, combined_kw, cand_langs, max_allowed_years)
            if coro is not None:
                scheduled.append((canonical, coro))

        raw_discovered: List[Dict[str, Any]] = []
        if scheduled:
            sem = asyncio.Semaphore(8)

            async def _bounded_task(portal_name: str, coro):
                started = time.perf_counter()
                try:
                    async with sem:
                        data = await asyncio.wait_for(coro, timeout=32.0)
                    latency_ms = int((time.perf_counter() - started) * 1000)
                    items = data if isinstance(data, list) else []
                    self._record_source_health(portal_name, "ok", len(items), latency_ms)
                    return items
                except TimeoutError:
                    latency_ms = int((time.perf_counter() - started) * 1000)
                    self._record_source_health(portal_name, "timeout", 0, latency_ms, "Timed out after 32s")
                    logger.debug("Portal scraper %s timed out", portal_name)
                    return []
                except Exception as exc:
                    latency_ms = int((time.perf_counter() - started) * 1000)
                    self._record_source_health(portal_name, "error", 0, latency_ms, str(exc)[:180])
                    logger.debug("Portal scraper %s failed: %s", portal_name, exc)
                    return []

            batches = await asyncio.gather(*(_bounded_task(name, coro) for name, coro in scheduled))
            for b in batches:
                if isinstance(b, list):
                    raw_discovered.extend(b)

        result = self.ingest_scraped_jobs(raw_discovered, owner_email=owner_email, user_id=user_id)
        if not result.get("jobs"):
            rescored = self.rescore_existing_jobs(owner_email=owner_email, user_id=user_id)
            if rescored.get("jobs"):
                return rescored
        if user_id is not None and result.get("jobs"):
            try:
                from ...db.models import User as _UserModel
                from ..telegram_service import telegram_service

                if telegram_service.is_configured():
                    with Session(engine) as tg_sess:
                        u_obj = tg_sess.get(_UserModel, user_id)
                        if u_obj and u_obj.telegram_chat_id:
                            min_sc = int(u_obj.telegram_min_score or 80)
                            alerts = [
                                j for j in result["jobs"]
                                if j.get("status") in ("STAGED", "AUDITED") and float(j.get("suitability_score") or 0) >= min_sc
                            ]
                            if alerts:
                                telegram_service.send_instant_vacancy_alerts(
                                    chat_id=u_obj.telegram_chat_id,
                                    jobs=alerts,
                                    min_score=min_sc,
                                    language=u_obj.preferred_language or "en",
                                )
            except Exception as tg_exc:
                logger.debug("Telegram live scrape alert skipped: %s", tg_exc)
        return result

    @staticmethod
    def _upsert_user_match(
        session: Session,
        existing_matches: Dict[int, UserJobMatch],
        *,
        user_id: int,
        job_id: int,
        score: float,
        match_tier: str,
        adj_tag: Optional[str],
        overlap_pct: Optional[int],
        status: str,
        rationale: str,
        filter_reason: Optional[str],
        now_utc,
        profile_fp: str = "",
        matched_skills: Optional[List[str]] = None,
        missing_skills: Optional[List[str]] = None,
        mismatch_gap_summary: Optional[str] = None,
    ) -> UserJobMatch:
        bd = {"profile_fp": profile_fp, "matcher_ver": MATCHER_ALGO_VERSION}
        um = existing_matches.get(job_id)
        if um:
            um.suitability_score = score
            um.match_score = score
            um.match_tier = match_tier
            um.adjacent_role_tag = adj_tag
            um.skill_overlap_pct = overlap_pct
            um.match_rationale = rationale
            um.filter_out_reason = filter_reason
            if matched_skills is not None:
                um.matched_skills = matched_skills
            if missing_skills is not None:
                um.missing_skills = missing_skills
            if mismatch_gap_summary is not None:
                um.mismatch_gap_summary = mismatch_gap_summary
            um.match_breakdown = {**(um.match_breakdown or {}), **bd}
            if um.status not in ("APPLIED", "REJECTED"):
                um.status = status
            um.evaluated_at = now_utc
        else:
            um = UserJobMatch(
                user_id=user_id,
                job_posting_id=job_id,
                suitability_score=score,
                match_score=score,
                match_tier=match_tier,
                adjacent_role_tag=adj_tag,
                skill_overlap_pct=overlap_pct,
                matched_skills=matched_skills or [],
                missing_skills=missing_skills or [],
                mismatch_gap_summary=mismatch_gap_summary,
                status=status,
                match_rationale=rationale,
                filter_out_reason=filter_reason,
                match_breakdown=bd,
                evaluated_at=now_utc,
            )
            existing_matches[job_id] = um
        session.add(um)
        return um

    def rescore_existing_jobs(
        self,
        owner_email: Optional[str] = None,
        user_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Re-evaluates existing JobPosting rows in the DB against the current user's profile in <50ms."""
        init_db()
        profile = ground_truth_store.get_profile_record(owner_email=owner_email, user_id=user_id)
        parsed_skills = dict(profile.parsed_skills) if profile and profile.parsed_skills else {}
        vault_data = parsed_skills.get("ground_truth_vault") if isinstance(parsed_skills.get("ground_truth_vault"), dict) else {}
        has_manual_profile_data = bool(
            (vault_data.get("skills") or {}).get("core")
            or vault_data.get("work_history")
            or vault_data.get("education")
            or ((vault_data.get("candidate") or {}).get("headline") or "").strip()
            or parsed_skills.get("profile_status") == "ready"
        )
        if not parsed_skills.get("all_skills") and not (profile and profile.raw_markdown) and not has_manual_profile_data:
            return {"total_processed": 0, "staged_ready_count": 0, "filtered_out_count": 0, "cache_hits": 0, "rejection_reasons": [], "jobs": []}
        normalize_profile_experience_bounds(
            parsed_skills,
            raw_markdown=profile.raw_markdown if profile else "",
        )

        profile_fp = compute_profile_fingerprint(parsed_skills)
        serialized_jobs: List[Dict[str, Any]] = []
        staged_count = 0
        filtered_count = 0
        resolved_uid = user_id or (profile.user_id if profile else None)
        now_utc = utc_now()
        with Session(engine, expire_on_commit=False) as session:
            rows = session.exec(
                select(JobPosting).where(JobPosting.is_expired == False)  # noqa: E712
            ).all()
            existing_matches = (
                {m.job_posting_id: m for m in session.exec(select(UserJobMatch).where(UserJobMatch.user_id == resolved_uid)).all()}
                if resolved_uid is not None
                else {}
            )
            rows_by_id = {j.id: j for j in rows if j.id is not None}
            learning_signals = load_user_learning_signals(
                session,
                resolved_uid,
                preloaded_matches=existing_matches,
                preloaded_jobs_by_id=rows_by_id,
            )
            for j in rows:
                if is_vacancy_deadline_expired(j.deadline_text, j.description_raw):
                    j.is_expired = True
                    session.add(j)
                    continue
                tier_res = matcher_service.evaluate_job_tiered(
                    title=j.title or "",
                    description=j.description_raw or "",
                    parsed_skills=parsed_skills,
                    current_status="DISCOVERED",
                    portal=j.portal or "generic",
                    company=j.company or "",
                )
                score = float(tier_res["suitability_score"])
                final_status = str(tier_res["status"])
                match_tier = str(tier_res.get("match_tier") or j.match_tier or "DIRECT")
                adj_tag = tier_res.get("adjacent_role_tag")
                overlap_pct = tier_res.get("skill_overlap_pct")
                rationale = str(tier_res.get("match_rationale") or "")
                filter_reason = str(tier_res.get("filter_out_reason") or "")
                learn_delta, learn_reason = (
                    compute_learning_adjustment(learning_signals, title=j.title or "", company=j.company or "")
                    if final_status != "FILTERED_OUT"
                    else (0.0, None)
                )
                if learn_delta != 0.0:
                    score = round(max(20.0, min(99.0, score + learn_delta)), 1)
                    if learn_reason:
                        rationale = f"{rationale} | {learn_reason}" if rationale else learn_reason

                if resolved_uid is not None and j.id is not None:
                    um = self._upsert_user_match(
                        session, existing_matches, user_id=resolved_uid, job_id=j.id,
                        score=score, match_tier=match_tier, adj_tag=adj_tag, overlap_pct=overlap_pct,
                        status=final_status, rationale=rationale, filter_reason=filter_reason,
                        now_utc=now_utc, profile_fp=profile_fp,
                    )
                    if final_status == "FILTERED_OUT":
                        filtered_count += 1
                        continue
                    item_dict = {
                        **j.model_dump(mode="json"),
                        "suitability_score": score,
                        "match_score": score,
                        "match_tier": match_tier,
                        "adjacent_role_tag": adj_tag,
                        "skill_overlap_pct": overlap_pct,
                        "match_rationale": rationale,
                        "status": um.status,
                    }
                    if final_status == "STAGED":
                        staged_count += 1
                    serialized_jobs.append(item_dict)
                else:
                    if final_status == "FILTERED_OUT":
                        filtered_count += 1
                        continue
                    j.suitability_score = score
                    j.match_score = score
                    j.match_tier = match_tier
                    j.adjacent_role_tag = adj_tag
                    j.skill_overlap_pct = overlap_pct
                    j.match_rationale = rationale
                    if j.status not in ("APPLIED", "REJECTED"):
                        j.status = final_status
                    session.add(j)
                    if final_status == "STAGED":
                        staged_count += 1
                    serialized_jobs.append(j.model_dump(mode="json"))
            session.commit()

        return {
            "total_processed": len(serialized_jobs) + filtered_count,
            "staged_ready_count": staged_count,
            "filtered_out_count": filtered_count,
            "cache_hits": len(serialized_jobs),
            "rejection_reasons": [],
            "jobs": serialized_jobs,
        }

    def expire_past_deadline_jobs(self) -> int:
        """Marks any JobPosting whose explicit deadline has already passed as is_expired=True."""
        init_db()
        expired_count = 0
        with Session(engine) as session:
            active_rows = session.exec(
                select(JobPosting).where(JobPosting.is_expired == False)  # noqa: E712
            ).all()
            for row in active_rows:
                if is_vacancy_deadline_expired(row.deadline_text, row.description_raw):
                    row.is_expired = True
                    session.add(row)
                    expired_count += 1
            if expired_count:
                session.commit()
                logger.info("[EXPIRATION SWEEP] Marked %d past-deadline vacancies as expired.", expired_count)
        return expired_count

    def ingest_scraped_jobs(
        self,
        raw_jobs: List[Dict[str, Any]],
        owner_email: Optional[str] = None,
        user_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Batch-ingests scraped job items in a SINGLE database transaction.
        Pre-fetches existing JobPosting records into O(1) memory maps before the loop,
        eliminating per-item SELECT and COMMIT overhead.
        """
        init_db()
        serialized_jobs: List[Dict[str, Any]] = []
        rejection_reasons: List[Dict[str, str]] = []
        staged_count = 0
        filtered_out_count = 0
        cache_hits = 0

        if not raw_jobs:
            return {
                "total_processed": 0,
                "staged_ready_count": 0,
                "filtered_out_count": 0,
                "cache_hits": 0,
                "rejection_reasons": [],
                "jobs": [],
            }

        profile = ground_truth_store.get_profile_record(owner_email=owner_email, user_id=user_id)
        with Session(engine, expire_on_commit=False) as session:
            resolved_uid = user_id or (profile.user_id if profile and profile.user_id is not None else None)
            parsed_skills = (
                dict(profile.parsed_skills)
                if profile and profile.parsed_skills and profile.parsed_skills.get("all_skills")
                else matcher_service.parse_skills_markdown(profile.raw_markdown if profile else "")
            )
            normalize_profile_experience_bounds(
                parsed_skills,
                raw_markdown=profile.raw_markdown if profile else "",
            )
            now_utc = utc_now()
            profile_fp = compute_profile_fingerprint(parsed_skills)

            # Pre-fetch all existing JobPostings and this user's UserJobMatch records in ONE pass
            all_existing = session.exec(select(JobPosting)).all()
            # Sweep already-expired deadlines in the same pass (0 extra queries!)
            for j in all_existing:
                if not j.is_expired and is_vacancy_deadline_expired(j.deadline_text, j.description_raw):
                    j.is_expired = True
                    session.add(j)

            existing_matches: Dict[int, UserJobMatch] = (
                {
                    m.job_posting_id: m
                    for m in session.exec(select(UserJobMatch).where(UserJobMatch.user_id == resolved_uid)).all()
                }
                if resolved_uid is not None
                else {}
            )
            all_existing_by_id = {j.id: j for j in all_existing if j.id is not None}
            learning_signals = load_user_learning_signals(
                session,
                resolved_uid,
                preloaded_matches=existing_matches,
                preloaded_jobs_by_id=all_existing_by_id,
            )
            by_raw_url: Dict[str, JobPosting] = {}
            by_url: Dict[str, JobPosting] = {}
            by_portal_ext: Dict[Tuple[str, str], JobPosting] = {}
            by_title_company: Dict[Tuple[str, str], JobPosting] = {}
            for j in all_existing:
                if j.url:
                    by_raw_url[j.url] = j
                    norm_j = normalize_job_url(j.url)
                    # Prefer canonical scraped rows over legacy ext-* rows when both share a normalized URL
                    prev_norm = by_url.get(norm_j)
                    if prev_norm is None or (str(prev_norm.external_id or "").startswith("ext-") and not str(j.external_id or "").startswith("ext-")):
                        by_url[norm_j] = j
                if j.portal and j.external_id:
                    by_portal_ext[(j.portal, j.external_id)] = j
                tc_key = canonical_title_company(j.title or "", j.company or "")
                if tc_key and tc_key not in by_title_company:
                    by_title_company[tc_key] = j

            active_records_to_serialize: List[Tuple[JobPosting, Dict[str, Any]]] = []
            filtered_matches_to_upsert: List[Tuple[JobPosting, Dict[str, Any]]] = []
            seen_in_batch: set[Tuple[str, str]] = set()

            for item in raw_jobs:
                portal = str(item.get("portal") or "custom")
                ext_id = str(item.get("external_id") or "")
                url = str(item.get("url") or "").strip()
                norm_url = normalize_job_url(url)
                title = str(item.get("title") or "Specialist")
                company = sanitize_company_name(
                    item.get("company"),
                    target_email=item.get("target_email"),
                    fallback="Hiring Company",
                )
                desc = str(item.get("description_raw") or "")
                market = str(item.get("market") or "GLOBAL_REMOTE")
                initial_status = str(item.get("status") or "DISCOVERED")
                initial_rationale = item.get("filter_out_reason") or item.get("match_rationale") or ""
                tc_key = canonical_title_company(title, company)

                # Lookup exact DB unique URL FIRST so we never collide on UNIQUE(job_postings.url)!
                existing = by_raw_url.get(url) if url else None
                if not existing and norm_url:
                    existing = by_url.get(norm_url)
                if not existing and ext_id:
                    existing = by_portal_ext.get((portal, ext_id))
                # Only cross-portal deduplicate by (title, company); never collapse two distinct external_ids on the same portal
                if not existing and tc_key:
                    cand_tc = by_title_company.get(tc_key)
                    if cand_tc and (cand_tc.portal != portal or not ext_id):
                        existing = cand_tc

                batch_dedupe_key = (f"{portal}:{ext_id}", "") if ext_id else tc_key
                if tc_key and tc_key in seen_in_batch and existing and existing.portal != portal and len(desc) <= len(existing.description_raw or "") + 40:
                    cache_hits += 1
                    continue
                if batch_dedupe_key and batch_dedupe_key in seen_in_batch:
                    cache_hits += 1
                    continue
                if tc_key:
                    seen_in_batch.add(tc_key)
                if batch_dedupe_key:
                    seen_in_batch.add(batch_dedupe_key)

                # Per-user 24h evaluation cache: NEVER reuse another user's score; require matching (user_id, job_id, profile_fp, matcher_ver)
                if existing and existing.scraped_at:
                    scr_ts = existing.scraped_at if existing.scraped_at.tzinfo else existing.scraped_at.replace(tzinfo=UTC)
                    prof_ts = (
                        (profile.updated_at if profile.updated_at.tzinfo else profile.updated_at.replace(tzinfo=UTC))
                        if profile and profile.updated_at
                        else scr_ts
                    )
                    age_ok = (now_utc - scr_ts) < timedelta(hours=24)
                    needs_date_backfill = existing.published_at is None and bool(item.get("published_at") or item.get("posting_date"))
                    title_changed = bool(title and existing.title and title.strip() != existing.title.strip())
                    if resolved_uid is not None:
                        user_um = existing_matches.get(existing.id) if existing.id is not None else None
                        um_bd = (user_um.match_breakdown or {}) if user_um else {}
                        um_ts = (
                            (user_um.evaluated_at if user_um.evaluated_at.tzinfo else user_um.evaluated_at.replace(tzinfo=UTC))
                            if user_um and user_um.evaluated_at
                            else None
                        )
                        user_cache_valid = bool(
                            user_um is not None
                            and um_ts is not None
                            and um_ts >= prof_ts
                            and um_bd.get("profile_fp") == profile_fp
                            and um_bd.get("matcher_ver") == MATCHER_ALGO_VERSION
                        )
                        if age_ok and user_cache_valid and not needs_date_backfill and not title_changed and initial_status != "FILTERED_OUT" and len(desc) <= len(existing.description_raw or "") + 40:
                            cache_hits += 1
                            if user_um.status == "STAGED":
                                staged_count += 1
                            elif user_um.status == "FILTERED_OUT":
                                filtered_out_count += 1
                                continue
                            dumped_cached = existing.model_dump(mode="json")
                            dumped_cached["suitability_score"] = user_um.suitability_score
                            dumped_cached["match_score"] = user_um.match_score
                            dumped_cached["match_tier"] = user_um.match_tier
                            dumped_cached["adjacent_role_tag"] = user_um.adjacent_role_tag
                            dumped_cached["skill_overlap_pct"] = user_um.skill_overlap_pct
                            dumped_cached["status"] = user_um.status
                            dumped_cached["match_rationale"] = user_um.match_rationale
                            serialized_jobs.append(dumped_cached)
                            continue
                    elif existing.status != "FILTERED_OUT":
                        profile_unchanged = prof_ts <= scr_ts
                        if age_ok and profile_unchanged and not needs_date_backfill and not title_changed and initial_status != "FILTERED_OUT" and len(desc) <= len(existing.description_raw or "") + 40:
                            cache_hits += 1
                            if existing.status == "STAGED":
                                staged_count += 1
                            serialized_jobs.append(existing.model_dump(mode="json"))
                            continue

                # 1. Explicit salary extraction ONLY
                sal_info = salary_service.extract_vacancy_salary(
                    title=title,
                    description=desc,
                )

                # 2. Check application deadline (standalone cell + description), expiration & publication date
                raw_dl_cell = str(item.get("deadline_text") or "").strip()
                dl_date, dl_str, is_expired = (
                    parse_vacancy_deadline(raw_dl_cell, standalone=True)
                    if raw_dl_cell
                    else (None, None, False)
                )
                if dl_date is None:
                    dl_date, dl_str, is_expired = parse_vacancy_deadline(desc, standalone=False)
                if is_expired:
                    initial_status = "FILTERED_OUT"
                    initial_rationale = f"Vacancy expired on {dl_str or raw_dl_cell}"
                pub_dt = item.get("published_at")
                pub_str = item.get("posting_date")
                if pub_dt is None:
                    if pub_str:
                        pub_dt, pub_str_norm = parse_vacancy_published_date(str(pub_str), standalone=True)
                        pub_str = pub_str_norm or pub_str
                    else:
                        pub_dt, pub_str = parse_vacancy_published_date(desc, standalone=False)
                if pub_dt is not None and not pub_str:
                    pub_str = pub_dt.strftime("%Y-%m-%d")

                # 3. Multi-Tier Optimal Match Evaluation
                tier_res = matcher_service.evaluate_job_tiered(
                    title=title,
                    description=desc,
                    parsed_skills=parsed_skills,
                    current_status=initial_status,
                    existing_rationale=initial_rationale,
                    portal=portal,
                    company=company,
                )
                score = float(tier_res["suitability_score"])
                final_status = str(tier_res["status"])
                match_rationale = str(tier_res["match_rationale"] or "")
                match_tier = str(tier_res.get("match_tier") or item.get("match_tier") or "DIRECT")
                adj_tag = tier_res.get("adjacent_role_tag")
                overlap_pct = tier_res.get("skill_overlap_pct")
                matched_sk = list(tier_res.get("matched_skills") or [])
                missing_sk = list(tier_res.get("missing_skills") or [])
                if final_status != "FILTERED_OUT":
                    learn_delta, learn_reason = compute_learning_adjustment(
                        learning_signals,
                        title=title,
                        company=company,
                    )
                    if learn_delta != 0.0:
                        score = round(max(20.0, min(99.0, score + learn_delta)), 1)
                        if learn_reason:
                            match_rationale = f"{match_rationale} | {learn_reason}" if match_rationale else learn_reason

                filter_reason = (initial_rationale or match_rationale) if final_status == "FILTERED_OUT" else None
                if final_status == "FILTERED_OUT":
                    filtered_out_count += 1
                    rej_msg = filter_reason or match_rationale or "Rejected by matcher gate"
                    rejection_reasons.append({
                        "portal": portal,
                        "title": title,
                        "company": company,
                        "reason": rej_msg,
                    })
                    # CRITICAL MULTI-USER ISOLATION: Never cascade-delete a shared JobPosting on per-user rejection.
                    # Only mark expired at source level (without deleting users' historical applications) and record
                    # FILTERED_OUT strictly on the current user's UserJobMatch row.
                    if existing:
                        if is_expired and not existing.is_expired:
                            existing.is_expired = True
                            session.add(existing)
                        if resolved_uid is not None:
                            filtered_matches_to_upsert.append((
                                existing,
                                {
                                    "score": score,
                                    "status": "FILTERED_OUT",
                                    "match_tier": match_tier,
                                    "adj_tag": adj_tag,
                                    "overlap_pct": overlap_pct,
                                    "rationale": match_rationale,
                                    "filter_reason": rej_msg,
                                    "matched_skills": matched_sk,
                                    "missing_skills": missing_sk,
                                    "mismatch_gap_summary": rej_msg,
                                },
                            ))
                    continue
                elif final_status == "STAGED":
                    staged_count += 1

                langs = item.get("detected_languages") or item.get("language_requirements") or ["English"]
                is_est = bool(sal_info["salary_estimated_by_ai"])
                is_rem = bool(item.get("is_remote", False))
                # Guard against UNIQUE(job_postings.url) collisions when updating an existing row
                safe_url = url or (existing.url if existing else "")
                if existing:
                    url_owner = by_raw_url.get(safe_url) if safe_url else None
                    if url_owner is not None and url_owner is not existing:
                        safe_url = existing.url or safe_url
                elif safe_url and safe_url in by_raw_url:
                    existing = by_raw_url[safe_url]

                emp_type = str(item.get("employment_type") or "").strip().upper() or infer_employment_type(
                    None, title, desc
                )
                rem_type = str(item.get("remote_type") or "").strip().upper() or infer_remote_type(
                    is_rem, str(item.get("location") or ""), desc
                )
                job_fields = {
                    "title": title,
                    "company": company,
                    "url": safe_url,
                    "market": market,
                    "is_remote": rem_type == "REMOTE",
                    "remote_type": rem_type,
                    "employment_type": emp_type,
                    "channel": item.get("channel", "WEB_FORM"),
                    "delivery_channel": item.get("delivery_channel") or item.get("channel", "WEB_FORM"),
                    "target_email": item.get("target_email"),
                    "email_subject": item.get("email_subject"),
                    "email_subject_template": item.get("email_subject_template") or item.get("email_subject"),
                    "detected_languages": langs,
                    "language_requirements": langs,
                    "description_raw": desc,
                    "salary_min": sal_info["min_salary"],
                    "salary_max": sal_info["max_salary"],
                    "salary_currency": sal_info["currency"],
                    "salary_is_estimated": is_est,
                    "salary_estimated_by_ai": is_est,
                    "suitability_score": score,
                    "match_score": score,
                    "match_tier": match_tier,
                    "adjacent_role_tag": adj_tag,
                    "skill_overlap_pct": overlap_pct,
                    "filter_out_reason": filter_reason,
                    "match_rationale": match_rationale,
                    "deadline_text": dl_str or item.get("deadline_text"),
                    "scraped_at": now_utc,
                }
                if existing:
                    # Only update shared job metadata; avoid clobbering another user's legacy global score/status
                    shared_only_fields = {
                        k: v for k, v in job_fields.items()
                        if resolved_uid is None
                        or existing.user_id in (None, resolved_uid)
                        or k not in ("suitability_score", "match_score", "match_tier", "adjacent_role_tag", "skill_overlap_pct", "filter_out_reason", "match_rationale")
                    }
                    for k, v in shared_only_fields.items():
                        setattr(existing, k, v)
                    if pub_dt is not None:
                        existing.published_at = pub_dt
                    if pub_str:
                        existing.posting_date = pub_str
                    if (resolved_uid is None or existing.user_id in (None, resolved_uid)) and existing.status not in ("APPLIED", "REJECTED"):
                        existing.status = final_status
                    session.add(existing)
                    if existing.url:
                        by_raw_url[existing.url] = existing
                    job_record = existing
                else:
                    job_record = JobPosting(
                        user_id=resolved_uid,
                        portal=portal,
                        external_id=ext_id,
                        status=final_status,
                        posting_date=pub_str,
                        published_at=pub_dt,
                        **job_fields,
                    )
                    session.add(job_record)
                    if job_record.url:
                        by_raw_url[job_record.url] = job_record
                    if norm_url:
                        by_url[norm_url] = job_record
                    if ext_id:
                        by_portal_ext[(portal, ext_id)] = job_record
                    if tc_key:
                        by_title_company[tc_key] = job_record

                active_records_to_serialize.append((
                    job_record,
                    {
                        "score": score,
                        "status": final_status,
                        "match_tier": match_tier,
                        "adj_tag": adj_tag,
                        "overlap_pct": overlap_pct,
                        "rationale": match_rationale,
                        "filter_reason": filter_reason,
                        "matched_skills": matched_sk,
                        "missing_skills": missing_sk,
                        "mismatch_gap_summary": "",
                    },
                ))

            session.flush()

            active_records_to_serialize = [
                (jr, meta)
                for jr, meta in active_records_to_serialize
                if jr.id is not None and jr not in session.deleted and sa_inspect(jr).persistent
            ]

            # Stage-2 Batched Gemini Vacancy Parser & Semantic Matcher (up to 24 STAGED/AUDITED jobs)
            rerank_inputs = [
                {
                    "id": jr.id,
                    "title": jr.title,
                    "company": jr.company,
                    "portal": jr.portal,
                    "employment_type": jr.employment_type,
                    "remote_type": jr.remote_type,
                    "description_raw": jr.description_raw,
                    "suitability_score": meta["score"],
                    "match_tier": meta["match_tier"],
                    "matched_skills": meta.get("matched_skills", []),
                    "missing_skills": meta.get("missing_skills", []),
                    "status": meta["status"],
                }
                for jr, meta in active_records_to_serialize
                if jr.id is not None and meta["status"] in ("STAGED", "AUDITED")
            ]
            rerank_inputs.sort(key=lambda x: float(x.get("suitability_score") or 0.0), reverse=True)
            user_lang = "en"
            if rerank_inputs and resolved_uid is not None:
                from ..gemini_service import gemini_service as _gs
                if _gs.is_available:
                    user_row = session.get(User, resolved_uid)
                    if user_row and (getattr(user_row, "preferred_language", "") or "").lower().startswith("ka"):
                        user_lang = "ka"
            ai_matches = ai_vacancy_matcher.batch_evaluate_vacancies(
                rerank_inputs,
                parsed_skills,
                user_id=resolved_uid,
                max_vacancies=24,
                chunk_size=6,
                language=user_lang,
            )

            ai_demoted_count = 0
            for jr, meta in active_records_to_serialize:
                vid_str = str(jr.id)
                if vid_str in ai_matches:
                    aim = ai_matches[vid_str]
                    if not aim.is_role_match:
                        if meta["status"] != "FILTERED_OUT":
                            ai_demoted_count += 1
                        meta["status"] = "FILTERED_OUT"
                        meta["filter_reason"] = f"AI domain check: {aim.mismatch_gap_summary or 'Role not aligned with profile'}"
                        meta["mismatch_gap_summary"] = aim.mismatch_gap_summary
                    else:
                        det_sc = float(meta["score"])
                        blended = round(0.60 * aim.semantic_score + 0.40 * det_sc, 1)
                        meta["score"] = blended
                        meta["matched_skills"] = aim.matched_skills or meta.get("matched_skills", [])
                        meta["missing_skills"] = aim.missing_skills or meta.get("missing_skills", [])
                        meta["mismatch_gap_summary"] = aim.mismatch_gap_summary
                        if aim.role_alignment_category in ("DIRECT", "ADJACENT", "PUBLIC_INTERNSHIP"):
                            meta["match_tier"] = aim.role_alignment_category

            staged_count = sum(1 for _, meta in active_records_to_serialize if meta["status"] in ("STAGED", "AUDITED"))
            filtered_out_count += ai_demoted_count

            if resolved_uid is not None and (active_records_to_serialize or filtered_matches_to_upsert):
                saved_searches = session.exec(
                    select(SavedSearch).where(SavedSearch.user_id == resolved_uid, SavedSearch.notify_on_new == True)  # noqa: E712
                ).all()

                for jr, meta in filtered_matches_to_upsert:
                    if jr.id is None or jr in session.deleted:
                        continue
                    self._upsert_user_match(
                        session, existing_matches, user_id=resolved_uid, job_id=jr.id,
                        score=meta["score"], match_tier=meta["match_tier"], adj_tag=meta["adj_tag"],
                        overlap_pct=meta["overlap_pct"], status="FILTERED_OUT",
                        rationale=meta["rationale"], filter_reason=meta["filter_reason"],
                        matched_skills=meta.get("matched_skills"),
                        missing_skills=meta.get("missing_skills"),
                        mismatch_gap_summary=meta.get("mismatch_gap_summary"),
                        now_utc=now_utc, profile_fp=profile_fp,
                    )

                for jr, meta in active_records_to_serialize:
                    if jr.id is None:
                        continue
                    um = self._upsert_user_match(
                        session, existing_matches, user_id=resolved_uid, job_id=jr.id,
                        score=meta["score"], match_tier=meta["match_tier"], adj_tag=meta["adj_tag"],
                        overlap_pct=meta["overlap_pct"], status=meta["status"],
                        rationale=meta["rationale"], filter_reason=meta["filter_reason"],
                        matched_skills=meta.get("matched_skills"),
                        missing_skills=meta.get("missing_skills"),
                        mismatch_gap_summary=meta.get("mismatch_gap_summary"),
                        now_utc=now_utc, profile_fp=profile_fp,
                    )
                    if meta.get("mismatch_gap_summary"):
                        um.match_breakdown = {
                            **(um.match_breakdown or {}),
                            "fit_insight": meta["mismatch_gap_summary"],
                            "semantic_score": meta.get("score"),
                        }
                        session.add(um)

                    for ss in saved_searches:
                        f_dict = ss.filters or {}
                        q_kw = str(f_dict.get("search") or f_dict.get("query") or ss.name or "").strip().lower()
                        if q_kw and (q_kw in jr.title.lower() or q_kw in (jr.description_raw or "").lower()):
                            session.add(
                                Notification(
                                    user_id=resolved_uid,
                                    job_posting_id=jr.id,
                                    saved_search_id=ss.id,
                                    title=f"New match for '{ss.name}': {jr.title}",
                                    message=f"{jr.title} at {jr.company} ({int(round(meta['score']))}% match) on {jr.portal}",
                                )
                            )

            # Single commit for the entire batch!
            session.commit()

            for jr, meta in active_records_to_serialize:
                row_dict = jr.model_dump(mode="json")
                if resolved_uid is not None:
                    row_dict["suitability_score"] = meta["score"]
                    row_dict["match_score"] = meta["score"]
                    row_dict["match_tier"] = meta["match_tier"]
                    row_dict["adjacent_role_tag"] = meta["adj_tag"]
                    row_dict["skill_overlap_pct"] = meta["overlap_pct"]
                    row_dict["match_rationale"] = meta["rationale"]
                    row_dict["status"] = meta["status"]
                    row_dict["matched_skills"] = meta.get("matched_skills", [])
                    row_dict["missing_skills"] = meta.get("missing_skills", [])
                    row_dict["mismatch_gap_summary"] = meta.get("mismatch_gap_summary")
                    if meta.get("mismatch_gap_summary"):
                        row_dict["fit_insight"] = meta["mismatch_gap_summary"]
                        row_dict["semantic_score"] = meta.get("score")
                serialized_jobs.append(row_dict)

            logger.info(
                "[SCRAPER SUMMARY] processed=%d staged=%d rejected=%d cache_hits=%d",
                len(serialized_jobs),
                staged_count,
                filtered_out_count,
                cache_hits,
            )
            return {
                "total_processed": len(serialized_jobs),
                "staged_ready_count": staged_count,
                "filtered_out_count": filtered_out_count,
                "cache_hits": cache_hits,
                "rejection_reasons": rejection_reasons[:50],
                "jobs": [j for j in serialized_jobs if j.get("status") != "FILTERED_OUT"],
            }


scraper_orchestrator = ScraperOrchestrator()
