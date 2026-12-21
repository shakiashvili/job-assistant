import asyncio
import logging
import re as _re
from typing import List, Literal, Optional, Dict, Any
from fastapi import APIRouter, HTTPException, UploadFile, File, Form, Query, Depends
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, select
from starlette.concurrency import run_in_threadpool

from ..db.database import engine, init_db
from ..db.models import (
    CandidateProfile,
    JobPosting,
    SavedJob,
    SavedSearch,
    SavedSearchCreate,
    SavedSearchOut,
    Notification,
    NotificationOut,
    ScrapeTask,
    User,
)
from ..db.profile_repository import ground_truth_store
from ..services.auth_service import get_current_user, get_current_admin
from ..services.profile_service import profile_service
from ..services.scrapers.scraper_orchestrator import scraper_orchestrator
from ..services.scrapers.base_scraper import posting_policy
from ..services.job_query_service import JobFilters, query_jobs_paginated
from ..services.salary_service import salary_service
from ..services.backup_service import backup_service
from ..services.scrape_worker import (
    SCRAPE_WORKER_MODE,
    execute_scrape_task,
    recover_stale_scrape_tasks,
    scrape_queue,
)
from ..services.upload_utils import read_upload_bounded
from .ground_truth import MAX_UPLOAD_SIZE_BYTES, record_candidate_document
from ..db.document_repository import user_generated_resumes_dir

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["Database Profile, Scrapers & Market Intelligence"])

_DJINNI_FIRE_RE = _re.compile(r"🔥+")
_DJINNI_RESPONDS_RE = _re.compile(r"\bResponds Quickly\b.*$", flags=_re.I)
_DJINNI_SALARY_TAIL_RE = _re.compile(r"\s+(?:up\s+to|to|from)\s+[\$€£]\s*\d[\d,]*.*$", flags=_re.I)
_WHITESPACE_RE = _re.compile(r"\s+")


class ScrapeRequest(BaseModel):
    portals: Optional[List[str]] = None
    allow_network: bool = True


class SalaryEstimateRequest(BaseModel):
    title: str
    description: str
    market: str = "INT_REMOTE"
    portal: str = "generic"


def _is_draft_qa_placeholder(profile: Optional[CandidateProfile]) -> bool:
    """Returns True if a profile is an unconfirmed draft or sample QA Engineer placeholder that must never be treated as valid."""
    if not profile:
        return True
    ps = profile.parsed_skills or {}
    status = str(ps.get("profile_status") or "").strip().lower()
    user_uploaded = bool(ps.get("user_uploaded", False))
    email_low = str(profile.email or "").strip().lower()
    name_low = str(profile.full_name or "").strip().lower()
    raw_md = str(profile.raw_markdown or "").strip()

    # Any un-uploaded draft profile is not valid until user uploads a CV or completes & marks profile ready
    if status == "draft" and not user_uploaded:
        raw_vault = ps.get("ground_truth_vault")
        vault: Dict[str, Any] = raw_vault if isinstance(raw_vault, dict) else {}
        has_real_content = bool((ps.get("all_skills") or []) or (vault.get("work_history") or []) or (vault.get("education") or []))
        if not has_real_content:
            return True
        if email_low == "qa.candidate@example.com" or "sample qa" in name_low or "sample qa automation" in raw_md.lower():
            return True
    if not user_uploaded and not raw_md and (email_low == "qa.candidate@example.com" or "sample qa" in name_low):
        return True
    return False


def _is_profile_uploaded_for_user(profile: Optional[CandidateProfile], user_email: str) -> bool:
    """Returns True when the user has EITHER an uploaded CV/skills file OR a ready manually completed profile (never a QA draft)."""
    if not profile:
        return False
    if _is_draft_qa_placeholder(profile):
        return False
    ps = profile.parsed_skills or {}
    owner = str(ps.get("owner_email") or "").strip().lower()
    clean_user = (user_email or "").strip().lower()
    if owner and clean_user != owner:
        return False
    if bool(ps.get("user_uploaded", False)) or str(ps.get("profile_status") or "").lower() == "ready":
        return True
    raw_vault = ps.get("ground_truth_vault")
    vault: Dict[str, Any] = raw_vault if isinstance(raw_vault, dict) else {}
    return bool(
        (ps.get("all_skills") or [])
        or (vault.get("work_history") or [])
        or (vault.get("education") or [])
    )


@router.post("/profile/upload-skills")
async def upload_skills_profile(
    file: Optional[UploadFile] = File(None),
    content: Optional[str] = Form(None),
    run_live_scrape: bool = Form(False),
    current_user: User = Depends(get_current_user),
):
    """
    Accepts .pdf, .docx, .md, or .txt CV/skills uploads or markdown form content,
    validates size & format, extracts role & technical capabilities into the user's CandidateProfile,
    computes missing fields & completeness score, and rescores existing jobs.
    """
    from ..services.cv_parser_service import cv_parser_service

    md_text = ""
    filename = "skills.md"
    if file is not None:
        filename = file.filename or "skills.md"
        raw_bytes = await read_upload_bounded(file, MAX_UPLOAD_SIZE_BYTES)
        if len(raw_bytes) == 0:
            raise HTTPException(status_code=400, detail="Uploaded file is empty.")
        try:
            md_text = await run_in_threadpool(cv_parser_service.extract_text_from_bytes, raw_bytes, filename=filename)
        except ValueError as parse_err:
            raise HTTPException(status_code=400, detail=str(parse_err))
    elif content is not None:
        if len(content.encode("utf-8")) > MAX_UPLOAD_SIZE_BYTES:
            raise HTTPException(status_code=413, detail="Content exceeds 10 MB maximum size limit.")
        md_text = content
    else:
        raise HTTPException(status_code=400, detail="Provide a .pdf/.docx/.md/.txt file upload or 'content' field.")

    try:
        owner = current_user.email if current_user.email != "guest@talentflow.local" else None
        uid = current_user.id if owner else None

        def _sync_save_profile() -> CandidateProfile:
            ingested: CandidateProfile = ground_truth_store.ingest_skills_markdown(
                md_text,
                owner_email=owner,
                user_id=uid,
            )
            with Session(engine) as session:
                db_prof = session.get(CandidateProfile, ingested.id)
                if db_prof:
                    skills_copy = dict(db_prof.parsed_skills or {})
                    skills_copy["user_uploaded"] = True
                    if owner:
                        skills_copy["owner_email"] = owner
                        if uid is not None:
                            skills_copy["user_id"] = uid
                            db_prof.user_id = uid
                    else:
                        skills_copy.pop("owner_email", None)
                        skills_copy.pop("user_id", None)
                        db_prof.user_id = None
                    db_prof.parsed_skills = skills_copy
                    session.add(db_prof)
                    session.commit()
                    session.refresh(db_prof)
                    return db_prof
            return ingested

        profile = await run_in_threadpool(_sync_save_profile)

        scrape_summary: Optional[Dict[str, Any]] = None
        if run_live_scrape:
            try:
                scrape_summary = await scraper_orchestrator.run_scrapers(
                    allow_network=True,
                    owner_email=owner,
                    user_id=uid,
                )
            except Exception as sc_err:
                logger.warning(f"Post-upload live scrape skipped/partial: {sc_err}")
        else:
            try:
                scrape_summary = await run_in_threadpool(
                    scraper_orchestrator.rescore_existing_jobs,
                    owner_email=owner,
                    user_id=uid,
                )
            except Exception as rs_err:
                logger.debug(f"Post-upload rescore skipped: {rs_err}")

        def _sync_completeness() -> tuple[int, List[str]]:
            gt_after = ground_truth_store.get_data(owner_email=owner, user_id=uid)
            return cv_parser_service.compute_missing_fields(gt_after)

        clean_taxonomy = {
            k: v for k, v in (profile.parsed_skills or {}).items() if k != "ground_truth_vault"
        }
        completeness_score, missing_fields = await run_in_threadpool(_sync_completeness)
        return {
            "status": "success",
            "id": profile.id,
            "full_name": profile.full_name,
            "experience_years": profile.experience_years,
            "profile_uploaded": True,
            "completeness_score": completeness_score,
            "missing_fields": missing_fields,
            "filename": filename,
            "raw_markdown": profile.raw_markdown,
            "parsed_skills": clean_taxonomy,
            "scrape_summary": scrape_summary,
            "updated_at": profile.updated_at.isoformat(),
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to ingest skills.md into CandidateProfile: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to process skills profile upload.")


@router.get("/profile")
def get_candidate_profile_db(current_user: User = Depends(get_current_user)):
    """Returns the current CandidateProfile record from the relational database scoped to the current user."""
    owner = current_user.email if current_user.email != "guest@talentflow.local" else None
    profile = ground_truth_store.get_profile_record(owner_email=owner, user_id=current_user.id)
    uploaded = _is_profile_uploaded_for_user(profile, current_user.email)
    clean_taxonomy = {
        k: v for k, v in (profile.parsed_skills or {}).items() if k != "ground_truth_vault"
    }
    return {
        "id": profile.id,
        "full_name": profile.full_name if uploaded else "",
        "email": profile.email if uploaded else "",
        "phone": profile.phone if uploaded else "",
        "location": profile.location if uploaded else "",
        "github_url": profile.github_url if uploaded else "",
        "linkedin_url": profile.linkedin_url if uploaded else "",
        "experience_years": profile.experience_years if uploaded else 0.0,
        "profile_uploaded": uploaded,
        "raw_markdown": profile.raw_markdown if uploaded else "",
        "parsed_skills": clean_taxonomy if uploaded else {},
        "updated_at": profile.updated_at.isoformat(),
    }


@router.post("/jobs/scrape/async")
async def trigger_async_scrape(
    request: Optional[ScrapeRequest] = None,
    current_user: User = Depends(get_current_user),
):
    """
    Enqueues a durable DB-backed background scrape task with stale-task recovery,
    heartbeats, execution timeouts, and per-user duplicate run deduplication.
    Requires an uploaded CV/skills profile when allow_network=True.
    """
    portals = request.portals if request else None
    allow_net = request.allow_network if request else True
    owner = current_user.email if current_user.email != "guest@talentflow.local" else None
    if allow_net:
        prof = ground_truth_store.get_profile_record(owner_email=owner, user_id=current_user.id)
        if not _is_profile_uploaded_for_user(prof, current_user.email):
            raise HTTPException(
                status_code=400,
                detail="Please upload your CV or complete your profile in Profile Vault first so TalentFlow targets roles matching your real profession.",
            )

    enqueued = scrape_queue.enqueue_task(
        user_id=current_user.id,
        portals=portals,
        allow_network=allow_net,
    )
    if enqueued.get("deduplicated"):
        return enqueued

    task_id = enqueued["task_id"]
    if not allow_net:
        await execute_scrape_task(task_id, owner_email=owner)
    elif SCRAPE_WORKER_MODE != "external":
        # If FastAPI lifespan embedded consumer is active, notify_worker() wakes it.
        # When invoked in contexts without lifespan (e.g. direct TestClient), dispatch cleanly.
        if scrape_queue._consumer_task is None or scrape_queue._consumer_task.done():
            asyncio.create_task(execute_scrape_task(task_id, owner_email=owner))

    with Session(engine) as session:
        t_now = session.exec(select(ScrapeTask).where(ScrapeTask.task_id == task_id)).first()
        return {
            "task_id": task_id,
            "status": t_now.status if t_now else "QUEUED",
            "deduplicated": False,
        }


@router.get("/jobs/scrape/status/{task_id}")
def get_scrape_task_status(
    task_id: str,
    current_user: User = Depends(get_current_user),
):
    """Returns progress and completion metrics for a durable background scrape task."""
    recover_stale_scrape_tasks()
    with Session(engine) as session:
        t_row = session.exec(select(ScrapeTask).where(ScrapeTask.task_id == task_id)).first()
        if not t_row:
            raise HTTPException(status_code=404, detail=f"Scrape task {task_id} not found.")
        if t_row.user_id is None or t_row.user_id != current_user.id:
            raise HTTPException(status_code=403, detail="Forbidden: scrape task belongs to another user.")
        summary = t_row.result_summary or {}
        return {
            "task_id": t_row.task_id,
            "status": t_row.status,
            "portals": t_row.portals,
            "progress_pct": t_row.progress_pct,
            "attempt_count": t_row.attempt_count,
            "max_attempts": t_row.max_attempts,
            "worker_id": t_row.worker_id,
            "heartbeat_at": t_row.heartbeat_at.isoformat() if t_row.heartbeat_at else None,
            "total_processed": summary.get("total_processed", 0),
            "staged_count": summary.get("staged_ready_count", 0),
            "filtered_out_count": summary.get("filtered_out_count", 0),
            "error_message": t_row.error_message,
            "created_at": t_row.created_at.isoformat() if t_row.created_at else None,
            "completed_at": t_row.completed_at.isoformat() if t_row.completed_at else None,
        }


@router.get("/jobs/sources/health")
def get_job_sources_health(current_user: User = Depends(get_current_user)) -> Dict[str, Any]:
    """Returns per-portal scraper health, last successful sync, latency, and error diagnostics."""
    del current_user
    return {
        "sources": scraper_orchestrator.get_source_health(),
        "default_portals": list(scraper_orchestrator.DEFAULT_PORTALS),
    }


@router.get("/jobs/linkedin-boolean-queries")
def get_linkedin_boolean_queries(
    current_user: User = Depends(get_current_user),
    family: Literal["profile", "manual", "automation", "economics"] = "profile",
) -> Dict[str, Any]:
    """
    Returns personalized LinkedIn Boolean job searches for European Union & EMEA
    (Remote B2B/Contractor, Part-Time, Full-Time) filtered to the candidate's real role and experience band.
    Never returns QA defaults for blank or draft profiles.
    """
    owner = current_user.email if current_user.email != "guest@talentflow.local" else None
    profile = ground_truth_store.get_profile_record(owner_email=owner, user_id=current_user.id)
    if not _is_profile_uploaded_for_user(profile, current_user.email):
        return {
            "requires_profile": True,
            "target_role": "",
            "queries": [],
            "xray_queries": [],
            "georgian_portal_urls": [],
            "message": "Upload your CV or complete your profile to generate personalized Georgia & Global Remote Boolean/X-Ray searches.",
        }
    parsed_skills = dict(profile.parsed_skills) if isinstance(profile.parsed_skills, dict) else {}
    headline = str(parsed_skills.get("headline") or parsed_skills.get("primary_role") or "").strip()
    search_cfg = profile_service.get_search_queries_for_profile(parsed_skills, headline=headline)
    if family != "profile":
        from ..services.scrapers.query_builder import family_searches
        search_cfg = {**search_cfg, **family_searches(family, float(parsed_skills.get("max_allowed_years") or 2))}
    ge_links = [
        {"portal": "jobs.ge", "url": u} for u in (search_cfg.get("jobs_ge_urls") or [])[:2]
    ] + [
        {"portal": "hr.ge", "url": u} for u in (search_cfg.get("hr_ge_urls") or [])[:2]
    ] + [
        {"portal": "headhunter.ge", "url": u} for u in (search_cfg.get("headhunter_urls") or [])[:1]
    ]
    return {
        "requires_profile": False,
        "target_role": search_cfg.get("target_role") or headline,
        "detected_industry": search_cfg.get("detected_industry") or "",
        "queries": search_cfg.get("linkedin_boolean_queries") or [],
        "xray_queries": search_cfg.get("xray_queries") or [],
        "georgian_portal_urls": ge_links,
    }


@router.get('/jobs')
def list_scraped_jobs(
    filters: JobFilters = Depends(),
    current_user: User = Depends(get_current_user),
) -> Dict[str, Any]:
    return query_jobs_paginated(filters, current_user, _is_profile_uploaded_for_user)


class ReviewDescription(BaseModel):
    title: str = Field(max_length=512)
    description: str = Field(min_length=1, max_length=50000)


@router.post("/jobs/review-description")
def review_description(payload: ReviewDescription, current_user: User = Depends(get_current_user)) -> Dict[str, Any]:
    """Preview pasted evidence without modifying a shared posting."""
    from ..services.job_query_service import experience_decision
    from ..services.scrapers.base_scraper import infer_remote_type, infer_employment_type

    data = {"title": payload.title, "description_raw": payload.description,
            "remote_type": infer_remote_type(False, payload.title, payload.description),
            "employment_type": infer_employment_type(None, payload.title, payload.description)}
    return {**data, **posting_policy(data), **experience_decision(data)}


def _build_jd_snapshot(job: JobPosting) -> Dict[str, Any]:
    """Captures an immutable job description snapshot at bookmark/application time."""
    from ..db.models import utc_now

    return {
        "job_id": job.id,
        "portal": job.portal,
        "title": job.title,
        "company": job.company,
        "url": job.url,
        "market": job.market,
        "location": ", ".join(x for x in (job.city, job.country) if x) or None,
        "salary_min": job.salary_min,
        "salary_max": job.salary_max,
        "salary_currency": job.salary_currency,
        "description_raw": job.description_raw,
        "target_email": job.target_email, "email_subject": job.email_subject,
        "source_evidence": job.source_evidence, "eligibility": posting_policy(job.model_dump()),
        "captured_at": utc_now().isoformat(),
    }


@router.get("/jobs/saved")
def list_saved_job_bookmarks(
    current_user: User = Depends(get_current_user),
) -> Dict[str, Any]:
    """Lists all bookmarked jobs for the current authenticated user."""
    with Session(engine) as session:
        rows = session.exec(
            select(SavedJob, JobPosting)
            .join(JobPosting, col(SavedJob.job_posting_id) == col(JobPosting.id))
            .where(SavedJob.user_id == current_user.id)
            .order_by(col(SavedJob.created_at).desc())
        ).all()
        items = [
            {
                "saved_id": sj.id,
                "notes": sj.notes or "",
                "saved_at": sj.created_at.isoformat() if sj.created_at else "",
                "job": {
                    "id": job.id,
                    "portal": job.portal,
                    "external_id": job.external_id,
                    "title": job.title,
                    "company": job.company,
                    "url": job.url,
                    "market": job.market,
                    "is_remote": job.is_remote,
                    "suitability_score": job.suitability_score,
                    "status": job.status,
                },
            }
            for sj, job in rows
        ]
        return {"items": items}


@router.post("/jobs/{job_id}/save")
def save_job_bookmark(
    job_id: int,
    notes: str = "",
    current_user: User = Depends(get_current_user),
):
    """Bookmarks a job posting for the current user with an immutable JD snapshot."""
    with Session(engine) as session:
        job = session.get(JobPosting, job_id)
        if not job:
            raise HTTPException(status_code=404, detail="Job posting not found.")
        existing = session.exec(
            select(SavedJob).where(
                SavedJob.user_id == current_user.id,
                SavedJob.job_posting_id == job_id,
            )
        ).first()
        if existing:
            if not existing.jd_snapshot:
                existing.jd_snapshot = _build_jd_snapshot(job)
                session.add(existing)
                session.commit()
                session.refresh(existing)
            return {"status": "saved", "id": existing.id, "job_id": job_id, "jd_snapshot": existing.jd_snapshot}
        sj = SavedJob(
            user_id=int(current_user.id or 0),
            job_posting_id=job_id,
            notes=notes,
            jd_snapshot=_build_jd_snapshot(job),
        )
        session.add(sj)
        try:
            session.commit()
        except IntegrityError:
            # Retries from concurrent tabs may race on the database uniqueness constraint.
            session.rollback()
            existing = session.exec(
                select(SavedJob).where(
                    SavedJob.user_id == current_user.id,
                    SavedJob.job_posting_id == job_id,
                )
            ).first()
            if existing is None:
                raise
            return {"status": "saved", "id": existing.id, "job_id": job_id, "jd_snapshot": existing.jd_snapshot}
        session.refresh(sj)
        return {"status": "saved", "id": sj.id, "job_id": job_id, "jd_snapshot": sj.jd_snapshot}


@router.delete("/jobs/{job_id}/save")
def remove_saved_job_bookmark(
    job_id: int,
    current_user: User = Depends(get_current_user),
):
    """Removes a bookmarked job for the current user."""
    with Session(engine) as session:
        existing = session.exec(
            select(SavedJob).where(
                SavedJob.user_id == current_user.id,
                SavedJob.job_posting_id == job_id,
            )
        ).first()
        if not existing:
            raise HTTPException(status_code=404, detail="Saved job bookmark not found.")
        session.delete(existing)
        session.commit()
        return {"status": "removed", "job_id": job_id}


class JobFeedbackRequest(BaseModel):
    action: str = Field(default="dismiss", description="'dismiss', 'irrelevant', or 'restore'")
    reason: Optional[str] = Field(
        default=None,
        description="irrelevant_role, too_senior, wrong_location, low_salary, already_applied, not_interested",
    )
    note: Optional[str] = None


@router.post("/jobs/{job_id}/feedback")
def submit_job_feedback(
    job_id: int,
    payload: JobFeedbackRequest,
    current_user: User = Depends(get_current_user),
):
    """Records per-user relevance feedback / dismissal without mutating the candidate's verified profile."""
    from ..db.models import UserJobMatch, utc_now

    with Session(engine) as session:
        job = session.get(JobPosting, job_id)
        if not job:
            raise HTTPException(status_code=404, detail="Job posting not found.")
        um = session.exec(
            select(UserJobMatch).where(
                UserJobMatch.user_id == current_user.id,
                UserJobMatch.job_posting_id == job_id,
            )
        ).first()
        if not um:
            um = UserJobMatch(
                user_id=int(current_user.id or 0),
                job_posting_id=job_id,
                suitability_score=0.0,
                match_score=0.0,
                match_tier=job.match_tier or "DIRECT",
                status="IGNORED",
            )
        act = (payload.action or "dismiss").strip().lower()
        mb = dict(um.match_breakdown or {})
        if act == "restore":
            um.is_ignored = False
            if um.status == "IGNORED":
                um.status = "STAGED"
            mb.pop("dismiss_reason", None)
            mb.pop("dismiss_note", None)
        else:
            um.is_ignored = True
            um.status = "IGNORED"
            mb["dismiss_reason"] = (payload.reason or "not_interested").strip().lower()
            if payload.note:
                mb["dismiss_note"] = payload.note.strip()[:400]
            mb["feedback_at"] = utc_now().isoformat()
        um.match_breakdown = mb
        session.add(um)
        session.commit()
        return {
            "status": "restored" if act == "restore" else "dismissed",
            "job_id": job_id,
            "is_ignored": um.is_ignored,
            "reason": mb.get("dismiss_reason"),
        }


@router.delete("/jobs/{job_id}/feedback")
def clear_job_feedback(
    job_id: int,
    current_user: User = Depends(get_current_user),
):
    """Restores a previously dismissed vacancy back into the user's feed."""
    return submit_job_feedback(
        job_id=job_id,
        payload=JobFeedbackRequest(action="restore"),
        current_user=current_user,
    )


def _to_saved_search_out(r: SavedSearch) -> SavedSearchOut:
    return SavedSearchOut(
        id=int(r.id or 0),
        user_id=r.user_id,
        name=r.name,
        filters=r.filters or {},
        notify_on_new=r.notify_on_new,
        last_run_at=r.last_run_at.isoformat() if r.last_run_at else None,
        created_at=r.created_at.isoformat() if r.created_at else "",
    )


def _to_notification_out(r: Notification) -> NotificationOut:
    return NotificationOut(
        id=int(r.id or 0),
        user_id=r.user_id,
        job_posting_id=r.job_posting_id,
        saved_search_id=r.saved_search_id,
        title=r.title,
        message=r.message,
        notification_type=r.notification_type,
        is_read=r.is_read,
        created_at=r.created_at.isoformat() if r.created_at else "",
    )


@router.get("/saved-searches", response_model=List[SavedSearchOut])
def list_saved_searches(current_user: User = Depends(get_current_user)):
    """Lists saved search filters for the current user."""
    with Session(engine) as session:
        rows = session.exec(
            select(SavedSearch)
            .where(SavedSearch.user_id == current_user.id)
            .order_by(col(SavedSearch.created_at).desc())
        ).all()
        return [_to_saved_search_out(r) for r in rows]


@router.post("/saved-searches", response_model=SavedSearchOut)
def create_saved_search(
    req: SavedSearchCreate,
    current_user: User = Depends(get_current_user),
):
    """Creates a saved search filter and alert rule for the current user."""
    with Session(engine) as session:
        row = SavedSearch(user_id=int(current_user.id or 0), name=req.name, filters=req.filters, notify_on_new=req.notify_on_new)
        session.add(row)
        session.commit()
        session.refresh(row)
        return _to_saved_search_out(row)


class SavedSearchDigestRequest(BaseModel):
    channels: Optional[List[str]] = None
    telegram_chat_id: Optional[str] = None
    min_score: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    include_all_vacancies: bool = True
    language: Optional[str] = Field(default=None, pattern="^(en|ka)$")
    dry_run: bool = False


class DigestSettingsUpdateRequest(BaseModel):
    telegram_chat_id: Optional[str] = Field(default=None, max_length=64)
    digest_channels: Optional[List[str]] = None
    channels: Optional[List[str]] = None
    digest_min_score: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    min_score: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    digest_language: Optional[str] = Field(default=None, pattern="^(en|ka)$")
    language: Optional[str] = Field(default=None, pattern="^(en|ka)$")


@router.get("/saved-searches/digest-settings")
def get_digest_settings(current_user: User = Depends(get_current_user)):
    """Returns persisted per-user daily digest preferences (Telegram chat ID, channels, min score, language)."""
    if current_user.id is None:
        raise HTTPException(status_code=401, detail="Authenticated user required.")
    with Session(engine) as session:
        u = session.get(User, current_user.id)
        if not u:
            raise HTTPException(status_code=404, detail="User not found.")
        channels = [c.strip().lower() for c in str(u.digest_channels or "").split(",") if c.strip()]
        min_sc = float(u.digest_min_score if u.digest_min_score is not None else 55.0)
        lang_val = u.digest_language or u.preferred_language or "en"
        return {
            "telegram_chat_id": u.telegram_chat_id or "",
            "channels": channels,
            "min_score": min_sc,
            "language": lang_val,
            "digest_channels": channels,
            "digest_min_score": min_sc,
            "digest_language": lang_val,
        }


@router.put("/saved-searches/digest-settings")
def update_digest_settings(
    req: DigestSettingsUpdateRequest,
    current_user: User = Depends(get_current_user),
):
    """Persists per-user Telegram Chat ID, channels, min match score threshold, and digest language to DB."""
    if current_user.id is None:
        raise HTTPException(status_code=401, detail="Authenticated user required.")
    allowed_ch = {"in_app", "email", "telegram"}
    eff_channels = req.digest_channels if req.digest_channels is not None else req.channels
    eff_min_score = req.digest_min_score if req.digest_min_score is not None else req.min_score
    eff_language = req.digest_language if req.digest_language is not None else req.language
    with Session(engine) as session:
        u = session.get(User, current_user.id)
        if not u:
            raise HTTPException(status_code=404, detail="User not found.")
        if req.telegram_chat_id is not None:
            from ..services.chat_link import check_bound
            check_bound(u, req.telegram_chat_id)
            if req.telegram_chat_id.strip():
                u.telegram_chat_id = req.telegram_chat_id.strip()
        if eff_channels is not None:
            clean_ch = [c.strip().lower() for c in eff_channels if c.strip().lower() in allowed_ch]
            u.digest_channels = ",".join(dict.fromkeys(clean_ch))
        if eff_min_score is not None:
            u.digest_min_score = float(eff_min_score)
        if eff_language is not None:
            u.digest_language = eff_language
            u.preferred_language = eff_language
        session.add(u)
        session.commit()
        session.refresh(u)
        saved_channels = [c for c in str(u.digest_channels or "").split(",") if c]
        saved_min_score = float(u.digest_min_score)
        return {
            "status": "updated",
            "telegram_chat_id": u.telegram_chat_id or "",
            "channels": saved_channels,
            "min_score": saved_min_score,
            "language": u.digest_language,
            "digest_channels": saved_channels,
            "digest_min_score": saved_min_score,
            "digest_language": u.digest_language,
        }


@router.get("/saved-searches/digest-schedule")
def get_digest_schedule_status(current_user: User = Depends(get_current_user)):
    """Returns the daily 09:00 AM digest schedule & delivery history for the current user."""
    from ..services.digest_service import get_user_digest_status

    if current_user.id is None:
        raise HTTPException(status_code=401, detail="Authenticated user required.")
    return get_user_digest_status(current_user.id)


class DeliveryReview(BaseModel):
    day: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    channel: Literal["in_app", "email", "telegram"]
    received: bool


@router.post("/saved-searches/reconcile")
def review_delivery(payload: DeliveryReview, current_user: User = Depends(get_current_user)):
    from ..services.delivery_claims import reconcile
    if current_user.id is None or not reconcile(current_user.id, payload.day, payload.channel, payload.received):
        raise HTTPException(409, "This delivery is no longer awaiting review.")
    return {"status": "confirmed" if payload.received else "retry"}


@router.post("/saved-searches/send-digest")
def send_saved_search_digest(
    req: Optional[SavedSearchDigestRequest] = None,
    current_user: User = Depends(get_current_user),
):
    """Evaluates fresh (non-sent) vacancies or saved searches and dispatches via in-app, HTML email, and/or Telegram HTML."""
    from ..services.digest_service import dispatch_saved_search_digest

    body = req or SavedSearchDigestRequest()
    from ..services.chat_link import check_bound
    check_bound(current_user, body.telegram_chat_id)
    return dispatch_saved_search_digest(
        current_user,
        channels=body.channels,
        telegram_chat_id=body.telegram_chat_id,
        allow_global_telegram_fallback=False,
        min_score=body.min_score,
        include_all_vacancies=body.include_all_vacancies,
        language=body.language,
        dry_run=body.dry_run,
    )


@router.post("/saved-searches/send-digest/telegram")
def send_telegram_digest_now(
    req: Optional[SavedSearchDigestRequest] = None,
    current_user: User = Depends(get_current_user),
):
    """Dispatches digest strictly to Telegram."""
    from ..services.digest_service import dispatch_saved_search_digest

    body = req or SavedSearchDigestRequest()
    from ..services.chat_link import check_bound
    check_bound(current_user, body.telegram_chat_id)
    return dispatch_saved_search_digest(
        current_user,
        channels=["telegram"],
        telegram_chat_id=body.telegram_chat_id,
        allow_global_telegram_fallback=False,
        min_score=body.min_score,
        include_all_vacancies=body.include_all_vacancies,
        language=body.language,
        dry_run=body.dry_run,
    )


@router.post("/saved-searches/send-digest/email")
def send_email_digest_now(
    req: Optional[SavedSearchDigestRequest] = None,
    current_user: User = Depends(get_current_user),
):
    """Dispatches digest strictly to Email/Gmail."""
    from ..services.digest_service import dispatch_saved_search_digest

    body = req or SavedSearchDigestRequest()
    from ..services.chat_link import check_bound
    check_bound(current_user, body.telegram_chat_id)
    return dispatch_saved_search_digest(
        current_user,
        channels=["email"],
        telegram_chat_id=body.telegram_chat_id,
        allow_global_telegram_fallback=False,
        min_score=body.min_score,
        include_all_vacancies=body.include_all_vacancies,
        language=body.language,
        dry_run=body.dry_run,
    )


@router.delete("/saved-searches/{search_id}")
def delete_saved_search(
    search_id: int,
    current_user: User = Depends(get_current_user),
):
    """Deletes a saved search after verifying ownership."""
    with Session(engine) as session:
        row = session.get(SavedSearch, search_id)
        if not row:
            raise HTTPException(status_code=404, detail="Saved search not found.")
        if row.user_id != current_user.id:
            raise HTTPException(status_code=403, detail="Forbidden: saved search belongs to another user.")
        session.delete(row)
        session.commit()
        return {"status": "deleted", "id": search_id}


@router.get("/notifications", response_model=List[NotificationOut])
def list_notifications(current_user: User = Depends(get_current_user)):
    """Lists job match notifications for the current user."""
    with Session(engine) as session:
        rows = session.exec(
            select(Notification)
            .where(Notification.user_id == current_user.id)
            .order_by(col(Notification.created_at).desc())
            .limit(50)
        ).all()
        return [_to_notification_out(r) for r in rows]


@router.patch("/notifications/{notif_id}/read", response_model=NotificationOut)
def mark_notification_read(
    notif_id: int,
    current_user: User = Depends(get_current_user),
):
    """Marks a notification as read after verifying ownership."""
    with Session(engine) as session:
        row = session.get(Notification, notif_id)
        if not row:
            raise HTTPException(status_code=404, detail="Notification not found.")
        if row.user_id != current_user.id:
            raise HTTPException(status_code=403, detail="Forbidden: notification belongs to another user.")
        row.is_read = True
        session.add(row)
        session.commit()
        session.refresh(row)
        return _to_notification_out(row)


@router.post("/admin/backup")
def create_database_backup(current_user: User = Depends(get_current_admin)):
    """Creates a hot atomic SQLite database backup with SHA-256 verification (Admin only)."""
    return backup_service.create_backup(reason="api")


@router.get("/admin/backups")
def list_database_backups(current_user: User = Depends(get_current_admin)):
    """Lists available database backup snapshots (Admin only)."""
    return {"backups": backup_service.list_backups()}


@router.post("/salary/estimate")
def estimate_job_salary(
    req: SalaryEstimateRequest,
    current_user: User = Depends(get_current_user),
):
    """Estimates or extracts salary range without asking the user for input."""
    return salary_service.estimate_salary(
        title=req.title,
        description=req.description,
        market=req.market,
        portal=req.portal,
    )


@router.post("/jobs/{job_id}/prepare-email-package")
def prepare_job_email_package(
    job_id: int,
    cv_language: str = Query("auto"),
    create_draft: bool = Query(True),
    attachment_format: Literal["pdf", "docx", "both"] = Query("pdf"),
    force_new_draft: bool = Query(False),
    current_user: User = Depends(get_current_user),
):
    """
    Prepares a complete tailored PDF + Word (.docx) CV, crisp direct-email pitch (`email_body`),
    portal Cover Letter, and clean Subject line, records document ownership, and creates or reuses
    an idempotent Gmail Draft with PDF attached by default (skipping drafts when recipient is empty).
    """
    from ..db.models import ApplicationRecord, UserJobMatch
    from ..services.cv_generator_service import cv_generator_service
    from ..services.gmail_service import gmail_service

    init_db()
    with Session(engine) as session:
        job = session.get(JobPosting, job_id)
        if not job:
            raise HTTPException(status_code=404, detail="Vacancy not found")

        owner = current_user.email if current_user.email != "guest@talentflow.local" else None
        bookmark = session.exec(select(SavedJob).where(
            SavedJob.user_id == current_user.id, SavedJob.job_posting_id == job_id,
        )).first()
        snapshot = (bookmark.jd_snapshot if bookmark else None) or _build_jd_snapshot(job)
        pkg = cv_generator_service.prepare_email_application_package(
            job_title=snapshot.get("title", job.title),
            company=snapshot.get("company", job.company),
            description=snapshot.get("description_raw", ""),
            portal=snapshot.get("portal", job.portal),
            target_email=snapshot.get("target_email"),
            email_subject_template=snapshot.get("email_subject"),
            cv_language=cv_language,
            cv_style="tailored",
            owner_email=owner,
            user_id=current_user.id,
        )

        user_gen_dir = user_generated_resumes_dir(current_user.id)
        for fname_key in ("pdf_filename", "docx_filename", "cv_filename"):
            fname_val = pkg.get(fname_key)
            if fname_val:
                record_candidate_document(
                    user_id=current_user.id,
                    filename=fname_val,
                    file_path=user_gen_dir / fname_val,
                    doc_type="generated_email_cv",
                    target_company=job.company,
                    target_role=job.title,
                )

        attachment_paths: List[str] = []
        default_attached_names: List[str] = []
        if attachment_format in ("pdf", "both") and pkg.get("pdf_filename"):
            attachment_paths.append(str(pkg.get("pdf_path") or pkg["pdf_filename"]))
            default_attached_names.append(str(pkg["pdf_filename"]))
        if attachment_format in ("docx", "both") and pkg.get("docx_filename"):
            attachment_paths.append(str(pkg.get("docx_path") or pkg["docx_filename"]))
            default_attached_names.append(str(pkg["docx_filename"]))
        if not attachment_paths and pkg.get("docx_filename"):
            attachment_paths.append(str(pkg.get("docx_path") or pkg["docx_filename"]))
            default_attached_names.append(str(pkg["docx_filename"]))

        recipient_clean = str(pkg.get("recipient_email") or "").strip()
        email_draft_body = str(pkg.get("email_body") or pkg.get("cover_letter") or "").strip()

        user_match = (
            session.exec(
                select(UserJobMatch).where(
                    UserJobMatch.user_id == current_user.id,
                    UserJobMatch.job_posting_id == job_id,
                )
            ).first()
            if current_user.id is not None
            else None
        )
        app_rec = (
            session.exec(
                select(ApplicationRecord).where(
                    ApplicationRecord.user_id == current_user.id,
                    ApplicationRecord.job_posting_id == job_id,
                )
            ).first()
            if current_user.id is not None
            else None
        )
        from hashlib import sha256
        manifest = [{"filename": path.name, "sha256": sha256(path.read_bytes()).hexdigest()}
                    for raw in attachment_paths
                    if (path := gmail_service._resolve_safe_attachment_path(raw, user_id=current_user.id))]
        pkg["attachment_manifest"] = manifest
        fingerprint = gmail_service.draft_signature(
            current_user.id, job_id, recipient_clean, pkg["subject"], email_draft_body, attachment_paths,
        )
        metadata = (user_match.match_breakdown or {}) if user_match else {}
        if not metadata.get("gmail_draft_id") and app_rec and isinstance(app_rec.screening_answers, dict):
            metadata = app_rec.screening_answers
        existing_draft_id = str(metadata.get("gmail_draft_id") or "") if (
            fingerprint and fingerprint == metadata.get("gmail_signature")
        ) else ""

        draft_res: Dict[str, Any] = {
            "draft_created": False,
            "draft_id": existing_draft_id or None,
            "attached_files": default_attached_names,
            "drafts_url": "https://mail.google.com/mail/u/0/#drafts" if existing_draft_id else None,
            "mode_used": "skipped_no_recipient" if (create_draft and not recipient_clean) else "skipped",
            "error": None,
        }
        if create_draft and recipient_clean:
            if existing_draft_id and not force_new_draft:
                pkg["draft_attachment_manifest"] = metadata.get("gmail_manifest")
                pkg["draft_files_changed"] = manifest != metadata.get("gmail_manifest")
                draft_res = {
                    "draft_created": True,
                    "draft_id": existing_draft_id,
                    "attached_files": metadata.get("gmail_files", default_attached_names),
                    "drafts_url": "https://mail.google.com/mail/u/0/#drafts",
                    "mode_used": "reused_existing_draft",
                    "error": None,
                }
            else:
                draft_res = gmail_service.create_gmail_draft(
                    recipient_email=recipient_clean,
                    subject=pkg["subject"],
                    body_text=email_draft_body,
                    attachment_paths=attachment_paths,
                    user=current_user,
                )
                new_draft_id = str(draft_res.get("draft_id") or "").strip()
                if new_draft_id:
                    receipt = {"gmail_draft_id": new_draft_id, "gmail_signature": fingerprint,
                               "gmail_manifest": manifest, "gmail_recipient": recipient_clean, "gmail_subject": pkg["subject"],
                               "gmail_files": draft_res.get("attached_files", [])}
                    if user_match is not None:
                        user_match.match_breakdown = {**(user_match.match_breakdown or {}), **receipt}
                        session.add(user_match)
                    if app_rec is not None:
                        prev_sa = dict(app_rec.screening_answers) if isinstance(app_rec.screening_answers, dict) else {}
                        prev_sa.update(receipt)
                        app_rec.screening_answers = prev_sa
                        session.add(app_rec)
                    session.commit()

        pkg["attachment_format"] = attachment_format
        pkg["gmail_draft_saved"] = bool(draft_res.get("draft_created"))
        pkg["gmail_draft_id"] = draft_res.get("draft_id")
        pkg["gmail_drafts_url"] = draft_res.get("drafts_url")
        pkg["attached_files"] = draft_res.get("attached_files", default_attached_names)
        pkg["draft_mode_used"] = draft_res.get("mode_used")
        pkg["draft_error"] = draft_res.get("error")
        return pkg


@router.get("/analytics/candidate")
def get_candidate_analytics(current_user: User = Depends(get_current_user)):
    """
    Real SQL-computed candidate funnel analytics, match tier summary, and profile completeness check.
    """
    from ..db.models import UserJobMatch, ApplicationTracker, InterviewRound, CVVersion

    init_db()
    owner = current_user.email if current_user.email != "guest@talentflow.local" else None
    uid = current_user.id if owner else None
    profile = ground_truth_store.get_profile_record(owner_email=owner, user_id=uid)
    gt = ground_truth_store.get_data(owner_email=owner, user_id=uid)
    cand = gt.get("candidate") or {}
    ps = (profile.parsed_skills or {}) if profile else {}

    checks = {
        "full_name": bool((cand.get("full_name") or "").strip() and cand.get("full_name") != "Candidate"),
        "email": bool((cand.get("email") or "").strip()),
        "phone": bool((cand.get("phone") or "").strip()),
        "location": bool(isinstance(cand.get("location"), dict) and (cand["location"].get("city") or cand["location"].get("country"))),
        "skills": bool((gt.get("skills") or {}).get("core")),
        "work_history": bool(gt.get("work_history")),
        "education": bool(gt.get("education")),
        "links": bool(isinstance(cand.get("links"), dict) and (cand["links"].get("linkedin") or cand["links"].get("github") or cand["links"].get("portfolio"))),
    }
    missing_fields = [k for k, ok in checks.items() if not ok]
    completeness_pct = int(round((sum(1 for ok in checks.values() if ok) / len(checks)) * 100))

    with Session(engine) as session:
        matching_jobs: List[Any]
        matching_job_postings: List[JobPosting]
        if uid is not None:
            matched_pairs = session.exec(
                select(UserJobMatch, JobPosting)
                .join(JobPosting, col(JobPosting.id) == col(UserJobMatch.job_posting_id))
                .where(UserJobMatch.user_id == uid)
            ).all()
            matching_jobs = [m for m, _ in matched_pairs if m.status != "FILTERED_OUT"]
            matching_job_postings = [j for m, j in matched_pairs if m.status != "FILTERED_OUT"]
            ready_to_apply = sum(1 for m in matching_jobs if float(m.suitability_score or 0) >= 75.0)
        else:
            jobs = list(
                session.exec(
                    select(JobPosting).where(JobPosting.status != "FILTERED_OUT")
                ).all()
            )
            matching_jobs = list(jobs)
            matching_job_postings = jobs
            ready_to_apply = sum(1 for j in jobs if float(j.suitability_score or 0) >= 75.0)

        tier_counts: Dict[str, int] = {"DIRECT": 0, "ADJACENT": 0, "PUBLIC_INTERNSHIP": 0}
        for row in matching_jobs:
            t = str(getattr(row, "match_tier", None) or "DIRECT")
            tier_counts[t] = tier_counts.get(t, 0) + 1

        remote_b2b_count = 0
        local_ge_count = 0
        for jp in matching_job_postings:
            ginfo = posting_policy(jp.model_dump())
            if ginfo["contract_mode"] == "GE_LOCAL":
                local_ge_count += 1
            elif ginfo["contract_mode"] == "REMOTE_B2B" and ginfo["georgia_eligible"]:
                remote_b2b_count += 1

        saved_count = len(
            session.exec(
                select(SavedJob).where(SavedJob.user_id == current_user.id)
            ).all()
        )
        apps = session.exec(
            select(ApplicationTracker).where(
                ApplicationTracker.user_id == current_user.id,
                ApplicationTracker.is_deleted == False,  # noqa: E712
            )
        ).all()
        app_status_counts: Dict[str, int] = {}
        for a in apps:
            app_status_counts[a.status] = app_status_counts.get(a.status, 0) + 1

        upcoming_interviews = session.exec(
            select(InterviewRound)
            .where(InterviewRound.user_id == current_user.id)
            .order_by(col(InterviewRound.scheduled_at).asc())
        ).all()
        cv_versions_count = len(
            session.exec(
                select(CVVersion).where(CVVersion.user_id == current_user.id)
            ).all()
        )

    applied_count = sum(
        v for k, v in app_status_counts.items()
        if k in ("APPLIED", "HR_SCREEN", "TECH_INTERVIEW", "FINAL_ROUND", "OFFER", "Applied", "Interviewing", "Technical Interview", "Offer")
    )
    interview_count = sum(
        v for k, v in app_status_counts.items()
        if k in ("HR_SCREEN", "TECH_INTERVIEW", "FINAL_ROUND", "OFFER", "Interviewing", "Technical Interview", "Offer")
    )
    offer_count = sum(v for k, v in app_status_counts.items() if k in ("OFFER", "Offer"))

    return {
        "profile_uploaded": _is_profile_uploaded_for_user(profile, current_user.email),
        "completeness_score": completeness_pct,
        "missing_fields": missing_fields,
        "detected_industry": ps.get("detected_industry") or "Not detected yet",
        "primary_role": ps.get("primary_role") or (cand.get("headline") or ""),
        "matching_jobs_count": len(matching_jobs),
        "remote_b2b_matches_count": remote_b2b_count,
        "local_georgia_matches_count": local_ge_count,
        "ready_to_apply_count": ready_to_apply,
        "tier_breakdown": tier_counts,
        "saved_jobs_count": saved_count,
        "active_applications_count": len(apps),
        "applied_count": applied_count,
        "interviews_count": interview_count,
        "offers_count": offer_count,
        "cv_versions_count": cv_versions_count,
        "response_rate_pct": round((interview_count / applied_count) * 100.0, 1) if applied_count > 0 else 0.0,
        "applications_by_status": app_status_counts,
        "upcoming_interviews": [
            {
                "id": ir.id,
                "application_id": ir.application_id,
                "round_type": ir.round_type,
                "scheduled_at": ir.scheduled_at.isoformat() if ir.scheduled_at else None,
                "interviewer": getattr(ir, "interviewer", None),
            }
            for ir in upcoming_interviews[:5]
        ],
    }
