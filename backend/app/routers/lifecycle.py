"""Lifecycle Copilot routes: Assessments, Networking CRM, Offer Comparator, Weekly OS, and Telegram Alerts."""

import logging
import os
import re
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlmodel import Session, col, select

from ..config import FRONTEND_URL, IS_PRODUCTION
from ..db.database import get_session
from ..db.models import (
    ApplicationRecord,
    ApplicationTracker,
    AssessmentTask,
    InterviewRound,
    NetworkingContact,
    SkillActionPlan,
    User,
    utc_now,
)
from ..db.profile_repository import ground_truth_store
from ..prompts import render_prompt_template
from ..services.assessment_service import generate_assessment_breakdown, review_assessment_draft
from ..services.auth_service import get_current_user
from ..services.b2b_tax_service import GEO_TAX_CONFIG, DEFAULT_FX_TO_GEL
from ..services.gemini_service import gemini_service, wrap_untrusted_input
from ..services.gmail_service import gmail_service
from ..services.telegram_service import telegram_service
from .tracker import get_or_create_app_tracker

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["Lifecycle CRM, Assessments, Offers & Weekly OS"])


# ---------------------------------------------------------------------------
# 1. Take-Home Assessment / Case Study Copilot
# ---------------------------------------------------------------------------

class AssessmentCreateRequest(BaseModel):
    title: str = Field(..., min_length=2, max_length=240)
    brief_text: str = Field(default="", max_length=15000)
    deadline_at: Optional[str] = None
    language: str = Field(default="auto", pattern="^(auto|en|ka)$")


class AssessmentUpdateRequest(BaseModel):
    title: Optional[str] = Field(default=None, max_length=240)
    brief_text: Optional[str] = Field(default=None, max_length=15000)
    deadline_at: Optional[str] = None
    checklist_json: Optional[List[Dict[str, Any]]] = None
    submission_notes: Optional[str] = Field(default=None, max_length=15000)
    status: Optional[str] = Field(default=None, max_length=32)


class AssessmentReviewRequest(BaseModel):
    draft_notes: str = Field(..., min_length=10, max_length=15000)
    language: str = Field(default="auto", pattern="^(auto|en|ka)$")


def _parse_iso_dt(raw: Optional[str]) -> Optional[datetime]:
    if not raw or not raw.strip():
        return None
    s = raw.strip()
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=UTC)
    except ValueError:
        for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M", "%Y-%m-%d"):
            try:
                return datetime.strptime(s[:19], fmt).replace(tzinfo=UTC)
            except ValueError:
                continue
    return None


@router.get("/applications/{app_id}/assessments")
def list_application_assessments(
    app_id: str,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    app_tracker = get_or_create_app_tracker(app_id, session, current_user=current_user)
    return session.exec(
        select(AssessmentTask)
        .where(AssessmentTask.application_id == app_tracker.id, AssessmentTask.user_id == current_user.id)
        .order_by(col(AssessmentTask.created_at).desc())
    ).all()


@router.post("/applications/{app_id}/assessments")
def create_application_assessment(
    app_id: str,
    req: AssessmentCreateRequest,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    app_tracker = get_or_create_app_tracker(app_id, session, current_user=current_user)
    lang = req.language if req.language in ("en", "ka") else (
        "ka" if re.search(r"[\u10A0-\u10FF]", f"{req.title} {req.brief_text}") else "en"
    )
    breakdown = generate_assessment_breakdown(
        title=req.title.strip(),
        brief_text=req.brief_text.strip(),
        role=app_tracker.job_title or "Specialist",
        company=app_tracker.company_name or "Company",
        language=lang,
    )
    task = AssessmentTask(
        user_id=current_user.id or 1,
        application_id=app_tracker.id or 0,
        title=req.title.strip(),
        brief_text=req.brief_text.strip(),
        deadline_at=_parse_iso_dt(req.deadline_at),
        checklist_json=breakdown["checklist"],
        edge_cases_json=breakdown["edge_cases"],
        rubric_json=breakdown["rubric"],
        status="IN_PROGRESS",
    )
    session.add(task)
    session.commit()
    session.refresh(task)
    return task


@router.patch("/applications/{app_id}/assessments/{task_id}")
def update_application_assessment(
    app_id: str,
    task_id: int,
    req: AssessmentUpdateRequest,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    app_tracker = get_or_create_app_tracker(app_id, session, current_user=current_user)
    task = session.get(AssessmentTask, task_id)
    if not task or task.application_id != app_tracker.id or task.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="Assessment task not found.")
    if req.title is not None:
        task.title = req.title.strip()
    if req.brief_text is not None:
        task.brief_text = req.brief_text.strip()
    if req.deadline_at is not None:
        task.deadline_at = _parse_iso_dt(req.deadline_at)
    if req.checklist_json is not None:
        task.checklist_json = req.checklist_json
    if req.submission_notes is not None:
        task.submission_notes = req.submission_notes
    if req.status is not None:
        task.status = req.status
    session.add(task)
    session.commit()
    session.refresh(task)
    return task


@router.post("/applications/{app_id}/assessments/{task_id}/review")
def review_application_assessment(
    app_id: str,
    task_id: int,
    req: AssessmentReviewRequest,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    app_tracker = get_or_create_app_tracker(app_id, session, current_user=current_user)
    task = session.get(AssessmentTask, task_id)
    if not task or task.application_id != app_tracker.id or task.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="Assessment task not found.")
    task.submission_notes = req.draft_notes
    session.add(task)
    session.commit()
    lang = req.language if req.language in ("en", "ka") else ("ka" if re.search(r"[\u10A0-\u10FF]", req.draft_notes) else "en")
    return review_assessment_draft(
        title=task.title,
        brief_text=task.brief_text,
        draft_notes=req.draft_notes,
        checklist=list(task.checklist_json or []),
        edge_cases=list(task.edge_cases_json or []),
        language=lang,
    )


@router.post("/applications/{app_id}/assessments/{task_id}/calendar-sync")
def sync_assessment_deadline_to_calendar(
    app_id: str,
    task_id: int,
    time_zone: str = "Asia/Tbilisi",
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    app_tracker = get_or_create_app_tracker(app_id, session, current_user=current_user)
    task = session.get(AssessmentTask, task_id)
    if not task or task.application_id != app_tracker.id or task.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="Assessment task not found.")
    start_iso = task.deadline_at.isoformat() if task.deadline_at else None
    res = gmail_service.create_calendar_event(
        user=current_user,
        summary=f"Assessment Deadline: {task.title} ({app_tracker.company_name})",
        description=f"Role: {app_tracker.job_title}\nBrief: {(task.brief_text or '')[:400]}",
        start_iso=start_iso,
        duration_minutes=60,
        time_zone=time_zone,
        invite_recruiter=False,
        existing_event_id=task.calendar_event_id,
        create_prep_reminder=False,
    )
    if res.get("event_id"):
        task.calendar_event_id = res["event_id"]
        session.add(task)
        session.commit()
    return res


# ---------------------------------------------------------------------------
# 2. Networking, Recruiter & Referral CRM
# ---------------------------------------------------------------------------

class ContactCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=160)
    role_title: str = Field(default="", max_length=160)
    company: str = Field(default="", max_length=160)
    contact_type: str = Field(default="RECRUITER", pattern="^(RECRUITER|HIRING_MANAGER|REFERRAL|ALUMNI)$")
    linkedin_url: Optional[str] = Field(default=None, max_length=512)
    email: Optional[str] = Field(default=None, max_length=254)
    status: str = Field(default="NEW", max_length=32)
    next_followup_at: Optional[str] = None
    notes: Optional[str] = Field(default=None, max_length=3000)
    application_id: Optional[int] = None


class ContactUpdateRequest(BaseModel):
    name: Optional[str] = Field(default=None, max_length=160)
    role_title: Optional[str] = Field(default=None, max_length=160)
    company: Optional[str] = Field(default=None, max_length=160)
    contact_type: Optional[str] = Field(default=None, pattern="^(RECRUITER|HIRING_MANAGER|REFERRAL|ALUMNI)$")
    linkedin_url: Optional[str] = Field(default=None, max_length=512)
    email: Optional[str] = Field(default=None, max_length=254)
    status: Optional[str] = Field(default=None, max_length=32)
    last_contacted_at: Optional[str] = None
    next_followup_at: Optional[str] = None
    notes: Optional[str] = Field(default=None, max_length=3000)


class OutreachGenerateRequest(BaseModel):
    contact_name: str = Field(..., min_length=1, max_length=160)
    contact_role: str = Field(default="Recruiter", max_length=160)
    company: str = Field(..., min_length=1, max_length=160)
    target_role: str = Field(default="Specialist", max_length=160)
    message_type: str = Field(
        default="linkedin_connection_note",
        pattern="^(linkedin_connection_note|hiring_manager_dm|referral_request|post_interview_thank_you|five_day_followup)$",
    )
    language: str = Field(default="en", pattern="^(en|ka)$")


@router.get("/contacts")
def list_all_contacts(
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    return session.exec(
        select(NetworkingContact)
        .where(NetworkingContact.user_id == current_user.id)
        .order_by(col(NetworkingContact.created_at).desc())
    ).all()


@router.post("/contacts")
def create_global_contact(
    req: ContactCreateRequest,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    validated_app_id: Optional[int] = None
    if req.application_id is not None:
        owned_app = session.get(ApplicationTracker, req.application_id)
        if not owned_app or owned_app.user_id != current_user.id:
            raise HTTPException(status_code=403, detail="Forbidden: linked application belongs to another user or does not exist.")
        validated_app_id = owned_app.id
    contact = NetworkingContact(
        user_id=current_user.id or 1,
        application_id=validated_app_id,
        name=req.name.strip(),
        role_title=req.role_title.strip(),
        company=req.company.strip(),
        contact_type=req.contact_type,
        linkedin_url=req.linkedin_url.strip() if req.linkedin_url else None,
        email=req.email.strip() if req.email else None,
        status=req.status,
        next_followup_at=_parse_iso_dt(req.next_followup_at),
        notes=req.notes,
    )
    session.add(contact)
    session.commit()
    session.refresh(contact)
    return contact


@router.get("/applications/{app_id}/contacts")
def list_application_contacts(
    app_id: str,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    app_tracker = get_or_create_app_tracker(app_id, session, current_user=current_user)
    return session.exec(
        select(NetworkingContact)
        .where(NetworkingContact.user_id == current_user.id, NetworkingContact.application_id == app_tracker.id)
        .order_by(col(NetworkingContact.created_at).desc())
    ).all()


@router.post("/applications/{app_id}/contacts")
def create_application_contact(
    app_id: str,
    req: ContactCreateRequest,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    app_tracker = get_or_create_app_tracker(app_id, session, current_user=current_user)
    contact = NetworkingContact(
        user_id=current_user.id or 1,
        application_id=app_tracker.id,
        name=req.name.strip(),
        role_title=req.role_title.strip(),
        company=(req.company or app_tracker.company_name or "").strip(),
        contact_type=req.contact_type,
        linkedin_url=req.linkedin_url.strip() if req.linkedin_url else None,
        email=req.email.strip() if req.email else None,
        status=req.status,
        next_followup_at=_parse_iso_dt(req.next_followup_at),
        notes=req.notes,
    )
    session.add(contact)
    session.commit()
    session.refresh(contact)
    return contact


@router.patch("/contacts/{contact_id}")
def update_contact(
    contact_id: int,
    req: ContactUpdateRequest,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    contact = session.get(NetworkingContact, contact_id)
    if not contact or contact.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="Contact not found.")
    for fld in ("name", "role_title", "company", "contact_type", "linkedin_url", "email", "status", "notes"):
        val = getattr(req, fld)
        if val is not None:
            setattr(contact, fld, val.strip() if isinstance(val, str) else val)
    if req.last_contacted_at is not None:
        contact.last_contacted_at = _parse_iso_dt(req.last_contacted_at)
    if req.next_followup_at is not None:
        contact.next_followup_at = _parse_iso_dt(req.next_followup_at)
    session.add(contact)
    session.commit()
    session.refresh(contact)
    return contact


@router.delete("/contacts/{contact_id}")
def delete_contact(
    contact_id: int,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    contact = session.get(NetworkingContact, contact_id)
    if not contact or contact.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="Contact not found.")
    session.delete(contact)
    session.commit()
    return {"status": "deleted", "id": contact_id}


def _fallback_outreach_message(req: OutreachGenerateRequest, cand_name: str, top_skills: str) -> Dict[str, Any]:
    is_ka = req.language == "ka"
    first_name = req.contact_name.split()[0]
    if req.message_type == "linkedin_connection_note":
        body = (
            f"გამარჯობა {first_name}, დავინტერესდი {req.company}-ის „{req.target_role}“ პოზიციით ({top_skills}). მოხარული ვიქნები LinkedIn-ზე დაკავშირებით — {cand_name}"
            if is_ka
            else f"Hi {first_name}, I just applied for the {req.target_role} role at {req.company} (background in {top_skills}) and would love to connect here. — {cand_name}"
        )[:295]
        return {"subject": "", "body": body, "char_count": len(body)}
    if req.message_type == "referral_request":
        subj = f"რეკომენდაციის თხოვნა: {req.target_role} @ {req.company}" if is_ka else f"Quick question about {req.target_role} at {req.company}"
        body = (
            f"გამარჯობა {first_name},\n\nვნახე {req.company}-ის „{req.target_role}“ ვაკანსია და ჩემი გამოცდილება ({top_skills}) კარგად ემთხვევა მოთხოვნებს. "
            f"თუ შესაძლებელია, დიდად დავაფასებდი მოკლე რჩევას ან შიდა რეკომენდაციას.\n\nმადლობა,\n{cand_name}"
            if is_ka
            else f"Hi {first_name},\n\nI noticed the {req.target_role} opening at {req.company} and my verified background in {top_skills} aligns closely with the role. "
            f"If you have a minute, I'd really appreciate any brief advice on the team — or a referral if you feel comfortable after reviewing my CV.\n\nBest,\n{cand_name}"
        )
        return {"subject": subj, "body": body, "char_count": len(body)}
    if req.message_type == "post_interview_thank_you":
        subj = f"მადლობა გასაუბრებისთვის — {req.target_role}" if is_ka else f"Thank you for our conversation — {req.target_role}"
        body = (
            f"მოგესალმებით {first_name},\n\nდიდი მადლობა დღევანდელი გასაუბრებისთვის {req.company}-ის „{req.target_role}“ პოზიციაზე. "
            f"კიდევ უფრო დავინტერესდი თქვენი გუნდის ამოცანებით და სიამოვნებით მოგაწვდით დამატებით დეტალებს.\n\nპატივისცემით,\n{cand_name}"
            if is_ka
            else f"Hi {first_name},\n\nThank you for taking the time to speak with me about the {req.target_role} role at {req.company}. "
            f"Learning more about your team's priorities reinforced my enthusiasm for contributing with my {top_skills} background.\n\nBest regards,\n{cand_name}"
        )
        return {"subject": subj, "body": body, "char_count": len(body)}
    subj = f"{req.target_role} — {cand_name}"
    body = (
        f"გამარჯობა {first_name},\n\nგამოვაგზავნე განაცხადი {req.company}-ის „{req.target_role}“ პოზიციაზე ({top_skills}). "
        f"მოხარული ვიქნები, თუ მოკლე კომუნიკაციით დავაზუსტებთ, როგორ შემიძლია თქვენს გუნდს დავეხმარო.\n\nპატივისცემით,\n{cand_name}"
        if is_ka
        else f"Hi {first_name},\n\nI recently applied for the {req.target_role} position at {req.company}. With hands-on strengths in {top_skills}, "
        f"I'd welcome the chance to connect briefly and share how I can help the team.\n\nBest,\n{cand_name}"
    )
    return {"subject": subj, "body": body, "char_count": len(body)}


@router.post("/contacts/generate-outreach")
def generate_contact_outreach(
    req: OutreachGenerateRequest,
    current_user: User = Depends(get_current_user),
):
    """Generates grounded EN/KA networking outreach messages (LinkedIn <= 300 chars, Cold DM, Referral, Thank-You, Follow-Up)."""
    gt = ground_truth_store.get_data(owner_email=current_user.email, user_id=current_user.id)
    cand = gt.get("candidate") or {}
    cand_name = str(cand.get("full_name") or current_user.full_name or "Candidate").strip()
    skills = [str(s) for s in ((gt.get("skills") or {}).get("core") or [])[:8]]
    top_skills = ", ".join(skills[:4]) or "relevant domain skills"

    if gemini_service.is_available:
        try:
            _, c_w = wrap_untrusted_input(
                "candidate_profile",
                f"Name: {cand_name}\nHeadline: {cand.get('headline', '')}\nSkills: {', '.join(skills)}",
                1200,
            )
            prompt, _ = render_prompt_template(
                "outreach_craft",
                language_directive="Georgian (ქართული)" if req.language == "ka" else "English",
                message_type=req.message_type,
                contact_name=req.contact_name,
                contact_role=req.contact_role,
                company=req.company,
                target_role=req.target_role,
                candidate_wrapped=c_w,
            )
            parsed = gemini_service.generate_json(prompt, task_type="outreach_craft", model_tier="fast", temperature=0.3, ttl_seconds=1800)
            if isinstance(parsed, dict) and parsed.get("body"):
                body = str(parsed["body"]).strip()
                if req.message_type == "linkedin_connection_note" and len(body) > 300:
                    body = body[:297].rstrip() + "..."
                return {"subject": str(parsed.get("subject") or ""), "body": body, "char_count": len(body)}
        except Exception as exc:
            logger.warning("Gemini outreach generation fallback: %s", exc)

    return _fallback_outreach_message(req, cand_name, top_skills)


# ---------------------------------------------------------------------------
# 3. Offer Comparator (Georgia Tax Code: Local 20%+2% vs Remote B2B 1% IE)
# ---------------------------------------------------------------------------

class OfferOptionInput(BaseModel):
    label: str = Field(..., min_length=1, max_length=120)
    company: str = Field(default="", max_length=120)
    contract_type: str = Field(default="LOCAL_EMPLOYMENT", pattern="^(LOCAL_EMPLOYMENT|REMOTE_B2B_IE)$")
    monthly_gross: float = Field(..., gt=0)
    currency: str = Field(default="GEL", pattern="^(GEL|USD|EUR|GBP)$")
    pto_days: int = Field(default=24, ge=0, le=60)
    health_insurance_gel_monthly: float = Field(default=0.0, ge=0)
    annual_bonus_gel: float = Field(default=0.0, ge=0)
    remote_mode: str = Field(default="HYBRID", pattern="^(REMOTE|HYBRID|ONSITE)$")


class OfferCompareRequest(BaseModel):
    offers: List[OfferOptionInput] = Field(..., min_length=2, max_length=5)


@router.post("/applications/offer-compare")
def compare_job_offers(
    req: OfferCompareRequest,
    _current_user: User = Depends(get_current_user),
):
    """Side-by-side net take-home & total value comparison: Georgian Local Employment (20% PIT + 2% pension) vs Remote B2B 1% IE."""
    pit = float(GEO_TAX_CONFIG["labor_pit_rate"])
    pension = float(GEO_TAX_CONFIG["labor_employee_pension_rate"])
    ie_low = float(GEO_TAX_CONFIG["small_business_rate_under_cap"])
    ie_high = float(GEO_TAX_CONFIG["small_business_rate_over_cap"])
    cap_gel = float(GEO_TAX_CONFIG["small_business_cap_gel"])

    results: List[Dict[str, Any]] = []
    for off in req.offers:
        fx = DEFAULT_FX_TO_GEL.get(off.currency.upper(), 1.0)
        gross_gel = round(off.monthly_gross * fx, 2)
        annual_gross_gel = round(gross_gel * 12.0, 2)
        if off.contract_type == "REMOTE_B2B_IE":
            tax_rate = ie_low if annual_gross_gel <= cap_gel else ie_high
            monthly_tax = round(gross_gel * tax_rate, 2)
            monthly_pension = 0.0
        else:
            monthly_pension = round(gross_gel * pension, 2)
            monthly_tax = round((gross_gel - monthly_pension) * pit, 2)
            tax_rate = round((monthly_tax + monthly_pension) / gross_gel, 4)

        monthly_net_gel = round(gross_gel - monthly_tax - monthly_pension, 2)
        daily_net = monthly_net_gel / 21.5
        pto_value_annual = round(max(0, off.pto_days - 20) * daily_net, 2)
        total_annual_net_gel = round(
            monthly_net_gel * 12.0 + off.health_insurance_gel_monthly * 12.0 + off.annual_bonus_gel * (1 - tax_rate) + pto_value_annual,
            2,
        )
        results.append({
            "label": off.label,
            "company": off.company,
            "contract_type": off.contract_type,
            "currency": off.currency,
            "monthly_gross_original": off.monthly_gross,
            "monthly_gross_gel": gross_gel,
            "monthly_tax_gel": monthly_tax,
            "monthly_pension_gel": monthly_pension,
            "effective_tax_rate_pct": round(tax_rate * 100, 2),
            "monthly_net_gel": monthly_net_gel,
            "monthly_net_usd": round(monthly_net_gel / DEFAULT_FX_TO_GEL["USD"], 2),
            "total_annual_value_gel": total_annual_net_gel,
            "pto_days": off.pto_days,
            "health_insurance_gel_monthly": off.health_insurance_gel_monthly,
            "remote_mode": off.remote_mode,
        })

    best = max(results, key=lambda r: r["total_annual_value_gel"])
    return {
        "offers": results,
        "recommended_label": best["label"],
        "disclaimer": GEO_TAX_CONFIG["disclaimer"],
        "citation": GEO_TAX_CONFIG["citation"],
    }


# ---------------------------------------------------------------------------
# 4. Weekly Job-Search OS & Hiring Conversion Funnel
# ---------------------------------------------------------------------------

class WeeklyGoalsUpdateRequest(BaseModel):
    tailored_applications: int = Field(default=5, ge=1, le=50)
    recruiter_outreaches: int = Field(default=5, ge=1, le=50)
    mock_answers: int = Field(default=5, ge=1, le=50)
    skill_milestones: int = Field(default=5, ge=1, le=50)


@router.get("/applications/weekly-os")
def get_weekly_job_search_os(
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """Returns Weekly Momentum Goal progress + 6-stage Hiring Conversion Funnel with automatic bottleneck diagnostics."""
    now = utc_now()
    week_ago = now - timedelta(days=7)
    db_user = session.get(User, current_user.id) if current_user.id else None
    goals = dict((db_user.weekly_goals_json if db_user and isinstance(db_user.weekly_goals_json, dict) else None) or {
        "tailored_applications": 5,
        "recruiter_outreaches": 5,
        "mock_answers": 5,
        "skill_milestones": 5,
    })

    apps = session.exec(select(ApplicationRecord).where(ApplicationRecord.user_id == current_user.id)).all()
    contacts = session.exec(select(NetworkingContact).where(NetworkingContact.user_id == current_user.id)).all()
    rounds = session.exec(select(InterviewRound).where(InterviewRound.user_id == current_user.id)).all()
    plans = session.exec(select(SkillActionPlan).where(SkillActionPlan.user_id == current_user.id)).all()

    def _is_recent(dt: Optional[datetime]) -> bool:
        if not dt:
            return False
        cmp = dt if dt.tzinfo else dt.replace(tzinfo=UTC)
        return cmp >= week_ago

    weekly_apps = sum(1 for a in apps if _is_recent(a.applied_at or a.updated_at))
    weekly_outreaches = sum(1 for c in contacts if _is_recent(c.last_contacted_at or c.created_at))
    weekly_mocks = 0
    for r in rounds:
        if r.reflection_notes:
            try:
                import json as _json
                parsed = _json.loads(r.reflection_notes)
                for ev in (parsed.get("mock_evaluations") or []):
                    if _is_recent(_parse_iso_dt(ev.get("evaluated_at"))):
                        weekly_mocks += 1
            except Exception as exc:
                logger.debug("Skipping non-JSON interview reflection notes: %s", exc)
    weekly_milestones = sum(
        1 for p in plans for m in (p.milestones or [])
        if isinstance(m, dict) and m.get("completed")
    )

    stage_order = ["APPLIED", "HR_SCREEN", "ASSESSMENT", "TECH_INTERVIEW", "FINAL_INTERVIEW", "OFFER"]
    stage_rank = {st: idx for idx, st in enumerate(stage_order)}
    funnel_counts = {st: 0 for st in stage_order}
    for a in apps:
        st_up = (a.submission_status or "").upper()
        if st_up == "SUBMITTED":
            st_up = "APPLIED"
        if st_up in stage_rank:
            for idx in range(stage_rank[st_up] + 1):
                funnel_counts[stage_order[idx]] += 1
        elif st_up == "REJECTED":
            funnel_counts["APPLIED"] += 1

    # Bottleneck diagnostic
    applied_n = funnel_counts["APPLIED"]
    hr_n = funnel_counts["HR_SCREEN"]
    tech_n = funnel_counts["TECH_INTERVIEW"]
    offer_n = funnel_counts["OFFER"]
    if applied_n < 3:
        bottleneck = {
            "key": "discovery_tailoring",
            "stage": "Discovery & Tailoring",
            "message": "Send at least 5 targeted, tailored applications this week to build pipeline momentum.",
        }
    elif hr_n == 0 or (hr_n / max(1, applied_n)) < 0.15:
        bottleneck = {
            "key": "applied_to_hr",
            "stage": "Applied → HR Screening",
            "message": "Low callback rate (<15%). Tighten CV headline/keyword match in CV Studio and send Hiring Manager notes via Contacts CRM.",
        }
    elif tech_n > 0 and offer_n == 0:
        bottleneck = {
            "key": "interview_to_offer",
            "stage": "Interview → Offer",
            "message": "You are earning interviews! Focus on Voice Mock Drills, Company Dossiers, and structured STAR trade-offs.",
        }
    else:
        bottleneck = {
            "key": "healthy_pipeline",
            "stage": "Healthy Pipeline",
            "message": "Balanced conversion across stages. Maintain steady weekly outreach and follow-ups.",
        }

    metrics: List[Dict[str, Any]] = [
        {"key": "tailored_applications", "label": "Tailored Applications", "current": weekly_apps, "target": int(goals.get("tailored_applications", 5))},
        {"key": "recruiter_outreaches", "label": "Recruiter Outreaches", "current": weekly_outreaches, "target": int(goals.get("recruiter_outreaches", 5))},
        {"key": "mock_answers", "label": "Mock Answers", "current": weekly_mocks, "target": int(goals.get("mock_answers", 5))},
        {"key": "skill_milestones", "label": "Skill Milestones", "current": weekly_milestones, "target": int(goals.get("skill_milestones", 5))},
    ]
    overall_pct = int(round(sum(min(1.0, int(m["current"]) / max(1, int(m["target"]))) for m in metrics) / len(metrics) * 100))

    return {
        "overall_momentum_pct": overall_pct,
        "weekly_goals": metrics,
        "funnel": [
            {"stage_key": "APPLIED", "stage": "Applied", "count": funnel_counts["APPLIED"]},
            {"stage_key": "HR_SCREEN", "stage": "HR Screening", "count": funnel_counts["HR_SCREEN"]},
            {"stage_key": "ASSESSMENT", "stage": "Assessment / Case", "count": funnel_counts["ASSESSMENT"]},
            {"stage_key": "TECH_INTERVIEW", "stage": "Technical / Role", "count": funnel_counts["TECH_INTERVIEW"]},
            {"stage_key": "FINAL_INTERVIEW", "stage": "Final Round", "count": funnel_counts["FINAL_INTERVIEW"]},
            {"stage_key": "OFFER", "stage": "Offer", "count": funnel_counts["OFFER"]},
        ],
        "bottleneck": bottleneck,
    }


@router.put("/applications/weekly-os/goals")
def update_weekly_goals(
    req: WeeklyGoalsUpdateRequest,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    db_user = session.get(User, current_user.id)
    if not db_user:
        raise HTTPException(status_code=404, detail="User not found.")
    db_user.weekly_goals_json = req.model_dump()
    session.add(db_user)
    session.commit()
    return {"status": "updated", "weekly_goals": db_user.weekly_goals_json}


# ---------------------------------------------------------------------------
# 5. Telegram Instant Vacancy & Interview Alerts
# ---------------------------------------------------------------------------

class TelegramConnectRequest(BaseModel):
    telegram_chat_id: str = Field(..., min_length=3, max_length=64)
    telegram_min_score: int = Field(default=80, ge=50, le=100)
    preferred_language: str = Field(default="en", pattern="^(en|ka)$")


@router.get("/notifications/telegram/status")
def get_telegram_status(
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    db_user = session.get(User, current_user.id)
    return {
        "bot_configured": telegram_service.is_configured(),
        "connected": bool(db_user and db_user.telegram_chat_id),
        "telegram_chat_id": db_user.telegram_chat_id if db_user else None,
        "telegram_min_score": db_user.telegram_min_score if db_user else 80,
        "preferred_language": (db_user.preferred_language if db_user else "en") or "en",
    }


@router.post("/notifications/telegram/connect")
def connect_telegram_alerts(
    req: TelegramConnectRequest,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    db_user = session.get(User, current_user.id)
    if not db_user:
        raise HTTPException(status_code=404, detail="User not found.")
    from ..services.chat_link import check_bound
    check_bound(db_user, req.telegram_chat_id)
    db_user.telegram_chat_id = req.telegram_chat_id.strip()
    db_user.telegram_min_score = req.telegram_min_score
    db_user.preferred_language = req.preferred_language
    session.add(db_user)
    session.commit()

    welcome_sent = False
    if telegram_service.is_configured():
        msg = (
            "✅ TalentFlow AI Telegram შეტყობინებები ჩართულია! მიიღებთ მყისიერ ვაკანსიებს და ინტერვიუს შეხსენებებს."
            if req.preferred_language == "ka"
            else "✅ TalentFlow AI Telegram alerts connected! You'll receive instant high-match vacancies and interview reminders."
        )
        welcome_sent = bool(telegram_service.send_message(db_user.telegram_chat_id, msg).get("sent"))

    return {
        "status": "connected",
        "bot_configured": telegram_service.is_configured(),
        "welcome_sent": welcome_sent,
        "telegram_chat_id": db_user.telegram_chat_id,
        "telegram_min_score": db_user.telegram_min_score,
        "preferred_language": db_user.preferred_language,
    }


@router.post("/notifications/telegram/test")
def send_telegram_test_alert(
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    db_user = session.get(User, current_user.id)
    if not db_user or not db_user.telegram_chat_id:
        raise HTTPException(status_code=400, detail="Connect your Telegram Chat ID first.")
    sample = telegram_service.format_vacancy_alert(
        {"title": "Sample Role", "company": "TalentFlow Verified Employer", "suitability_score": 92, "portal": "jobs.ge", "url": FRONTEND_URL},
        language=db_user.preferred_language or "en",
        frontend_url=FRONTEND_URL,
    )
    return telegram_service.send_message(db_user.telegram_chat_id, sample, parse_mode="HTML")


@router.post("/notifications/telegram/webhook")
def handle_telegram_webhook(
    payload: Dict[str, Any],
    x_telegram_bot_api_secret_token: Optional[str] = Header(default=None),
    session: Session = Depends(get_session),
):
    """Lightweight Telegram Bot webhook handling /start, /today, /interviews, and /help with secret-token validation."""
    expected_secret = (os.getenv("TELEGRAM_WEBHOOK_SECRET") or "").strip()
    if expected_secret:
        provided = (x_telegram_bot_api_secret_token or "").strip()
        if not provided or not secrets.compare_digest(provided, expected_secret):
            raise HTTPException(status_code=403, detail="Invalid Telegram webhook secret token.")
    elif IS_PRODUCTION or telegram_service.is_configured():
        raise HTTPException(
            status_code=503,
            detail="TELEGRAM_WEBHOOK_SECRET must be configured in production before enabling the Telegram webhook.",
        )
    msg = payload.get("message") or payload.get("edited_message") or {}
    chat_id = str((msg.get("chat") or {}).get("id") or payload.get("chat_id") or "").strip()
    text = str(msg.get("text") or payload.get("text") or "/help").strip()
    if not chat_id:
        return {"ok": True, "ignored": True}
    if text.startswith("/start "):
        from ..services.chat_link import consume
        if not expected_secret or not payload.get("message") or (msg.get("chat") or {}).get("type") != "private" or str(
            (msg.get("from") or {}).get("id")
        ) != chat_id:
            return {"ok": True, "ignored": True}
        return {"ok": True, "linked": consume(session, chat_id, text[7:].strip())}
    if not expected_secret or (msg.get("chat") or {}).get("type") != "private" or str(
        (msg.get("from") or {}).get("id")
    ) != chat_id:
        return {"ok": True, "ignored": True}
    if payload.get("update_id") is not None:
        from ..services.delivery_claims import acquire
        if not acquire("telegram:" + str(payload["update_id"])):
            return {"ok": True, "ignored": True}
    return {"ok": True, **telegram_service.handle_bot_command(chat_id, text, session)}


@router.post("/notifications/telegram/link")
def create_chat_link(session: Session = Depends(get_session), current_user: User = Depends(get_current_user)):
    from ..services.chat_link import issue
    return issue(session, current_user)


@router.delete("/notifications/telegram/link")
def remove_chat_link(session: Session = Depends(get_session), current_user: User = Depends(get_current_user)):
    from ..services.chat_link import unlink
    user = session.get(User, current_user.id)
    if user:
        unlink(session, user)
    return {"connected": False}
