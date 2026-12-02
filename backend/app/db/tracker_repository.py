import csv
import io
import json
import logging
import re
import uuid
from typing import List, Optional, Dict
from sqlmodel import Session, select, delete

from .database import engine, init_db
from .models import (
    JobPosting,
    ApplicationRecord,
    ApplicationTracker,
    ApplicationEvent,
    utc_now,
    ApplicationItem,
    ApplicationCreate,
    ApplicationUpdate,
    TrackerAnalyticsResponse,
)
from datetime import UTC

logger = logging.getLogger(__name__)

UI_TO_DB_STATUS = {
    "Discovered": "DISCOVERED",
    "Interested": "INTERESTED",
    "Shortlisted": "SHORTLISTED",
    "Saved": "SAVED",
    "Preparing": "PREPARING",
    "Preparing Application": "PREPARING",
    "Ready to Apply": "READY_TO_APPLY",
    "Applied": "APPLIED",
    "Submitted": "APPLIED",
    "Assessment": "ASSESSMENT",
    "Assessment / Case": "ASSESSMENT",
    "HR Screening": "HR_SCREEN",
    "Interview": "HR_SCREEN",
    "Interviewing": "HR_SCREEN",
    "Technical Interview": "TECH_INTERVIEW",
    "Technical / Role Interview": "TECH_INTERVIEW",
    "Final Interview": "FINAL_INTERVIEW",
    "Cultural Fit / Final Round": "FINAL_INTERVIEW",
    "Offer": "OFFER",
    "Rejected": "REJECTED",
    "Withdrawn": "WITHDRAWN",
}

DB_TO_UI_STATUS = {
    "DISCOVERED": "Discovered",
    "STAGED": "Discovered",
    "INTERESTED": "Interested",
    "SHORTLISTED": "Shortlisted",
    "SAVED": "Saved",
    "Saved": "Saved",
    "PREPARING": "Preparing",
    "READY_TO_APPLY": "Ready to Apply",
    "SUBMITTED": "Applied",
    "APPLIED": "Applied",
    "ASSESSMENT": "Assessment / Case",
    "HR_SCREEN": "HR Screening",
    "INTERVIEW": "HR Screening",
    "TECH_INTERVIEW": "Technical / Role Interview",
    "FINAL_INTERVIEW": "Cultural Fit / Final Round",
    "OFFER": "Offer",
    "REJECTED": "Rejected",
    "WITHDRAWN": "Withdrawn",
}


class TrackerRepository:
    """
    Pure SQLModel repository replacing legacy tracker_store.py.
    Eliminates N+1 queries via single LEFT OUTER JOIN, enforces multi-user ownership,
    logs ApplicationEvent audit history, and provides pipeline analytics & CSV/JSON export.
    """

    def __init__(self):
        init_db()

    def _ownership_matches(
        self,
        row_user_id: Optional[int],
        user_id: Optional[int],
        is_guest: bool = False,
    ) -> bool:
        """Strictly requires matching non-null user_id ownership (never grants access to user_id=None rows)."""
        del is_guest
        return user_id is not None and row_user_id is not None and row_user_id == user_id

    def _record_to_item(
        self,
        rec: ApplicationRecord,
        job: Optional[JobPosting],
        app_tracker: Optional[ApplicationTracker] = None,
    ) -> ApplicationItem:
        ui_status = DB_TO_UI_STATUS.get(rec.submission_status, rec.submission_status or "Discovered")
        score = (
            int(round(job.suitability_score))
            if job and job.suitability_score is not None and job.suitability_score > 0
            else None
        )
        salary_str = None
        if job and job.salary_min and job.salary_max:
            salary_str = f"{int(job.salary_min):,}–{int(job.salary_max):,} {job.salary_currency or 'USD'}"
        effective_salary_display = (
            salary_str
            or rec.salary_offered
            or rec.submitted_salary
            or (app_tracker.salary_offered if app_tracker else None)
            or (app_tracker.salary_expected if app_tracker else None)
        )
        snap = dict(app_tracker.jd_snapshot) if app_tracker and isinstance(app_tracker.jd_snapshot, dict) else {}
        if not snap.get("document_snapshot") and isinstance(rec.screening_answers, dict) and rec.screening_answers.get("_document_snapshot"):
            snap["document_snapshot"] = rec.screening_answers["_document_snapshot"]
        interview_dt = rec.interview_date.strftime("%Y-%m-%d %H:%M") if rec.interview_date else None
        company_val = (app_tracker.company_name if app_tracker and app_tracker.company_name else None) or (job.company if job else None) or snap.get("company") or "Hiring Company"
        role_val = (app_tracker.job_title if app_tracker and app_tracker.job_title else None) or (job.title if job else None) or snap.get("title") or "Specialist"
        portal_val = (app_tracker.portal if app_tracker and app_tracker.portal else None) or (job.portal if job else None) or snap.get("portal") or "generic"
        url_val = (app_tracker.job_url if app_tracker and app_tracker.job_url else None) or (job.url if job else None) or snap.get("url") or ""
        return ApplicationItem(
            id=f"app-{rec.id}",
            user_id=rec.user_id,
            company=company_val,
            role=role_val,
            portal=portal_val,
            url=url_val,
            status=ui_status,
            match_score=score,
            ats_score=score,
            recruiter_score=score,
            salary_estimate=effective_salary_display,
            salary_expected=rec.submitted_salary or (app_tracker.salary_expected if app_tracker else None),
            salary_offered=rec.salary_offered or (app_tracker.salary_offered if app_tracker else None),
            interview_date=interview_dt,
            follow_up_date=rec.follow_up_date or (app_tracker.follow_up_date if app_tracker else None),
            recruiter_name=rec.recruiter_name or (app_tracker.recruiter_name if app_tracker else None),
            recruiter_email=rec.recruiter_email or (app_tracker.recruiter_email if app_tracker else None),
            company_reviews=None,
            jd_snapshot=snap or None,
            cv_pdf_url=rec.custom_cv_path or rec.cv_pdf_path or None,
            cv_version_id=rec.cv_version_id or (app_tracker.cv_version_id if app_tracker else None),
            calendar_event_id=app_tracker.calendar_event_id if app_tracker else None,
            prep_calendar_event_id=app_tracker.prep_calendar_event_id if app_tracker else None,
            rejection_stage=app_tracker.rejection_stage if app_tracker else None,
            rejection_reason=app_tracker.rejection_reason if app_tracker else None,
            offer_details=app_tracker.offer_details if app_tracker else None,
            cover_letter_text=rec.cover_letter or rec.cover_letter_text or None,
            variant_used="tailored",
            applied_date=rec.applied_at.strftime("%Y-%m-%d") if rec.applied_at else None,
            updated_at=rec.updated_at.isoformat() if rec.updated_at else None,
            outcome=rec.outcome,
            notes=rec.interview_notes if rec.interview_notes is not None else (rec.cover_letter_text or (job.match_rationale if job else "")),
        )

    def _reconcile_orphaned_trackers(self, session: Session, user_id: int) -> None:
        """Backfills missing ApplicationRecord rows for legacy extension-logged ApplicationTracker entries."""
        trackers = session.exec(
            select(ApplicationTracker).where(
                ApplicationTracker.user_id == user_id,
                ApplicationTracker.is_deleted == False,
            )
        ).all()
        if not trackers:
            return
        existing_records = session.exec(
            select(ApplicationRecord).where(ApplicationRecord.user_id == user_id)
        ).all()
        rec_ids = {r.id for r in existing_records if r.id is not None}
        rec_job_ids = {r.job_posting_id for r in existing_records if r.job_posting_id is not None}
        changed = False

        for tr in trackers:
            if tr.id in rec_ids or (tr.job_posting_id is not None and tr.job_posting_id in rec_job_ids):
                continue
            url = (tr.job_url or "").strip() or f"https://portal.local/ext-{tr.id}"
            job = session.exec(select(JobPosting).where(JobPosting.url == url)).first()
            if not job:
                job = JobPosting(
                    user_id=user_id,
                    portal=tr.portal or "custom",
                    external_id=f"ext-{tr.id}-{uuid.uuid4().hex[:6]}",
                    title=tr.job_title or "Specialist",
                    company=tr.company_name or "Hiring Company",
                    url=url,
                    market="GE" if (tr.portal or "") in ("jobs.ge", "hr.ge", "headhunter.ge", "hr.gov.ge") else "INT_REMOTE",
                    is_remote=False,
                    language_requirements=["English"],
                    description_raw="",
                    suitability_score=0.0,
                    match_score=0.0,
                    match_rationale="Logged via Chrome Extension",
                    status="STAGED",
                )
                session.add(job)
                session.flush()
            tr.job_posting_id = job.id
            cv_url = (tr.cv_pdf_path or "").strip()
            if cv_url and not cv_url.startswith("/"):
                cv_url = f"/api/resumes/generated/{cv_url}"
            rec_id = tr.id if (tr.id is not None and session.get(ApplicationRecord, tr.id) is None) else None
            rec = ApplicationRecord(
                id=rec_id,
                user_id=user_id,
                job_id=job.id,
                job_posting_id=job.id,
                cv_pdf_path=cv_url,
                custom_cv_path=cv_url,
                cover_letter=tr.cover_letter_text or "",
                cover_letter_text=tr.cover_letter_text or "",
                salary_offered=tr.salary_offered,
                submission_status=UI_TO_DB_STATUS.get(tr.status or "APPLIED", (tr.status or "APPLIED").upper()),
                applied_at=tr.applied_at or utc_now(),
                updated_at=tr.updated_at or utc_now(),
            )
            session.add(rec)
            session.add(tr)
            changed = True

        if changed:
            session.commit()

    def upsert_external_application(
        self,
        *,
        user_id: int,
        company_name: str,
        job_title: str,
        job_url: str,
        portal: str = "custom",
        status: str = "APPLIED",
        salary_offered: Optional[str] = None,
        cv_pdf_path: Optional[str] = None,
        cover_letter_text: Optional[str] = None,
        match_score: Optional[int] = None,
    ) -> Dict[str, object]:
        """Atomically creates or updates both ApplicationRecord and ApplicationTracker for Chrome Extension logs."""
        allowed_statuses = {"SAVED", "STAGED", "APPLIED", "HR_SCREEN", "TECH_INTERVIEW", "FINAL_INTERVIEW", "FINAL_ROUND", "OFFER", "REJECTED"}
        clean_status = status.strip().upper() if status else "APPLIED"
        if clean_status == "FINAL_ROUND":
            clean_status = "FINAL_INTERVIEW"
        target_status = clean_status if clean_status in allowed_statuses else "APPLIED"
        clean_url = job_url.strip()
        clean_company = company_name.strip() or "Hiring Company"
        clean_title = job_title.strip() or "Specialist"
        normalized_cv = (cv_pdf_path or "").strip()
        if normalized_cv and not normalized_cv.startswith("/"):
            normalized_cv = f"/api/resumes/generated/{normalized_cv}"

        with Session(engine) as session:
            self._reconcile_orphaned_trackers(session, user_id)
            canon_url = self._canonical_url_key(clean_url)
            canon_cr = self._canonical_company_role_key(clean_company, clean_title)
            existing_tracker = self._find_active_tracker_duplicate(session, user_id, canon_url, canon_cr)
            if existing_tracker:
                prev_status = existing_tracker.status
                existing_tracker.company_name = clean_company
                existing_tracker.job_title = clean_title
                existing_tracker.status = target_status
                existing_tracker.salary_offered = salary_offered or existing_tracker.salary_offered
                existing_tracker.cv_pdf_path = normalized_cv or existing_tracker.cv_pdf_path
                existing_tracker.cover_letter_text = cover_letter_text or existing_tracker.cover_letter_text
                if target_status == "APPLIED" and existing_tracker.applied_at is None:
                    existing_tracker.applied_at = utc_now()
                existing_tracker.updated_at = utc_now()
                session.add(existing_tracker)

                rec = session.get(ApplicationRecord, existing_tracker.id) if existing_tracker.id else None
                if rec and rec.user_id == user_id:
                    rec.submission_status = target_status
                    rec.salary_offered = salary_offered or rec.salary_offered
                    if normalized_cv:
                        rec.cv_pdf_path = normalized_cv
                        rec.custom_cv_path = normalized_cv
                    if cover_letter_text:
                        rec.cover_letter = cover_letter_text
                        rec.cover_letter_text = cover_letter_text
                    if target_status == "APPLIED" and rec.applied_at is None:
                        rec.applied_at = utc_now()
                    rec.updated_at = utc_now()
                    session.add(rec)
                    if prev_status != target_status and rec.id is not None:
                        session.add(
                            ApplicationEvent(
                                application_id=rec.id,
                                user_id=user_id,
                                from_status=prev_status,
                                to_status=target_status,
                                event_type="status_changed",
                                note=f"Updated from Chrome Extension ({prev_status} -> {target_status})",
                            )
                        )
                session.commit()
                return {
                    "status": "updated",
                    "application_id": f"app-{existing_tracker.id}",
                    "tracker_id": existing_tracker.id,
                    "company_name": existing_tracker.company_name,
                    "job_title": existing_tracker.job_title,
                    "tracker_status": target_status,
                }

        created = self.create(
            ApplicationCreate(
                company=clean_company,
                role=clean_title,
                portal=portal or "custom",
                url=clean_url,
                status=DB_TO_UI_STATUS.get(target_status, target_status),
                match_score=match_score,
                salary_offered=salary_offered,
                cv_pdf_url=normalized_cv or None,
                cover_letter_text=cover_letter_text,
            ),
            user_id=user_id,
        )
        return {
            "status": "created",
            "application_id": created.id,
            "tracker_id": int(created.id.replace("app-", "")) if created.id.startswith("app-") else None,
            "company_name": created.company,
            "job_title": created.role,
            "tracker_status": target_status,
        }

    def reconcile_all_orphaned_trackers(self) -> int:
        """Startup one-shot backfill for any legacy extension-logged ApplicationTracker rows missing ApplicationRecord."""
        with Session(engine) as session:
            uids = {
                uid
                for uid in session.exec(
                    select(ApplicationTracker.user_id).where(
                        ApplicationTracker.user_id.is_not(None),
                        ApplicationTracker.is_deleted == False,
                    )
                ).all()
                if uid is not None
            }
            for uid in uids:
                self._reconcile_orphaned_trackers(session, int(uid))
            return len(uids)

    @staticmethod
    def _canonical_url_key(url: Optional[str]) -> str:
        raw = (url or "").strip().lower()
        if not raw or "portal.local/" in raw:
            return ""
        raw = re.sub(r"^https?://(?:www\.)?", "", raw).rstrip("/")
        # Normalize jobs.ge /ge/ vs /en/ variants of the same job ID
        m_jge = re.search(r"jobs\.ge/(?:ge|en)/?\?.*?\bid=(\d+)", raw)
        if m_jge:
            return f"jobs.ge/id={m_jge.group(1)}"
        return raw

    @staticmethod
    def _canonical_company_role_key(company: Optional[str], role: Optional[str]) -> str:
        c = re.sub(r"\b(?:ltd|llc|jsc|inc|corp|gmbh|შპს|სს)\b", "", (company or "").lower())
        c = re.sub(r"[^a-z0-9\u10A0-\u10FF]+", " ", c).strip()
        r = re.sub(r"[^a-z0-9\u10A0-\u10FF]+", " ", (role or "").lower()).strip()
        if not c or not r or c in ("hiring company", "unknown", "company", "employer"):
            return ""
        return f"{c}||{r}"

    @staticmethod
    def _stage_rank(status: Optional[str]) -> int:
        order = {
            "DISCOVERED": 1, "Discovered": 1, "SAVED": 1, "Saved": 1, "STAGED": 1,
            "APPLIED": 2, "SUBMITTED": 2, "Applied": 2,
            "ASSESSMENT": 3, "Assessment": 3,
            "HR_SCREEN": 4, "HR Screening": 4, "INTERVIEW": 4, "Interviewing": 4,
            "TECH_INTERVIEW": 5, "Technical Interview": 5,
            "FINAL_INTERVIEW": 6, "FINAL_ROUND": 6, "Final Interview": 6,
            "OFFER": 7, "Offer": 7,
            "REJECTED": 7, "Rejected": 7,
        }
        return order.get(str(status or ""), 0)

    def _find_active_tracker_duplicate(
        self,
        session: Session,
        user_id: int,
        canon_url: str,
        canon_cr: str,
    ) -> Optional[ApplicationTracker]:
        rows = session.exec(
            select(ApplicationTracker)
            .where(
                ApplicationTracker.user_id == user_id,
                ApplicationTracker.is_deleted == False,
            )
            .order_by(ApplicationTracker.updated_at.desc())
        ).all()
        for row in rows:
            if canon_url and self._canonical_url_key(row.job_url) == canon_url:
                return row
            if canon_cr and self._canonical_company_role_key(row.company_name, row.job_title) == canon_cr:
                return row
        return None

    @staticmethod
    def _resolve_tracker_for_record(
        session: Session,
        rec: ApplicationRecord,
    ) -> Optional[ApplicationTracker]:
        """Resolves the matching per-user ApplicationTracker by primary key or (user_id, job_posting_id)."""
        if rec.id is not None:
            direct = session.get(ApplicationTracker, rec.id)
            if direct and direct.user_id == rec.user_id and not direct.is_deleted:
                return direct
        if rec.user_id is not None and rec.job_posting_id is not None:
            return session.exec(
                select(ApplicationTracker)
                .where(
                    ApplicationTracker.user_id == rec.user_id,
                    ApplicationTracker.job_posting_id == rec.job_posting_id,
                    ApplicationTracker.is_deleted == False,
                )
                .order_by(ApplicationTracker.updated_at.desc())
            ).first()
        return None

    def get_all(
        self,
        user_id: Optional[int] = None,
        is_guest: bool = False,
    ) -> List[ApplicationItem]:
        """Fetches all application records, JobPostings, and per-user ApplicationTracker metadata with zero N+1 queries."""
        del is_guest
        if user_id is None:
            return []
        with Session(engine) as session:
            pairs = session.exec(
                select(ApplicationRecord, JobPosting)
                .outerjoin(JobPosting, ApplicationRecord.job_posting_id == JobPosting.id)
                .where(
                    ApplicationRecord.user_id == user_id,
                    ApplicationRecord.submission_status != "DELETED",
                )
                .order_by(ApplicationRecord.applied_at.desc(), ApplicationRecord.updated_at.desc())
            ).all()
            user_trackers = session.exec(
                select(ApplicationTracker)
                .where(
                    ApplicationTracker.user_id == user_id,
                    ApplicationTracker.is_deleted == False,
                )
                .order_by(ApplicationTracker.updated_at.desc())
            ).all()
            tracker_by_id: Dict[int, ApplicationTracker] = {
                int(t.id): t for t in user_trackers if t.id is not None
            }
            tracker_by_job: Dict[int, ApplicationTracker] = {}
            for t in user_trackers:
                if t.job_posting_id is not None and int(t.job_posting_id) not in tracker_by_job:
                    tracker_by_job[int(t.job_posting_id)] = t

            items = [
                self._record_to_item(
                    rec,
                    job,
                    (tracker_by_id.get(int(rec.id)) if rec.id is not None else None)
                    or (tracker_by_job.get(int(rec.job_posting_id)) if rec.job_posting_id is not None else None),
                )
                for rec, job in pairs
            ]

        # Deduplicate Kanban board cards by canonical URL or normalized (company, role), keeping highest-stage card
        deduped: List[ApplicationItem] = []
        by_key: Dict[str, int] = {}
        for item in items:
            u_key = self._canonical_url_key(item.url)
            cr_key = self._canonical_company_role_key(item.company, item.role)
            existing_idx = by_key.get(f"u:{u_key}") if u_key else None
            if existing_idx is None and cr_key:
                existing_idx = by_key.get(f"cr:{cr_key}")
            if existing_idx is None:
                idx = len(deduped)
                deduped.append(item)
                if u_key:
                    by_key[f"u:{u_key}"] = idx
                if cr_key:
                    by_key[f"cr:{cr_key}"] = idx
            else:
                prev = deduped[existing_idx]
                if self._stage_rank(item.status) > self._stage_rank(prev.status):
                    deduped[existing_idx] = item
        return deduped

    def get_by_id(
        self,
        item_id: str,
        user_id: Optional[int] = None,
        is_guest: bool = False,
    ) -> Optional[ApplicationItem]:
        rec_id_str = str(item_id).replace("app-", "")
        if not rec_id_str.isdigit():
            return None
        with Session(engine) as session:
            rec = session.get(ApplicationRecord, int(rec_id_str))
            if not rec or rec.submission_status == "DELETED":
                return None
            if not self._ownership_matches(rec.user_id, user_id, is_guest=is_guest):
                raise PermissionError("Forbidden: application belongs to another user")
            job = session.get(JobPosting, rec.job_posting_id) if rec.job_posting_id else None
            app_t = self._resolve_tracker_for_record(session, rec)
            return self._record_to_item(rec, job, app_t)

    def create(
        self,
        item_in: ApplicationCreate,
        user_id: Optional[int] = None,
    ) -> ApplicationItem:
        with Session(engine) as session:
            url = item_in.url or f"https://portal.local/{uuid.uuid4().hex[:8]}"
            db_status = UI_TO_DB_STATUS.get(item_in.status or "Saved", item_in.status or "STAGED")

            # Prevent duplicate Kanban cards for the same user + same canonical URL or (company, role)
            if user_id is not None:
                canon_url = self._canonical_url_key(url)
                canon_cr = self._canonical_company_role_key(item_in.company, item_in.role)
                dup_tracker = self._find_active_tracker_duplicate(session, user_id, canon_url, canon_cr)
                if dup_tracker is not None:
                    dup_rec = session.get(ApplicationRecord, dup_tracker.id) if dup_tracker.id else None
                    if dup_rec is None and dup_tracker.job_posting_id is not None:
                        dup_rec = session.exec(
                            select(ApplicationRecord).where(
                                ApplicationRecord.user_id == user_id,
                                ApplicationRecord.job_posting_id == dup_tracker.job_posting_id,
                                ApplicationRecord.submission_status != "DELETED",
                            )
                        ).first()
                    if dup_rec is not None and dup_rec.user_id == user_id and dup_rec.submission_status != "DELETED":
                        if self._stage_rank(db_status) >= self._stage_rank(dup_rec.submission_status):
                            dup_rec.submission_status = db_status
                            dup_tracker.status = db_status
                        if item_in.cv_pdf_url:
                            dup_rec.cv_pdf_path = item_in.cv_pdf_url
                            dup_rec.custom_cv_path = item_in.cv_pdf_url
                            dup_tracker.cv_pdf_path = item_in.cv_pdf_url
                        if item_in.cover_letter_text or item_in.notes:
                            dup_rec.cover_letter_text = item_in.notes or item_in.cover_letter_text or dup_rec.cover_letter_text
                            dup_tracker.cover_letter_text = dup_rec.cover_letter_text
                        dup_rec.updated_at = utc_now()
                        dup_tracker.updated_at = utc_now()
                        session.add(dup_rec)
                        session.add(dup_tracker)
                        session.commit()
                        session.refresh(dup_rec)
                        dup_job = session.get(JobPosting, dup_rec.job_posting_id) if dup_rec.job_posting_id else None
                        return self._record_to_item(dup_rec, dup_job, dup_tracker)

            job = session.exec(select(JobPosting).where(JobPosting.url == url)).first()
            portal_low = (item_in.portal or "generic").strip().lower()
            is_ge_portal = portal_low in ("jobs.ge", "hr.ge", "hr.gov.ge", "headhunter.ge", "studentjob.ge", "jobs.ss.ge", "myjobs.ge")
            if not job:
                job = JobPosting(
                    user_id=user_id,
                    portal=item_in.portal or "generic",
                    external_id=f"manual-{uuid.uuid4().hex[:8]}",
                    title=item_in.role,
                    company=item_in.company,
                    url=url,
                    market="GE" if is_ge_portal else "INT_REMOTE",
                    is_remote=not is_ge_portal,
                    language_requirements=["English"],
                    description_raw=item_in.notes or "",
                    suitability_score=float(item_in.match_score) if item_in.match_score is not None else 0.0,
                    match_score=float(item_in.match_score) if item_in.match_score is not None else 0.0,
                    match_rationale=item_in.notes or "Created from dashboard",
                    status="STAGED",
                )
                session.add(job)
                session.flush()

            effective_expected_salary = item_in.salary_expected or item_in.salary_estimate
            submitted_statuses = {"SUBMITTED", "APPLIED", "HR_SCREEN", "TECH_INTERVIEW", "FINAL_INTERVIEW", "OFFER", "REJECTED"}
            applied_ts = utc_now() if db_status in submitted_statuses else None
            parsed_create_idt = self._parse_interview_dt(item_in.interview_date)
            rec = ApplicationRecord(
                user_id=user_id,
                job_id=job.id,
                job_posting_id=job.id,
                cv_pdf_path=item_in.cv_pdf_url or "",
                custom_cv_path=item_in.cv_pdf_url or "",
                cv_version_id=item_in.cv_version_id,
                cover_letter=item_in.cover_letter_text or "",
                cover_letter_text=item_in.cover_letter_text or "",
                interview_notes=item_in.notes if item_in.notes is not None else None,
                submitted_salary=effective_expected_salary,
                salary_offered=item_in.salary_offered,
                recruiter_name=item_in.recruiter_name,
                recruiter_email=item_in.recruiter_email,
                interview_date=parsed_create_idt,
                follow_up_date=item_in.follow_up_date,
                outcome=item_in.outcome,
                submission_status=db_status,
                applied_at=applied_ts,
                updated_at=utc_now(),
            )
            session.add(rec)
            session.flush()

            app_t: Optional[ApplicationTracker] = None
            if rec.id is not None:
                from .models import CVVersion

                existing_app_t = session.get(ApplicationTracker, rec.id)
                safe_app_t_id = rec.id if existing_app_t is None else None
                doc_snapshot = None
                if item_in.cv_version_id is not None:
                    cv_v = session.get(CVVersion, item_in.cv_version_id)
                    if cv_v and cv_v.user_id == user_id:
                        sc = dict(cv_v.structured_content or {})
                        doc_snapshot = {
                            "cv_version_id": cv_v.id,
                            "title": cv_v.title,
                            "edition": cv_v.edition,
                            "language": cv_v.cv_language,
                            "version_number": cv_v.version_number,
                            "summary": sc.get("summary") or "",
                            "skills": list(sc.get("skills") or [])[:30],
                            "pdf_filename": cv_v.pdf_filename,
                            "docx_filename": cv_v.docx_filename,
                            "cover_letter": item_in.cover_letter_text or cv_v.cover_letter or "",
                            "motivational_letter": cv_v.motivational_letter or "",
                            "captured_at": utc_now().isoformat(),
                        }
                        sa_dict = dict(rec.screening_answers or {})
                        sa_dict["_document_snapshot"] = doc_snapshot
                        rec.screening_answers = sa_dict
                        session.add(rec)
                app_t = ApplicationTracker(
                    id=safe_app_t_id,
                    user_id=user_id,
                    job_posting_id=job.id,
                    company_name=item_in.company,
                    job_title=item_in.role,
                    job_url=url,
                    portal=item_in.portal or job.portal or "generic",
                    status=db_status,
                    salary_expected=effective_expected_salary,
                    salary_offered=item_in.salary_offered,
                    recruiter_name=item_in.recruiter_name,
                    recruiter_email=item_in.recruiter_email,
                    follow_up_date=item_in.follow_up_date,
                    cv_pdf_path=item_in.cv_pdf_url,
                    cv_version_id=item_in.cv_version_id,
                    cover_letter_text=item_in.cover_letter_text,
                    jd_snapshot={
                        "job_id": job.id,
                        "portal": job.portal,
                        "title": job.title or item_in.role,
                        "company": job.company or item_in.company,
                        "url": job.url or url,
                        "description_raw": job.description_raw or "",
                        "document_snapshot": doc_snapshot,
                        "captured_at": utc_now().isoformat(),
                    },
                )
                session.add(app_t)
                session.add(
                    ApplicationEvent(
                        application_id=rec.id,
                        user_id=user_id,
                        from_status=None,
                        to_status=db_status,
                        event_type="created",
                        note=f"Application created for {item_in.role} at {item_in.company}",
                    )
                )

            session.commit()
            session.refresh(rec)
            return self._record_to_item(rec, job, app_t)

    @staticmethod
    def _parse_interview_dt(raw_val: Optional[str]):
        if not raw_val:
            return None
        raw_idt = str(raw_val).strip()
        if not raw_idt:
            return None
        from datetime import datetime

        parsed_idt = None
        try:
            parsed_idt = datetime.fromisoformat(raw_idt.replace("Z", "+00:00"))
        except ValueError:
            for fmt in ("%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d"):
                try:
                    parsed_idt = datetime.strptime(raw_idt[:19], fmt)
                    break
                except ValueError:
                    continue
        if parsed_idt is not None and parsed_idt.tzinfo is None:
            parsed_idt = parsed_idt.replace(tzinfo=UTC)
        return parsed_idt

    def update(
        self,
        item_id: str,
        item_update: ApplicationUpdate,
        user_id: Optional[int] = None,
        is_guest: bool = False,
    ) -> Optional[ApplicationItem]:
        rec_id_str = str(item_id).replace("app-", "")
        if not rec_id_str.isdigit():
            return None
        with Session(engine) as session:
            rec = session.get(ApplicationRecord, int(rec_id_str))
            if not rec:
                return None
            if not self._ownership_matches(rec.user_id, user_id, is_guest=is_guest):
                raise PermissionError("Forbidden: application belongs to another user")

            job = session.get(JobPosting, rec.job_posting_id) if rec.job_posting_id else None
            app_t = self._resolve_tracker_for_record(session, rec)
            if not app_t and rec.id is not None:
                safe_app_t_id = rec.id if session.get(ApplicationTracker, rec.id) is None else None
                app_t = ApplicationTracker(
                    id=safe_app_t_id,
                    user_id=rec.user_id,
                    job_posting_id=rec.job_posting_id,
                    company_name=job.company if job else "Hiring Company",
                    job_title=job.title if job else "Specialist",
                    job_url=job.url if job else None,
                    portal=job.portal if job else "generic",
                    status=rec.submission_status,
                    jd_snapshot=(
                        {
                            "job_id": job.id,
                            "portal": job.portal,
                            "title": job.title,
                            "company": job.company,
                            "url": job.url,
                            "description_raw": job.description_raw or "",
                            "captured_at": utc_now().isoformat(),
                        }
                        if job
                        else None
                    ),
                )
            old_status = rec.submission_status

            if item_update.status is not None:
                rec.submission_status = UI_TO_DB_STATUS.get(item_update.status, item_update.status)
                if rec.submission_status in ("SUBMITTED", "APPLIED", "HR_SCREEN", "TECH_INTERVIEW", "FINAL_INTERVIEW", "OFFER", "REJECTED") and rec.applied_at is None:
                    rec.applied_at = utc_now()
                if app_t:
                    app_t.status = rec.submission_status
            if item_update.notes is not None:
                rec.interview_notes = item_update.notes
            if item_update.cover_letter_text is not None:
                rec.cover_letter_text = item_update.cover_letter_text
                rec.cover_letter = item_update.cover_letter_text
            if item_update.cv_pdf_url is not None:
                rec.custom_cv_path = item_update.cv_pdf_url
                rec.cv_pdf_path = item_update.cv_pdf_url
            if item_update.cv_version_id is not None:
                rec.cv_version_id = item_update.cv_version_id
            if item_update.salary_expected is not None:
                rec.submitted_salary = item_update.salary_expected
            if item_update.salary_offered is not None:
                rec.salary_offered = item_update.salary_offered
            if item_update.recruiter_name is not None:
                rec.recruiter_name = item_update.recruiter_name
            if item_update.recruiter_email is not None:
                rec.recruiter_email = item_update.recruiter_email
            if item_update.follow_up_date is not None:
                rec.follow_up_date = item_update.follow_up_date
            if item_update.interview_date is not None:
                raw_idt = str(item_update.interview_date).strip()
                if raw_idt:
                    parsed_idt = self._parse_interview_dt(raw_idt)
                    if parsed_idt is not None:
                        rec.interview_date = parsed_idt
                else:
                    rec.interview_date = None
            if item_update.outcome is not None:
                rec.outcome = item_update.outcome

            # Store per-user company/title & lifecycle metadata strictly on ApplicationTracker
            if app_t:
                if item_update.salary_expected is not None:
                    app_t.salary_expected = item_update.salary_expected
                if item_update.salary_offered is not None:
                    app_t.salary_offered = item_update.salary_offered
                if item_update.recruiter_name is not None:
                    app_t.recruiter_name = item_update.recruiter_name
                if item_update.recruiter_email is not None:
                    app_t.recruiter_email = item_update.recruiter_email
                if item_update.follow_up_date is not None:
                    app_t.follow_up_date = item_update.follow_up_date
                if item_update.cover_letter_text is not None:
                    app_t.cover_letter_text = item_update.cover_letter_text
                if item_update.cv_version_id is not None:
                    app_t.cv_version_id = item_update.cv_version_id
                if item_update.cv_pdf_url is not None:
                    app_t.cv_pdf_path = item_update.cv_pdf_url
                if item_update.calendar_event_id is not None:
                    app_t.calendar_event_id = item_update.calendar_event_id
                if item_update.prep_calendar_event_id is not None:
                    app_t.prep_calendar_event_id = item_update.prep_calendar_event_id
                if item_update.rejection_stage is not None:
                    app_t.rejection_stage = item_update.rejection_stage
                if item_update.rejection_reason is not None:
                    app_t.rejection_reason = item_update.rejection_reason
                if item_update.offer_details is not None:
                    app_t.offer_details = item_update.offer_details
                if item_update.company is not None:
                    app_t.company_name = item_update.company
                if item_update.role is not None:
                    app_t.job_title = item_update.role
                app_t.updated_at = utc_now()
                session.add(app_t)

            rec.updated_at = utc_now()
            session.add(rec)

            if item_update.status is not None and rec.submission_status != old_status and rec.id is not None:
                session.add(
                    ApplicationEvent(
                        application_id=rec.id,
                        user_id=rec.user_id,
                        from_status=old_status,
                        to_status=rec.submission_status,
                        event_type="status_change",
                        note=f"Status changed from {old_status} to {rec.submission_status}",
                    )
                )

            session.commit()
            session.refresh(rec)
            return self._record_to_item(rec, job, app_t)

    def delete(
        self,
        item_id: str,
        user_id: Optional[int] = None,
        is_guest: bool = False,
        hard: bool = False,
    ) -> bool:
        rec_id_str = str(item_id).replace("app-", "")
        if not rec_id_str.isdigit():
            return False
        with Session(engine) as session:
            rec = session.get(ApplicationRecord, int(rec_id_str))
            if not rec or (not hard and rec.submission_status == "DELETED"):
                return False
            if not self._ownership_matches(rec.user_id, user_id, is_guest=is_guest):
                raise PermissionError("Forbidden: application belongs to another user")
            matching_trackers: List[ApplicationTracker] = []
            direct_tracker = session.get(ApplicationTracker, rec.id)
            if direct_tracker and direct_tracker.user_id == rec.user_id:
                matching_trackers.append(direct_tracker)
            if rec.job_posting_id is not None:
                linked = session.exec(
                    select(ApplicationTracker).where(
                        ApplicationTracker.user_id == rec.user_id,
                        ApplicationTracker.job_posting_id == rec.job_posting_id,
                    )
                ).all()
                for lt in linked:
                    if all(mt.id != lt.id for mt in matching_trackers):
                        matching_trackers.append(lt)
            if hard:
                session.exec(
                    delete(ApplicationEvent).where(ApplicationEvent.application_id == rec.id)
                )
                for mt in matching_trackers:
                    session.delete(mt)
                session.delete(rec)
            else:
                old_status = rec.submission_status
                rec.submission_status = "DELETED"
                rec.updated_at = utc_now()
                session.add(rec)
                for mt in matching_trackers:
                    mt.is_deleted = True
                    mt.updated_at = utc_now()
                    session.add(mt)
                if rec.id is not None:
                    session.add(
                        ApplicationEvent(
                            application_id=rec.id,
                            user_id=rec.user_id,
                            from_status=old_status,
                            to_status="DELETED",
                            event_type="soft_deleted",
                            note="Application archived/soft-deleted by candidate",
                        )
                    )
            session.commit()
            return True

    def get_analytics(
        self,
        user_id: Optional[int] = None,
        is_guest: bool = False,
    ) -> TrackerAnalyticsResponse:
        items = self.get_all(user_id=user_id, is_guest=is_guest)
        total = len(items)
        by_status: Dict[str, int] = {}
        by_portal: Dict[str, Dict[str, int]] = {}
        by_role: Dict[str, Dict[str, int]] = {}
        by_cv_version: Dict[str, Dict[str, int]] = {}

        submitted_statuses = {
            "Applied",
            "Assessment",
            "HR Screening",
            "Technical Interview",
            "Final Interview",
            "Offer",
            "Rejected",
        }
        interview_statuses = {
            "Assessment",
            "HR Screening",
            "Technical Interview",
            "Final Interview",
            "Offer",
        }

        submitted = 0
        awaiting = 0
        interviews = 0
        offers = 0
        rejections = 0
        withdrawn = 0
        follow_ups_due = 0
        today_iso = utc_now().strftime("%Y-%m-%d")

        for it in items:
            st = it.status or "Discovered"
            by_status[st] = by_status.get(st, 0) + 1
            pt = it.portal or "generic"
            p_bucket = by_portal.setdefault(pt, {"total": 0, "applied": 0, "interviews": 0, "offers": 0})
            p_bucket["total"] += 1

            rl = it.role or "Specialist"
            r_bucket = by_role.setdefault(rl, {"total": 0, "applied": 0, "interviews": 0, "offers": 0})
            r_bucket["total"] += 1

            doc_snap = (it.jd_snapshot or {}).get("document_snapshot") if isinstance(it.jd_snapshot, dict) else None
            cv_label = (
                str(doc_snap.get("title"))
                if isinstance(doc_snap, dict) and doc_snap.get("title")
                else (f"CV #{it.cv_version_id}" if it.cv_version_id else "Unlinked")
            )
            cv_bucket = by_cv_version.setdefault(cv_label, {"total": 0, "applied": 0, "interviews": 0, "offers": 0})
            cv_bucket["total"] += 1

            if it.follow_up_date and st not in ("Rejected", "Withdrawn", "Offer"):
                if str(it.follow_up_date)[:10] <= today_iso:
                    follow_ups_due += 1

            if st in submitted_statuses:
                submitted += 1
                p_bucket["applied"] += 1
                r_bucket["applied"] += 1
                cv_bucket["applied"] += 1
            if st == "Applied":
                awaiting += 1
            if st in interview_statuses:
                interviews += 1
                p_bucket["interviews"] += 1
                r_bucket["interviews"] += 1
                cv_bucket["interviews"] += 1
            if st == "Offer":
                offers += 1
                p_bucket["offers"] += 1
                r_bucket["offers"] += 1
                cv_bucket["offers"] += 1
            if st == "Rejected":
                rejections += 1
            if st == "Withdrawn":
                withdrawn += 1

        # Compute conversion rates strictly over submitted applications (never inflate denominator with unsent drafts)
        denom = submitted if submitted > 0 else 0
        responded = interviews + rejections
        response_rate = round((responded / denom) * 100.0, 1) if denom > 0 else 0.0
        interview_rate = round((interviews / denom) * 100.0, 1) if denom > 0 else 0.0
        offer_rate = round((offers / denom) * 100.0, 1) if denom > 0 else 0.0

        return TrackerAnalyticsResponse(
            total_tracked=total,
            applications_submitted=submitted,
            awaiting_response=awaiting,
            interviews_received=interviews,
            offers_received=offers,
            rejections=rejections,
            withdrawn=withdrawn,
            follow_ups_due=follow_ups_due,
            response_rate_pct=response_rate,
            interview_conversion_rate_pct=interview_rate,
            offer_rate_pct=offer_rate,
            by_status=by_status,
            by_portal=by_portal,
            by_role=by_role,
            by_cv_version=by_cv_version,
        )

    def export_applications(
        self,
        user_id: Optional[int] = None,
        is_guest: bool = False,
        fmt: str = "json",
    ) -> str:
        items = self.get_all(user_id=user_id, is_guest=is_guest)
        dicts = [item.model_dump() for item in items]
        if fmt.lower() == "csv":
            output = io.StringIO()
            fieldnames = [
                "id",
                "company",
                "role",
                "status",
                "portal",
                "match_score",
                "ats_score",
                "applied_date",
                "recruiter_name",
                "recruiter_email",
                "follow_up_date",
                "salary_expected",
                "salary_offered",
                "outcome",
                "url",
                "notes",
            ]
            writer = csv.DictWriter(output, fieldnames=fieldnames, extrasaction="ignore")
            writer.writeheader()
            for row in dicts:
                writer.writerow(row)
            return output.getvalue()
        return json.dumps(dicts, indent=2, ensure_ascii=False)


tracker_repository = TrackerRepository()
tracker_store = tracker_repository
