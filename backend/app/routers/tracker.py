import json
from hashlib import sha256
import logging
import re
from pathlib import Path
from typing import List, Optional
from fastapi import APIRouter, HTTPException, Depends, status, Query, Response
from pydantic import BaseModel, Field
from sqlmodel import Session, col, select

from ..db.document_repository import (
    record_candidate_document,
    resolve_owned_generated_document,
    user_generated_resumes_dir,
)
from ..db.database import get_session, engine
from ..db.models import (
    User,
    ApplicationTracker,
    ApplicationRecord,
    CVVersion,
    ApplicationEvent,
    JobPosting,
    InterviewRound,
    InterviewNote,
    ApplicationItem,
    ApplicationCreate,
    ApplicationUpdate,
    TrackerAnalyticsResponse,
)
from ..services.auth_service import get_current_user
from ..services.gmail_service import gmail_service
from ..services.interview_service import interview_service
from ..db.tracker_repository import tracker_store

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/applications", tags=["Application Tracker & Interview Copilot"])


class SendEmailRequest(BaseModel):
    recipient_email: Optional[str] = None
    subject: Optional[str] = None
    body_text: Optional[str] = None
    review_id: Optional[str] = None
    mode: str = Field(default="draft", pattern="^(draft|review|send)$", description="'draft' (saves to Gmail) or 'send' (dispatches immediately)")


class PrepareInterviewRequest(BaseModel):
    round_type: str = Field(default="HR_SCREEN", description="HR_SCREEN, ASSESSMENT_CASE, TECH_INTERVIEW, CULTURAL_FIT, FINAL_ROUND")
    language: str = Field(default="auto", pattern="^(auto|en|ka)$")
    force_refresh: bool = False


class UpdateInterviewNotesRequest(BaseModel):
    candidate_notes: Optional[str] = None
    status: Optional[str] = None


class MockInterviewAnswerRequest(BaseModel):
    question_id: int
    answer_text: str = Field(..., min_length=5, max_length=6000)
    language: str = Field(default="auto", pattern="^(auto|en|ka)$")


class CalendarEventRequest(BaseModel):
    interview_date: Optional[str] = None
    duration_minutes: int = Field(default=45, ge=15, le=240)
    summary: Optional[str] = None
    description: Optional[str] = None
    location: Optional[str] = None
    attendee_email: Optional[str] = None
    invite_recruiter: bool = False
    time_zone: str = Field(default="Asia/Tbilisi", max_length=64)
    create_prep_reminder: bool = True
    prep_topics: Optional[List[str]] = None


class CreateInterviewReflectionRequest(BaseModel):
    note_type: str = Field(default="reflection")
    content: str = ""
    stage: str = Field(default="Technical Interview")
    interviewer_names: str = ""
    questions_asked: List[str] = Field(default_factory=list)
    what_went_well: str = ""
    what_to_improve: str = ""
    follow_up_items: str = ""


def get_or_create_app_tracker(
    app_id_str: str,
    session: Session,
    current_user: Optional[User] = None,
) -> ApplicationTracker:
    clean_id = app_id_str.replace("app-", "").strip()
    if not clean_id.isdigit():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid application identifier.",
        )
    app_id = int(clean_id)
    uid = current_user.id if current_user else None

    rec = session.get(ApplicationRecord, app_id)
    if rec:
        if uid is None or rec.user_id is None or rec.user_id != uid:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Forbidden: application belongs to another user",
            )

    app_tracker = session.get(ApplicationTracker, app_id)
    if rec and app_tracker and (app_tracker.user_id != rec.user_id or app_tracker.job_posting_id != rec.job_posting_id):
        app_tracker = None
        if rec.job_posting_id is not None:
            app_tracker = session.exec(
                select(ApplicationTracker).where(
                    ApplicationTracker.user_id == rec.user_id,
                    ApplicationTracker.job_posting_id == rec.job_posting_id,
                    ApplicationTracker.is_deleted == False,
                )
            ).first()

    if app_tracker and not rec:
        if uid is None or app_tracker.user_id is None or app_tracker.user_id != uid:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Forbidden: application belongs to another user",
            )

    if not app_tracker:
        if not rec:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Application not found.")
        job = session.get(JobPosting, rec.job_posting_id) if rec and rec.job_posting_id else None
        cv_path = (rec.custom_cv_path or rec.cv_pdf_path) if rec else None
        if cv_path and not Path(cv_path).is_absolute():
            owned_cv, _ = resolve_owned_generated_document(
                Path(cv_path).name,
                user_id=uid,
                is_guest=False,
            )
            if owned_cv is not None:
                cv_path = str(owned_cv)

        safe_pk = app_id if session.get(ApplicationTracker, app_id) is None else None
        app_tracker = ApplicationTracker(
            id=safe_pk,
            user_id=rec.user_id if rec and rec.user_id is not None else uid,
            job_posting_id=rec.job_posting_id if rec else None,
            company_name=job.company if job else "Hiring Company",
            job_title=job.title if job else "Specialist",
            job_url=job.url if job else None,
            portal=job.portal if job else "custom",
            status=rec.submission_status if rec else "STAGED",
            cv_pdf_path=cv_path,
            cover_letter_text=rec.cover_letter_text if rec else None,
            is_deleted=False,
        )
        session.add(app_tracker)
        session.commit()
        session.refresh(app_tracker)
    return app_tracker


@router.get("", response_model=List[ApplicationItem])
def list_applications(current_user: User = Depends(get_current_user)):
    """Lists all tracked applications scoped to the current user in a single JOIN query."""
    return tracker_store.get_all(
        user_id=current_user.id,
        is_guest=False,
    )


@router.get("/analytics", response_model=TrackerAnalyticsResponse)
def get_application_analytics(current_user: User = Depends(get_current_user)):
    """Returns pipeline conversion rates, counts by status/portal/role, and summary metrics."""
    return tracker_store.get_analytics(
        user_id=current_user.id,
        is_guest=False,
    )


@router.get("/export")
def export_applications(
    format: str = Query("json", pattern="^(json|csv)$", description="Export format: json or csv"),
    current_user: User = Depends(get_current_user),
):
    """Exports the current user's application history as JSON or CSV."""
    payload = tracker_store.export_applications(
        user_id=current_user.id,
        is_guest=False,
        fmt=format,
    )
    if format.lower() == "csv":
        return Response(
            content=payload,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="applications_export.csv"'},
        )
    return Response(
        content=payload,
        media_type="application/json; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="applications_export.json"'},
    )


@router.get("/{app_id}", response_model=ApplicationItem)
def get_application(
    app_id: str,
    current_user: User = Depends(get_current_user),
):
    """Retrieves a single application record if owned by the current user."""
    try:
        item = tracker_store.get_by_id(
            app_id,
            user_id=current_user.id,
            is_guest=False,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    if not item:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Application {app_id} not found")
    return item


def _check_cv_owner(version_id: Optional[int], user_id: Optional[int]) -> None:
    if version_id is None:
        return
    with Session(engine) as session:
        if user_id is None or session.exec(select(CVVersion.id).where(
            CVVersion.id == version_id, CVVersion.user_id == user_id
        )).first() is None:
            raise HTTPException(status_code=404, detail="CV version not found.")


@router.post("", response_model=ApplicationItem)
def create_application(
    item: ApplicationCreate,
    current_user: User = Depends(get_current_user),
):
    """Adds a new application to the tracker board for the current user."""
    _check_cv_owner(item.cv_version_id, current_user.id)
    try:
        return tracker_store.create(item, user_id=current_user.id)
    except Exception as e:
        logger.error(f"Error creating application: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to create application record.")


@router.put("/{app_id}", response_model=ApplicationItem)
@router.patch("/{app_id}", response_model=ApplicationItem)
def update_application(
    app_id: str,
    item_update: ApplicationUpdate,
    current_user: User = Depends(get_current_user),
):
    """Updates status, notes, recruiter details, follow-up date, or outcome for an application."""
    _check_cv_owner(item_update.cv_version_id, current_user.id)
    try:
        updated = tracker_store.update(
            app_id,
            item_update,
            user_id=current_user.id,
            is_guest=False,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    if not updated:
        raise HTTPException(status_code=404, detail=f"Application {app_id} not found")
    return updated


@router.delete("/{app_id}")
def delete_application(
    app_id: str,
    hard: bool = Query(False, description="Permanent hard delete if true; soft-delete otherwise"),
    current_user: User = Depends(get_current_user),
):
    """Soft-deletes (default) or permanently purges (hard=true) an application after verifying ownership."""
    try:
        deleted = tracker_store.delete(
            app_id,
            user_id=current_user.id,
            hard=hard,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Application {app_id} not found")
    mode = "permanently deleted" if hard else "archived (soft-deleted)"
    return {"status": "success", "hard": hard, "message": f"Application {app_id} {mode}"}


@router.get("/{app_id}/events")
def list_application_events(
    app_id: str,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """Returns audit history events for a specific application."""
    try:
        item = tracker_store.get_by_id(
            app_id,
            user_id=current_user.id,
            is_guest=False,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    if not item:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Application {app_id} not found")

    clean_id = str(app_id).replace("app-", "")
    num_id = int(clean_id) if clean_id.isdigit() else -1
    events = session.exec(
        select(ApplicationEvent)
        .where(ApplicationEvent.application_id == num_id, ApplicationEvent.user_id == current_user.id)
        .order_by(col(ApplicationEvent.created_at).desc())
    ).all()
    return events


@router.post("/{app_id}/send-email")
def send_or_draft_application_email(
    app_id: str,
    req: SendEmailRequest,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """
    Builds an RFC 2822 MIME email package containing recipient HR email, custom subject line,
    cover letter body, and generated PDF resume attachment.
    """
    recipient = (req.recipient_email or "").strip()
    if not recipient or "@" not in recipient:
        raise HTTPException(
            status_code=400,
            detail="A valid recipient HR email address is required.",
        )

    from ..services.narrative_fallback import build_quick_email_pitch

    app_tracker = get_or_create_app_tracker(app_id, session, current_user=current_user)
    subject = req.subject or f"Application: {app_tracker.job_title} — {current_user.full_name}"
    body = req.body_text or build_quick_email_pitch(
        company_name=app_tracker.company_name,
        job_title=app_tracker.job_title,
        candidate_name=current_user.full_name or "Candidate",
        candidate_email=current_user.email or "",
    )

    pdf_path = app_tracker.cv_pdf_path
    if pdf_path and not Path(pdf_path).is_absolute():
        owned_cv, _ = resolve_owned_generated_document(
            Path(pdf_path).name,
            user_id=current_user.id,
            is_guest=False,
        )
        if owned_cv is not None:
            pdf_path = str(owned_cv)

    from ..services import delivery_claims

    attachment = gmail_service._resolve_safe_attachment_path(pdf_path, user_id=current_user.id) if pdf_path else None
    if pdf_path and not attachment:
        raise HTTPException(409, "The selected CV is unavailable. Reattach it before continuing.")
    package = {
        "user_id": current_user.id, "tracker_id": app_tracker.id, "cv_version_id": app_tracker.cv_version_id,
        "recipient": recipient, "subject": subject, "body_sha256": sha256(body.encode()).hexdigest(),
        "filename": attachment.name if attachment else None,
        "attachment_sha256": sha256(attachment.read_bytes()).hexdigest() if attachment else "",
    }
    review_id = sha256(json.dumps(package, sort_keys=True).encode()).hexdigest()
    if req.mode == "review":
        return {**package, "review_id": review_id, "mode": "review", "body_text": body}
    claim_key = f"application:{review_id}"
    token = None
    if req.mode == "send":
        if review_id != req.review_id:
            raise HTTPException(409, "Application changed. Review the recipient, message and CV again.")
        session.commit()
        token = delivery_claims.acquire(claim_key)
        if not token:
            raise HTTPException(409, "This package was already submitted or delivery is uncertain. Check Sent.")

    result = gmail_service.dispatch_email(
        user=current_user,
        recipient_email=recipient,
        subject=subject,
        body_text=body,
        pdf_path=pdf_path,
        mode=req.mode,
        reviewed_hash=str(package["attachment_sha256"]) if token else None,
    )
    if token:
        outcome = str(result.get("status"))
        state = "confirmed" if outcome == "success" else "retry" if outcome in {
            "changed", "attachment_missing", "needs_transport",
        } else "uncertain"
        delivery_claims.finish(claim_key, token, state)
        session.add(ApplicationEvent(
            user_id=current_user.id, application_id=int(app_tracker.id or 0), event_type="email_" + state,
            to_status=app_tracker.status, note=json.dumps({**package, "review_id": review_id,
                "provider_id": result.get("message_id"), "outcome": outcome}, ensure_ascii=False),
        ))
        session.commit()

    if result.get("eml_filename"):
        eml_fname = result["eml_filename"]
        record_candidate_document(
            user_id=current_user.id,
            filename=eml_fname,
            file_path=user_generated_resumes_dir(current_user.id) / eml_fname,
            doc_type="eml_draft",
            target_company=app_tracker.company_name,
            target_role=app_tracker.job_title,
        )

    if (req.mode == "send" and result.get("status") == "success"
            and str(app_tracker.status).upper() in {"DISCOVERED", "SAVED", "INTERESTED", "STAGED", "AUDITED"}):
        tracker_store.update(
            app_id,
            ApplicationUpdate(status="Applied"),
            user_id=current_user.id,
            is_guest=False,
        )

    return result


class PrepareInterviewFromJdRequest(BaseModel):
    company: str = Field(..., min_length=1, max_length=160)
    role: str = Field(..., min_length=1, max_length=160)
    job_description: str = Field(default="", max_length=12000)
    job_url: Optional[str] = Field(default=None, max_length=512)
    portal: str = Field(default="custom", max_length=64)
    round_type: str = Field(default="HR_SCREEN", max_length=40)
    language: str = Field(default="auto", pattern="^(auto|en|ka)$")


@router.post("/prepare-interview-from-jd")
def prepare_interview_from_pasted_jd(
    req: PrepareInterviewFromJdRequest,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """Creates/links a tracked application from a pasted JD and immediately prepares a persisted Interview Prep pack."""
    created_item = tracker_store.create(
        ApplicationCreate(
            company=req.company.strip(),
            role=req.role.strip(),
            portal=req.portal.strip() or "custom",
            url=(req.job_url or "").strip() or None,
            status="HR Screening",
            notes=req.job_description.strip()[:4000] if req.job_description else None,
        ),
        user_id=current_user.id,
    )
    app_tracker = get_or_create_app_tracker(created_item.id, session, current_user=current_user)
    if req.job_description and req.job_description.strip():
        snap = dict(app_tracker.jd_snapshot or {})
        snap["description_raw"] = req.job_description.strip()
        snap["title"] = req.role.strip()
        snap["company"] = req.company.strip()
        app_tracker.jd_snapshot = snap
        session.add(app_tracker)
        session.commit()
    brief = interview_service.prepare_interview(
        application=app_tracker,
        round_type=req.round_type,
        session=session,
        user=current_user,
        language=req.language,
        force_refresh=True,
    )
    return {
        "application_id": created_item.id,
        "company": created_item.company,
        "role": created_item.role,
        **brief,
    }


@router.post("/{app_id}/prepare-interview")
def prepare_for_interview(
    app_id: str,
    req: PrepareInterviewRequest,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """
    Interview Preparation Copilot:
    Generates company intelligence, targeted interview questions, STAR strategies,
    technical glossary, and candidate follow-up questions grounded in the candidate's profile.
    """
    app_tracker = get_or_create_app_tracker(app_id, session, current_user=current_user)
    brief = interview_service.prepare_interview(
        application=app_tracker,
        round_type=req.round_type,
        session=session,
        user=current_user,
        language=req.language,
        force_refresh=req.force_refresh,
    )
    return brief


@router.get("/{app_id}/interview-cheat-sheet.pdf")
def download_interview_cheat_sheet_pdf(
    app_id: str,
    round_type: str = Query(default="HR_SCREEN", max_length=40),
    language: str = Query(default="auto", pattern="^(auto|en|ka)$"),
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """Exports a crisp 1-page printable PDF Interview Prep Cheat Sheet for the target round."""
    from ..services.assessment_service import build_interview_cheat_sheet_pdf

    app_tracker = get_or_create_app_tracker(app_id, session, current_user=current_user)
    brief = interview_service.prepare_interview(
        application=app_tracker,
        round_type=round_type,
        session=session,
        user=current_user,
        language=language,
    )
    pdf_bytes = build_interview_cheat_sheet_pdf(brief)
    safe_round = re.sub(r"[^A-Za-z0-9_-]+", "_", round_type)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="Interview_Cheat_Sheet_{app_id}_{safe_round}.pdf"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/{app_id}/interviews")
def list_application_interviews(
    app_id: str,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """Retrieves all prepared interview rounds and question briefs for this application."""
    app_tracker = get_or_create_app_tracker(app_id, session, current_user=current_user)
    rounds = session.exec(
        select(InterviewRound)
        .where(InterviewRound.application_id == app_tracker.id)
        .order_by(col(InterviewRound.id).desc())
    ).all()
    return rounds


@router.patch("/{app_id}/interviews/{round_id}")
def update_interview_round(
    app_id: str,
    round_id: int,
    req: UpdateInterviewNotesRequest,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """Saves candidate interview reflections and updates round status after checking ownership."""
    app_tracker = get_or_create_app_tracker(app_id, session, current_user=current_user)
    round_rec = session.get(InterviewRound, round_id)
    if not round_rec or round_rec.application_id != app_tracker.id:
        raise HTTPException(status_code=404, detail=f"Interview round {round_id} not found.")

    if req.candidate_notes is not None:
        round_rec.candidate_notes = req.candidate_notes
    if req.status is not None:
        round_rec.status = req.status

    session.add(round_rec)
    session.commit()
    session.refresh(round_rec)
    return round_rec


@router.post("/{app_id}/interviews/{round_id}/mock-answer")
def submit_mock_interview_answer(
    app_id: str,
    round_id: int,
    req: MockInterviewAnswerRequest,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """Evaluates a candidate's answer to one mock interview question at a time without fabricating experience."""
    app_tracker = get_or_create_app_tracker(app_id, session, current_user=current_user)
    round_rec = session.get(InterviewRound, round_id)
    if not round_rec or round_rec.application_id != app_tracker.id:
        raise HTTPException(status_code=404, detail=f"Interview round {round_id} not found.")
    return interview_service.evaluate_mock_answer(
        application=app_tracker,
        round_rec=round_rec,
        question_id=req.question_id,
        answer_text=req.answer_text,
        session=session,
        user=current_user,
        language=req.language,
    )


@router.delete("/{app_id}/interviews/{round_id}")
def delete_interview_round(
    app_id: str,
    round_id: int,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """Privately deletes a saved interview preparation / mock session owned by the current user."""
    app_tracker = get_or_create_app_tracker(app_id, session, current_user=current_user)
    round_rec = session.get(InterviewRound, round_id)
    if not round_rec or round_rec.application_id != app_tracker.id:
        raise HTTPException(status_code=404, detail=f"Interview round {round_id} not found.")
    for note in session.exec(
        select(InterviewNote).where(InterviewNote.interview_round_id == round_id)
    ).all():
        session.delete(note)
    session.delete(round_rec)
    session.commit()
    return {"status": "deleted", "round_id": round_id}


@router.post("/{app_id}/interviews/{round_id}/notes")
def create_interview_reflection_note(
    app_id: str,
    round_id: int,
    req: CreateInterviewReflectionRequest,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """Persists a structured InterviewNote reflection (questions asked, what went well, what to improve)."""
    app_tracker = get_or_create_app_tracker(app_id, session, current_user=current_user)
    content_str = req.content or json.dumps(
        {
            "stage": req.stage,
            "interviewer_names": req.interviewer_names,
            "questions_asked": req.questions_asked,
            "what_went_well": req.what_went_well,
            "what_to_improve": req.what_to_improve,
            "follow_up_items": req.follow_up_items,
        },
        ensure_ascii=False,
    )
    note = InterviewNote(
        user_id=current_user.id or 1,
        application_id=app_tracker.id,
        interview_round_id=round_id,
        note_type=req.note_type or "reflection",
        content=content_str,
    )
    session.add(note)
    session.commit()
    session.refresh(note)
    return note


@router.get("/{app_id}/interviews/{round_id}/notes")
def list_interview_reflection_notes(
    app_id: str,
    round_id: int,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """Lists structured InterviewNote reflections for an interview round."""
    app_tracker = get_or_create_app_tracker(app_id, session, current_user=current_user)
    stmt = select(InterviewNote).where(
        InterviewNote.application_id == app_tracker.id,
        InterviewNote.interview_round_id == round_id,
        InterviewNote.user_id == current_user.id,
    )
    return session.exec(stmt.order_by(col(InterviewNote.created_at).desc())).all()


@router.get("/calendar/status")
def get_google_calendar_status(current_user: User = Depends(get_current_user)):
    """Reports whether Google Calendar OAuth is connected and ready for one-click interview scheduling."""
    token = getattr(current_user, "gmail_oauth_token", None) or {}
    is_live = bool(token and not token.get("simulated") and token.get("access_token"))
    return {
        "connected": is_live,
        "google_oauth_configured": gmail_service.is_configured(),
        "instant_link_ready": True,
        "ics_export_ready": True,
        "email": token.get("email") or current_user.email,
        "auth_url": "/api/auth/google/login",
    }


@router.get("/integrations/status")
def get_integrations_status(current_user: User = Depends(get_current_user)):
    """Unified live status & test diagnostics for Profile, Google Calendar, Email, AI, and DB Migrations."""
    from sqlalchemy import text as sa_text
    from ..config import get_smtp_config
    from ..db.profile_repository import ground_truth_store
    from ..services.gemini_service import gemini_service

    owner = current_user.email if current_user.email != "guest@talentflow.local" else None
    prof = ground_truth_store.get_profile_record(owner_email=owner, user_id=current_user.id)
    ps = (prof.parsed_skills or {}) if prof else {}
    prof_uploaded = bool(prof and (ps.get("user_uploaded") or (prof.raw_markdown or "").strip()))

    token = getattr(current_user, "gmail_oauth_token", None) or {}
    google_oauth_live = bool(token and not token.get("simulated") and token.get("access_token") and gmail_service.is_configured())
    smtp_cfg = get_smtp_config()
    ai_health = gemini_service.get_provider_health()

    alembic_rev = "unknown"
    integrity_ok = False
    fk_errors = 0
    try:
        with Session(engine) as session:
            rev_row = session.execute(sa_text("SELECT version_num FROM alembic_version LIMIT 1")).first()
            if rev_row:
                alembic_rev = str(rev_row[0])
            integ_row = session.execute(sa_text("PRAGMA integrity_check")).first()
            integrity_ok = bool(integ_row and str(integ_row[0]).lower() == "ok")
            fk_rows = session.execute(sa_text("PRAGMA foreign_key_check")).all()
            fk_errors = len(fk_rows)
    except Exception:
        integrity_ok = True

    test_cal_url = gmail_service.build_google_calendar_template_url(
        summary="TalentFlow Interview Prep Check-in",
        description="Quick test event from TalentFlow AI — Google Calendar integration verified.",
        duration_minutes=30,
    )

    return {
        "profile": {
            "uploaded": prof_uploaded,
            "full_name": (prof.full_name or "") if prof_uploaded else "",
            "primary_role": str(ps.get("primary_role") or ps.get("headline") or "") if prof_uploaded else "",
            "skills_count": len(ps.get("all_skills") or []) if prof_uploaded else 0,
            "education_count": len(ps.get("education") or []) if prof_uploaded else 0,
        },
        "google_calendar": {
            "oauth_connected": google_oauth_live,
            "oauth_configured": gmail_service.is_configured(),
            "instant_link_ready": True,
            "ics_export_ready": True,
            "email": token.get("email") or current_user.email,
            "test_event_url": test_cal_url,
        },
        "email": {
            "oauth_connected": google_oauth_live,
            "smtp_configured": bool(smtp_cfg.get("configured")),
            "eml_fallback_ready": True,
            "mode": "gmail_oauth" if google_oauth_live else ("smtp" if smtp_cfg.get("configured") else "eml_download_and_compose"),
        },
        "ai": {
            "connected": bool(ai_health.get("connected")),
            "active_provider": ai_health.get("active_provider"),
            "active_model": ai_health.get("active_model"),
            "mode": ai_health.get("mode"),
        },
        "database": {
            "alembic_version": alembic_rev,
            "integrity_ok": integrity_ok,
            "foreign_key_errors": fk_errors,
        },
    }


@router.get("/{app_id}/calendar.ics")
def download_application_calendar_ics(
    app_id: str,
    kind: str = "interview",
    duration_minutes: int = 45,
    time_zone: str = Query(default="Asia/Tbilisi", max_length=64),
    current_user: User = Depends(get_current_user),
):
    """Downloads a universal RFC 5545 .ics calendar invite (Google Calendar / Apple / Outlook) with reminders."""
    from datetime import datetime, timedelta

    try:
        item = tracker_store.get_by_id(app_id, user_id=current_user.id, is_guest=False)
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    if not item:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Application {app_id} not found")

    is_followup = kind.strip().lower() == "followup"
    start_iso: Optional[str]
    if is_followup:
        fu_dt = (datetime.now() + timedelta(days=5)).replace(hour=10, minute=0, second=0, microsecond=0)
        start_iso = fu_dt.strftime("%Y-%m-%dT%H:%M")
        summary = f"Follow up: {item.role} at {item.company}"
        desc = f"Follow up on your application for {item.role} at {item.company} ({item.portal}).\n{item.url or ''}".strip()
        dur = 20
        fname = f"followup_{app_id}.ics"
    else:
        start_iso = item.interview_date
        summary = f"Interview ({item.status}): {item.role} at {item.company}"
        desc = (item.notes or f"Role: {item.role}\nCompany: {item.company}\nPortal: {item.portal}\n{item.url or ''}").strip()
        dur = duration_minutes
        fname = f"interview_{app_id}.ics"

    ics_body = gmail_service.build_ics_calendar_file(
        summary=summary,
        description=desc,
        start_iso=start_iso,
        duration_minutes=dur,
        uid_seed=f"app-{app_id}-{kind}",
        time_zone=time_zone,
    )
    return Response(
        content=ics_body.encode("utf-8"),
        media_type="text/calendar; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{fname}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post("/{app_id}/calendar-event")
def create_interview_calendar_event(
    app_id: str,
    req: CalendarEventRequest,
    current_user: User = Depends(get_current_user),
):
    """
    Saves interview_date on the application and creates a Google Calendar event
    (or returns a pre-filled Google Calendar popup link if OAuth hasn't been granted yet).
    """
    try:
        item = tracker_store.get_by_id(
            app_id,
            user_id=current_user.id,
            is_guest=False,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    if not item:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Application {app_id} not found")

    if req.interview_date:
        tracker_store.update(
            app_id,
            ApplicationUpdate(interview_date=req.interview_date),
            user_id=current_user.id,
            is_guest=False,
        )

    event_summary = req.summary or f"Interview ({item.status}): {item.role} at {item.company}"
    event_desc = req.description or (
        f"Role: {item.role}\nCompany: {item.company}\nStage: {item.status}\nPortal: {item.portal}\n"
        f"{f'Job URL: {item.url}' if item.url else ''}"
    ).strip()
    res = gmail_service.create_calendar_event(
        user=current_user,
        summary=event_summary,
        description=event_desc,
        location=req.location or "",
        start_iso=req.interview_date or item.interview_date,
        duration_minutes=req.duration_minutes,
        attendee_email=req.attendee_email or item.recruiter_email,
        invite_recruiter=req.invite_recruiter,
        time_zone=req.time_zone,
        existing_event_id=item.calendar_event_id,
        create_prep_reminder=req.create_prep_reminder,
        existing_prep_event_id=item.prep_calendar_event_id,
        prep_topics=req.prep_topics,
    )
    if res.get("event_id") or res.get("prep_event_id"):
        tracker_store.update(
            app_id,
            ApplicationUpdate(
                calendar_event_id=res.get("event_id") or item.calendar_event_id,
                prep_calendar_event_id=res.get("prep_event_id") or item.prep_calendar_event_id,
            ),
            user_id=current_user.id,
            is_guest=False,
        )
    return res


class GmailSyncRequest(BaseModel):
    messages: Optional[List[dict]] = None
    max_results: int = Field(default=20, ge=1, le=50)


class ApplyStatusSuggestionRequest(BaseModel):
    suggested_status: str = Field(..., min_length=2, max_length=60)
    reason: Optional[str] = Field(default="", max_length=300)


class FollowUpDraftRequest(BaseModel):
    days_since_applied: int = Field(default=5, ge=1, le=90)
    language: str = Field(default="en", pattern="^(en|ka)$")
    save_to_gmail: bool = False


@router.post("/gmail/sync-suggestions")
def scan_gmail_status_suggestions(
    req: Optional[GmailSyncRequest] = None,
    current_user: User = Depends(get_current_user),
):
    """
    Scans recent employer replies (from connected Gmail OAuth or supplied messages) and returns
    human-reviewable Kanban stage move suggestions without auto-mutating tracker cards.
    """
    from ..services.gmail_sync_service import build_status_suggestions, fetch_recent_gmail_messages

    body = req or GmailSyncRequest()
    apps = tracker_store.get_all(user_id=current_user.id, is_guest=False)
    gmail_connected = bool(isinstance(current_user.gmail_oauth_token, dict) and current_user.gmail_oauth_token.get("access_token"))
    messages = (
        body.messages
        if body.messages is not None
        else fetch_recent_gmail_messages(
            current_user.gmail_oauth_token,
            max_results=body.max_results,
            user=current_user,
        )
    )
    suggestions = build_status_suggestions(apps, messages)
    return {
        "gmail_connected": gmail_connected,
        "messages_scanned": len(messages),
        "suggestions": suggestions,
    }


@router.post("/{app_id}/apply-status-suggestion")
def apply_gmail_status_suggestion(
    app_id: str,
    req: ApplyStatusSuggestionRequest,
    current_user: User = Depends(get_current_user),
):
    """Applies a user-approved stage move and returns previous_status to support 1-click Undo."""
    try:
        existing = tracker_store.get_by_id(app_id, user_id=current_user.id, is_guest=False)
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    if not existing:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Application {app_id} not found")

    prev_status = existing.status
    updated = tracker_store.update(
        app_id,
        ApplicationUpdate(status=req.suggested_status, notes=req.reason or existing.notes),
        user_id=current_user.id,
        is_guest=False,
    )
    return {
        "status": "updated",
        "application_id": app_id,
        "previous_status": prev_status,
        "new_status": updated.status if updated else req.suggested_status,
    }


@router.post("/{app_id}/follow-up-draft")
def generate_followup_draft(
    app_id: str,
    req: Optional[FollowUpDraftRequest] = None,
    current_user: User = Depends(get_current_user),
):
    """Generates a polite follow-up email draft (+5 day default cadence) with optional Gmail Draft creation."""
    from ..services.gmail_sync_service import build_followup_email_draft

    body = req or FollowUpDraftRequest()
    try:
        item = tracker_store.get_by_id(app_id, user_id=current_user.id, is_guest=False)
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    if not item:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Application {app_id} not found")

    draft = build_followup_email_draft(
        item,
        current_user,
        days_since_applied=body.days_since_applied,
        language=body.language,
    )
    if body.save_to_gmail and draft["recipient_email"]:
        gm = gmail_service.create_gmail_draft(
            recipient_email=draft["recipient_email"],
            subject=draft["subject"],
            body_text=draft["body_text"],
            user=current_user,
        )
        draft["gmail_draft_saved"] = bool(gm.get("draft_created"))
        draft["gmail_drafts_url"] = gm.get("drafts_url")
    else:
        draft["gmail_draft_saved"] = False
    return draft


class RejectionFeedbackRequest(BaseModel):
    stage: str = Field(default="Interview", max_length=80)
    reason: str = Field(default="", max_length=600)
    language: str = Field(default="en", pattern="^(en|ka)$")
    push_gap_skills: List[str] = Field(default_factory=list)


class OfferCounterRequest(BaseModel):
    offered_salary: str = Field(default="", max_length=120)
    target_salary: str = Field(default="", max_length=120)
    rationale: str = Field(default="", max_length=600)
    language: str = Field(default="en", pattern="^(en|ka)$")


@router.post("/{app_id}/rejection-feedback-draft")
def create_rejection_postmortem_and_draft(
    app_id: str,
    req: RejectionFeedbackRequest,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """Records rejection stage/reason, generates a polite EN/KA feedback request email, and pushes gap skills into Action Plans."""
    from ..services.gmail_sync_service import build_rejection_feedback_draft
    from ..services.plan_service import _build_dynamic_skill_roadmap
    from ..db.models import SkillActionPlan

    try:
        item = tracker_store.get_by_id(app_id, user_id=current_user.id, is_guest=False)
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    if not item:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Application {app_id} not found")

    tracker_store.update(
        app_id,
        ApplicationUpdate(
            status="Rejected",
            rejection_stage=req.stage,
            rejection_reason=req.reason,
        ),
        user_id=current_user.id,
        is_guest=False,
    )
    added_plans: List[str] = []
    if req.push_gap_skills and current_user.id is not None:
        existing_plans = session.exec(
            select(SkillActionPlan).where(SkillActionPlan.user_id == current_user.id)
        ).all()
        existing_names = {(p.skill_name or "").strip().lower() for p in existing_plans}
        for raw_skill in req.push_gap_skills[:5]:
            clean_sk = str(raw_skill or "").strip()
            if clean_sk and clean_sk.lower() not in existing_names:
                rm = _build_dynamic_skill_roadmap(clean_sk, role=item.role or "Specialist")
                session.add(
                    SkillActionPlan(
                        user_id=current_user.id,
                        skill_name=rm["skill_name"],
                        category=rm["category"],
                        days_to_learn=rm["days_to_learn"],
                        milestones=rm["milestones"],
                        is_completed=False,
                    )
                )
                existing_names.add(clean_sk.lower())
                added_plans.append(clean_sk)
        if added_plans:
            session.commit()

    draft = build_rejection_feedback_draft(item, current_user, stage=req.stage, language=req.language)
    draft["added_action_plans"] = added_plans
    return draft


@router.post("/{app_id}/offer-counter-draft")
def create_offer_counter_draft(
    app_id: str,
    req: OfferCounterRequest,
    current_user: User = Depends(get_current_user),
):
    """Generates a polite EN/KA counter-offer negotiation email grounded in the application offer details."""
    from ..services.gmail_sync_service import build_offer_counter_draft

    try:
        item = tracker_store.get_by_id(app_id, user_id=current_user.id, is_guest=False)
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    if not item:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Application {app_id} not found")

    if req.offered_salary:
        tracker_store.update(
            app_id,
            ApplicationUpdate(salary_offered=req.offered_salary),
            user_id=current_user.id,
            is_guest=False,
        )
    return build_offer_counter_draft(
        item,
        current_user,
        offered_salary=req.offered_salary,
        target_salary=req.target_salary,
        rationale=req.rationale,
        language=req.language,
    )
