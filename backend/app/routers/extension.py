import logging
import re
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import quote
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import FileResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from sqlmodel import Session, col, select
from starlette.concurrency import run_in_threadpool

from ..db.database import engine, get_session, init_db
from ..db.document_repository import record_candidate_document, resolve_owned_generated_document
from ..db.models import ApplicationTracker, User
from ..db.tracker_repository import DB_TO_UI_STATUS, tracker_store
from ..services.answer_service import load_live_candidate_profile
from ..services.auth_service import decode_access_token, get_user_by_email
from ..services.cv_generator_service import cv_generator_service
from ..services.gemini_service import gemini_service
from ..services.gmail_service import gmail_service
from ..services.matcher_service import matcher_service
from ..services.matching.gates import build_vacancy_gaps, run_gate_pipeline
from ..services.salary_service import salary_service
from ..db.profile_repository import ground_truth_store

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/extension", tags=["Chrome Extension Copilot"])
_ext_bearer = HTTPBearer(auto_error=False)


def require_extension_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_ext_bearer),
    session: Session = Depends(get_session),
) -> User:
    """Strictly requires a valid Bearer JWT from the logged-in user (no anonymous guest fallback)."""
    if not credentials or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Extension authentication required. Please sign in with your TalentFlow account.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    payload = decode_access_token(credentials.credentials)
    if not payload or not payload.get("sub"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired session token. Please sign in again.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    user = get_user_by_email(session, str(payload["sub"]))
    if not user or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account not found or inactive.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def _infer_portal(url: str, hint: Optional[str] = None) -> str:
    if hint and hint.strip() and hint.strip().lower() not in ("auto", "unknown"):
        return hint.strip().lower()
    low = (url or "").lower()
    for token, name in [
        ("linkedin.com", "linkedin.com"),
        ("myworkdayjobs.com", "workday"),
        ("greenhouse.io", "greenhouse"),
        ("lever.co", "lever"),
        ("djinni.co", "djinni.co"),
        ("dou.ua", "dou.ua"),
        ("vacancy.hr.gov.ge", "hr.gov.ge"),
        ("hr.gov.ge", "hr.gov.ge"),
        ("jobs.ge", "jobs.ge"),
        ("headhunter.ge", "headhunter.ge"),
        ("hr.ge", "hr.ge"),
        ("justjoin.it", "justjoin.it"),
    ]:
        if token in low:
            return name
    return "generic"


def _match_select_option(raw_answer: str, options: List[str]) -> str:
    if not options:
        return raw_answer
    ans_low = raw_answer.strip().lower()
    for opt in options:
        if opt.strip().lower() == ans_low:
            return opt
    if ans_low.startswith("yes"):
        for opt in options:
            if opt.strip().lower().startswith(("yes", "true", "დიახ")):
                return opt
    if ans_low.startswith("no"):
        for opt in options:
            if opt.strip().lower().startswith(("no", "false", "არა")):
                return opt
    for opt in options:
        opt_l = opt.strip().lower()
        if opt_l and (opt_l in ans_low or ans_low in opt_l):
            return opt
    return ""


class FormFieldSchema(BaseModel):
    field_id: str
    name: Optional[str] = None
    label: str = ""
    field_type: str = "text"
    placeholder: Optional[str] = None
    required: bool = False
    options: List[str] = Field(default_factory=list)


class PrepareApplicationRequest(BaseModel):
    url: str
    portal: Optional[str] = None
    job_title: Optional[str] = ""
    company_name: Optional[str] = ""
    location: Optional[str] = ""
    job_description: Optional[str] = ""
    raw_page_text: Optional[str] = ""
    cv_language: Optional[str] = None
    fields: List[FormFieldSchema] = Field(default_factory=list)
    force_regenerate: bool = False


class FieldAnswerItem(BaseModel):
    field_id: str
    label: str
    field_type: str
    value: str
    confidence: float = 0.92
    source: str = "candidate_profile"


class PrepareApplicationResponse(BaseModel):
    status: str = "ready"
    portal: str
    job_title: str
    company_name: str
    extraction_failed: bool = False
    already_applied: bool = False
    existing_application: Optional[Dict[str, Any]] = None
    match_score: float
    match_tier: str
    seniority_warning: Optional[str] = None
    seniority_blocked: bool = False
    matched_skills: List[str] = Field(default_factory=list)
    missing_skills: List[str] = Field(default_factory=list)
    gaps: List[Dict[str, str]] = Field(default_factory=list)
    match_explanation: List[Dict[str, Any]] = Field(default_factory=list)
    salary_info: Dict[str, Any]
    company_intel: Dict[str, Any]
    tailored_cv: Dict[str, Any]
    cover_letter: str
    motivational_letter: str = ""
    applicant_summary: str
    field_answers: List[FieldAnswerItem] = Field(default_factory=list)


class LogApplicationRequest(BaseModel):
    company_name: str = Field(..., min_length=1)
    job_title: str = Field(..., min_length=1)
    job_url: str = Field(..., min_length=1)
    portal: str = "custom"
    salary_offered: Optional[str] = None
    cv_pdf_path: Optional[str] = None
    cover_letter_text: Optional[str] = None
    status: str = "APPLIED"


class PrepareGmailDraftRequest(BaseModel):
    recipient_email: str = Field(..., min_length=3)
    company_name: str = Field(..., min_length=1)
    job_title: str = Field(..., min_length=1)
    job_url: str = Field(..., min_length=1)
    portal: str = "custom"
    cover_letter: str = ""
    pdf_filename: Optional[str] = None
    docx_filename: Optional[str] = None
    salary_offered: Optional[str] = None
    mark_applied: bool = True


@router.get("/profile")
def get_extension_profile(current_user: User = Depends(require_extension_user)) -> Dict[str, Any]:
    """Returns the live CandidateProfile summary for the authenticated extension user."""
    live = load_live_candidate_profile(current_user.email)
    uploaded = bool(live and live.get("user_uploaded", False))
    if not uploaded:
        return {
            "user_email": current_user.email,
            "full_name": current_user.full_name or "",
            "primary_role": "",
            "detected_industry": "",
            "target_industry": "",
            "years_of_experience": 0.0,
            "verified_skills": [],
            "profile_uploaded": False,
        }

    gt = ground_truth_store.get_data(owner_email=current_user.email)
    cand = gt.get("candidate", {})
    skills_md = live.get("skills_markdown") or gt.get("skills_md_raw") or ""
    parsed_md = ground_truth_store.parse_profile_from_md(skills_md) if skills_md else {}

    exp_val = live.get("years_of_experience")
    if exp_val is None:
        exp_val = live.get("experience_years")
    return {
        "user_email": current_user.email,
        "full_name": live.get("full_name") or parsed_md.get("full_name") or current_user.full_name or cand.get("full_name", "Candidate"),
        "primary_role": live.get("primary_role") or parsed_md.get("headline") or cand.get("headline", "Specialist"),
        "detected_industry": live.get("detected_industry") or "General Professional",
        "target_industry": live.get("target_industry") or "general_professional",
        "years_of_experience": float(exp_val) if exp_val is not None else None,
        "experience_status": live.get("experience_status") or ("confirmed" if exp_val is not None else "unknown"),
        "verified_skills": list(live.get("verified_skills") or live.get("all_skills") or parsed_md.get("skills") or [])[:25],
        "profile_uploaded": True,
    }


@router.post("/upload-skills")
async def extension_upload_skills(
    request: Request,
    current_user: User = Depends(require_extension_user),
) -> Dict[str, Any]:
    """Allows the Chrome Extension user to upload or refresh their CV/profile (.pdf, .docx, .md, .txt)."""
    import base64
    from ..services.cv_parser_service import cv_parser_service

    md_text = ""
    raw_bytes: Optional[bytes] = None
    filename = "skills.md"
    content_type = (request.headers.get("content-type") or "").lower()

    if "application/json" in content_type:
        try:
            body = await request.json()
        except Exception:
            body = {}
        body = body or {}
        filename = str(body.get("filename") or "skills.md")
        if body.get("content_base64"):
            b64_str = str(body.get("content_base64") or "")
            if "," in b64_str and b64_str.startswith("data:"):
                b64_str = b64_str.split(",", 1)[1]
            try:
                raw_bytes = base64.b64decode(b64_str)
            except Exception as dec_err:
                raise HTTPException(status_code=400, detail=f"Invalid base64 CV payload: {dec_err}")
        else:
            md_text = str(body.get("content") or "")
    else:
        form = await request.form()
        uploaded_file = form.get("file")
        if uploaded_file is not None and hasattr(uploaded_file, "read"):
            filename = getattr(uploaded_file, "filename", None) or "skills.md"
            raw_bytes = await uploaded_file.read()
        elif form.get("content") is not None:
            md_text = str(form.get("content") or "")

    if raw_bytes is not None:
        try:
            md_text = await run_in_threadpool(cv_parser_service.extract_text_from_bytes, raw_bytes, filename=filename)
        except ValueError as parse_err:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(parse_err))

    if not md_text.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please provide a non-empty .pdf, .docx, .md, or .txt CV/skills profile.",
        )

    def _sync_extension_upload() -> Dict[str, Any]:
        profile = ground_truth_store.ingest_skills_markdown(
            md_text,
            owner_email=current_user.email,
            user_id=current_user.id,
        )
        synced_cv_versions = cv_generator_service.sync_user_cv_versions(
            user_id=current_user.id,
            owner_email=current_user.email,
        )
        gt = ground_truth_store.get_data(owner_email=current_user.email, user_id=current_user.id)
        completeness_score, missing_fields = cv_parser_service.compute_missing_fields(gt)
        ps = dict(profile.parsed_skills or {})
        return {
            "status": "success",
            "user_email": current_user.email,
            "full_name": profile.full_name,
            "synced_cv_versions": synced_cv_versions,
            "primary_role": ps.get("primary_role") or ps.get("headline") or "Specialist",
            "detected_industry": ps.get("detected_industry") or "General Professional",
            "target_industry": ps.get("target_industry") or "general_professional",
            "years_of_experience": float(profile.experience_years) if profile.experience_years is not None else None,
            "experience_status": ps.get("experience_status") or ("confirmed" if profile.experience_years is not None else "unknown"),
            "verified_skills": list(ps.get("verified_skills") or ps.get("all_skills") or [])[:25],
            "profile_uploaded": True,
            "filename": filename,
            "completeness_score": completeness_score,
            "missing_fields": missing_fields,
        }

    return await run_in_threadpool(_sync_extension_upload)


@router.post("/prepare-application", response_model=PrepareApplicationResponse)
def prepare_application(
    req: PrepareApplicationRequest,
    current_user: User = Depends(require_extension_user),
) -> PrepareApplicationResponse:
    """
    Universal Copilot Analyzer & Form Solver for LinkedIn, Workday, Greenhouse, Lever, and Georgian portals:
    1. Resolves honest Job Title & Employer (never hallucinates mock companies if DOM extraction fails).
    2. Loads the authenticated user's live CandidateProfile and runs matcher_service strict <=2.0 yr gate.
    3. Extracts explicit salary or builds benchmark estimate via salary_service.
    4. Summarizes company & role talking points via Gemini / heuristic fallback.
    5. Builds tailored ATS PDF + DOCX resume for direct DataTransfer attachment.
    6. Generates grounded per-field answers matching form controls & select options.
    """
    live_profile = load_live_candidate_profile(current_user.email)
    if not live_profile or not bool(live_profile.get("user_uploaded", False)):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="PROFILE_REQUIRED: Please upload your skills.md profile before generating a tailored CV or cover letter.",
            headers={"X-Profile-Required": "true"},
        )

    portal = _infer_portal(req.url, req.portal)
    _GENERIC_PORTAL_PLACEHOLDERS = {
        "unknown", "unknown title", "unknown company",
        "jobs.ge", "jobs", "hr.ge", "hr", "headhunter.ge", "headhunter", "hr.gov.ge",
        "linkedin", "linkedin.com", "djinni", "djinni.co", "dou", "dou.ua",
    }
    dom_title = (req.job_title or "").strip()
    dom_company = (req.company_name or "").strip()
    if dom_title.lower() in _GENERIC_PORTAL_PLACEHOLDERS:
        dom_title = ""
    if dom_company.lower() in _GENERIC_PORTAL_PLACEHOLDERS:
        dom_company = ""
    desc_text = (req.job_description or req.raw_page_text or "").strip()

    # Deterministic Georgian jobs.ge header extraction before AI/fallback when DOM fields are blank
    if not dom_title or not dom_company:
        m_title = re.search(r"(?:დასახელება|Title)\s*:\s*([^\n|]{3,120})", desc_text, re.IGNORECASE)
        m_comp = re.search(r"(?:მომწოდებელი|Provider|Company)\s*:\s*([^\n|]{2,100})", desc_text, re.IGNORECASE)
        if not dom_title and m_title:
            cand_t = m_title.group(1).strip()
            if cand_t.lower() not in _GENERIC_PORTAL_PLACEHOLDERS:
                dom_title = cand_t
        if not dom_company and m_comp:
            cand_c = m_comp.group(1).strip()
            if cand_c.lower() not in _GENERIC_PORTAL_PLACEHOLDERS:
                dom_company = cand_c

    extraction_failed = False
    if not dom_title or not dom_company:
        fallback_blob = "\n".join(x for x in [dom_title, f"Company: {dom_company}" if dom_company else "", desc_text] if x)
        extracted = gemini_service.extract_job_details(fallback_blob or req.url, portal=portal)
        raw_title = dom_title or str(extracted.get("title") or "").strip()
        raw_company = dom_company or str(extracted.get("company") or "").strip()
        if raw_title.lower() in _GENERIC_PORTAL_PLACEHOLDERS:
            raw_title = ""
        if raw_company.lower() in _GENERIC_PORTAL_PLACEHOLDERS:
            raw_company = ""
        extraction_failed = bool(extracted.get("extraction_failed") or not raw_title or not raw_company)
        job_title = raw_title
        company_name = raw_company
    else:
        job_title = dom_title
        company_name = dom_company

    # Hard guard: if the candidate ALREADY applied (e.g. CV already uploaded/sent to ProCredit Bank),
    # do NOT generate a duplicate CV unless force_regenerate=True is explicitly requested.
    if current_user.id is not None and not req.force_regenerate:
        existing_app = _find_existing_application_for_user(
            user_id=current_user.id,
            url=req.url,
            company=company_name,
            title=job_title,
        )
        if existing_app and existing_app.get("already_applied"):
            existing_cv: Dict[str, Any] = {}
            if existing_app.get("existing_cv_filename"):
                existing_cv = {
                    "pdf_filename": existing_app["existing_cv_filename"],
                    "pdf_url": existing_app.get("existing_cv_pdf_url"),
                    "docx_filename": None,
                    "docx_url": None,
                    "cv_language": "en",
                }
            return PrepareApplicationResponse(
                status="already_applied",
                portal=existing_app.get("portal") or portal,
                job_title=existing_app.get("job_title") or job_title or "Tracked Vacancy",
                company_name=existing_app.get("company_name") or company_name or "Tracked Employer",
                extraction_failed=False,
                already_applied=True,
                existing_application=existing_app,
                match_score=0.0,
                match_tier="APPLIED",
                seniority_warning=None,
                seniority_blocked=False,
                matched_skills=[],
                missing_skills=[],
                match_explanation=[],
                salary_info={"display": "Already Applied"},
                company_intel={
                    "summary": (
                        f"You already applied to {existing_app.get('company_name') or company_name} "
                        f"({existing_app.get('status')})"
                        + (f" on {existing_app['applied_date']}" if existing_app.get("applied_date") else "")
                        + ". Skipped duplicate CV generation."
                    ),
                    "talking_points": [],
                },
                tailored_cv=existing_cv,
                cover_letter=existing_app.get("cover_letter_text") or "",
                motivational_letter=existing_app.get("cover_letter_text") or "",
                applicant_summary="",
                field_answers=[],
            )

    gt = dict(ground_truth_store.get_data(owner_email=current_user.email))
    skills_md = live_profile.get("skills_markdown") or gt.get("skills_md_raw") or ""
    gt["skills_md_raw"] = skills_md

    if live_profile:
        parsed_skills = dict(live_profile)
        parsed_skills.setdefault("verified_skills", live_profile.get("all_skills") or [])
    else:
        parsed_skills = matcher_service.parse_skills_markdown(skills_md)

    raw_prof_name = str(live_profile.get("full_name") or "").strip()
    user_acct_name = str(current_user.full_name or "").strip()
    gt_name = str(gt.get("candidate", {}).get("full_name") or "").strip()
    cand_name = (
        raw_prof_name if raw_prof_name and raw_prof_name.lower() != "candidate"
        else (user_acct_name if user_acct_name and user_acct_name.lower() != "candidate"
              else (gt_name or "Candidate"))
    )
    cand_copy = dict(gt.get("candidate", {}))
    cand_copy["full_name"] = cand_name
    if live_profile.get("headline"):
        cand_copy["headline"] = live_profile["headline"]
    if live_profile.get("email") and "example.com" not in str(live_profile["email"]):
        cand_copy["email"] = live_profile["email"]
    elif current_user.email and cand_copy.get("email", "").endswith("@example.com"):
        cand_copy["email"] = current_user.email
    if live_profile.get("phone") and "+000" not in str(live_profile["phone"]):
        cand_copy["phone"] = live_profile["phone"]
    if live_profile.get("links"):
        cand_copy["links"] = {k: v for k, v in live_profile["links"].items() if v}
    gt["candidate"] = cand_copy

    # Determine output language cleanly
    if req.cv_language in ("en", "ka"):
        cv_lang = req.cv_language
    elif len(re.findall(r"[\u10A0-\u10FF]", f"{job_title} {desc_text[:600]}")) >= 12 or portal in ("jobs.ge", "hr.ge", "hr.gov.ge"):
        cv_lang = "ka"
    else:
        cv_lang = "en"

    # Match + Strict Experience Cap Evaluation
    tier_res = matcher_service.evaluate_job_tiered(
        title=job_title if job_title != "Unknown Title" else "",
        description=desc_text,
        parsed_skills=parsed_skills,
        portal=portal,
    )
    match_score = float(tier_res.get("suitability_score") or 0.0)
    match_tier = str(tier_res.get("match_tier") or "DIRECT")
    matched_skills = list(tier_res.get("matched_skills") or [])
    missing_skills = list(tier_res.get("missing_skills") or [])
    rationale = str(tier_res.get("match_rationale") or "")

    seniority_blocked = False
    seniority_warning: Optional[str] = None
    if tier_res.get("status") == "FILTERED_OUT" and (
        "experience" in rationale.lower()
        or "senior" in rationale.lower()
        or "cap" in rationale.lower()
        or "lead" in rationale.lower()
    ):
        seniority_blocked = True
        seniority_warning = rationale

    # Salary Extraction / Benchmark Estimate
    market = (
        "GE"
        if portal in ("jobs.ge", "hr.ge", "headhunter.ge", "hr.gov.ge") or "georgia" in (req.location or "").lower()
        else ("UA_REMOTE" if portal == "dou.ua" else "INT_REMOTE")
    )
    sal_explicit = salary_service.extract_vacancy_salary(title=job_title, description=desc_text)
    if sal_explicit.get("min_salary") or sal_explicit.get("max_salary"):
        salary_info = {
            "min_salary": sal_explicit["min_salary"],
            "max_salary": sal_explicit["max_salary"],
            "currency": sal_explicit["currency"],
            "is_unpaid": False,
            "stated_in_posting": True,
            "ai_estimated": False,
            "display": f"{sal_explicit['min_salary']:g} – {sal_explicit['max_salary']:g} {sal_explicit['currency']}/mo (Stated)",
        }
    elif sal_explicit.get("is_unpaid"):
        salary_info = {
            "min_salary": None,
            "max_salary": None,
            "currency": None,
            "is_unpaid": True,
            "stated_in_posting": True,
            "ai_estimated": False,
            "display": "Unpaid / Internship",
        }
    else:
        est = salary_service.estimate_salary(title=job_title, description=desc_text, market=market, portal=portal)
        salary_info = {
            "min_salary": est.get("min_salary"),
            "max_salary": est.get("max_salary"),
            "currency": est.get("currency") or "USD",
            "is_unpaid": False,
            "stated_in_posting": False,
            "ai_estimated": True,
            "display": f"{est.get('salary_range_str', 'Market Rate')} (Benchmark Estimate)",
        }

    # Company Intel & Narratives
    company_intel = (
        gemini_service.research_company_intel(
            company=company_name,
            job_title=job_title,
            description=desc_text,
            cv_language=cv_lang,
        )
        if company_name
        else {"summary": "", "culture_notes": [], "unverified": True}
    )
    req_skills = matcher_service.extract_job_requirements(job_title, desc_text)
    job_details = {
        "title": job_title,
        "company": company_name,
        "industry": str(parsed_skills.get("target_industry") or "general_professional"),
        "portal": portal,
        "summary": desc_text[:1600],
        "description": desc_text[:2000],
        "required_skills": req_skills or matched_skills,
        "work_history": gt.get("work_history") or [],
        "education": gt.get("education") or [],
    }
    narratives = gemini_service.craft_human_tone_narratives(
        job_details=job_details,
        skills_md=skills_md,
        matched_skills=matched_skills or [str(s) for s in (parsed_skills.get("verified_skills") or [])[:6]],
        missing_skills=missing_skills,
        cv_language=cv_lang,
        candidate_name=cand_name,
        user_id=current_user.id,
    )

    # Tailored ATS PDF + DOCX CV
    cv_res = cv_generator_service.generate_vacancy_cv(
        job_title=job_title,
        company=company_name,
        portal=portal,
        matched_skills=matched_skills,
        missing_skills=missing_skills,
        human_summary=narratives["human_tone_summary"],
        motivation_statement=narratives["motivation_statement"],
        dou_motivational_letter=narratives["dou_motivational_letter"],
        cover_letter=narratives.get("cover_letter", ""),
        tailored_bullets=narratives.get("tailored_bullets") or None,
        skills_md_override=skills_md,
        cv_language=cv_lang,
        required_skills=req_skills,
        owner_email=current_user.email,
        vault_override=gt,
        user_id=current_user.id,
    )
    for fk, pk in (("pdf_filename", "pdf_path"), ("docx_filename", "docx_path")):
        if cv_res.get(fk) and cv_res.get(pk):
            record_candidate_document(
                user_id=current_user.id,
                filename=cv_res[fk],
                file_path=Path(cv_res[pk]),
                doc_type="generated_extension_cv",
                target_company=company_name,
                target_role=job_title,
            )

    # Per-field answers
    field_answers: List[FieldAnswerItem] = []
    non_file_fields = [f for f in req.fields if f.field_type != "file"]
    if non_file_fields:
        q_dicts = [
            {
                "id": f.field_id,
                "question": f.label or f.placeholder or f.name or f.field_id,
                "field_type": f.field_type,
                "options": f.options,
            }
            for f in non_file_fields
        ]
        raw_ans = gemini_service.generate_grounded_answers(
            questions=q_dicts,
            candidate_data=gt,
            job_details=job_details,
            variant=str(parsed_skills.get("target_industry") or "general_professional"),
            cv_language=cv_lang,
            candidate_profile=parsed_skills,
        )
        for f, ans_obj in zip(non_file_fields, raw_ans, strict=False):
            val = str(ans_obj.get("answer", "")).strip() if isinstance(ans_obj, dict) else ""
            q_label = (f.label or f.placeholder or f.name or "").lower()
            if any(k in q_label for k in ("cover letter", "motivational", "motivation letter", "სამოტივაციო")):
                val = narratives["dou_motivational_letter"]
            elif any(k in q_label for k in ("motivation", "why us", "why do you want", "message to")) and len(val) < 120:
                val = narratives["dou_motivational_letter"]
            elif any(k in q_label for k in ("summary", "about yourself", "headline")) and len(val) < 80:
                val = narratives["human_tone_summary"]
            if f.options and f.field_type in ("select", "radio"):
                val = _match_select_option(val, f.options)
            elif f.field_type == "checkbox":
                val = "true" if val.lower().startswith(("yes", "true", "დიახ")) else "false"
            field_answers.append(
                FieldAnswerItem(
                    field_id=f.field_id,
                    label=f.label or f.name or f.field_id,
                    field_type=f.field_type,
                    value=val,
                    confidence=float(ans_obj.get("confidence", 0.92)) if isinstance(ans_obj, dict) else 0.9,
                    source=str(ans_obj.get("source_ground_truth_field", "candidate_profile")) if isinstance(ans_obj, dict) else "candidate_profile",
                )
            )

    gate_results = run_gate_pipeline(
        title=job_title if job_title != "Unknown Title" else "",
        description=desc_text,
        parsed_skills=parsed_skills,
        portal=portal,
        company=company_name,
    )
    match_explanation = [
        {
            "gate": g.gate_name,
            "passed": g.passed,
            "reason": g.reason,
            "penalty": g.penalty,
        }
        for g in gate_results
    ]
    cand_years_raw = parsed_skills.get("years_experience")
    vacancy_gaps = build_vacancy_gaps(
        gate_results=gate_results,
        missing_skills=missing_skills,
        candidate_years=float(cand_years_raw) if cand_years_raw is not None else None,
        spoken_languages=list(parsed_skills.get("spoken_languages") or []) or None,
        match_tier=match_tier,
    )

    return PrepareApplicationResponse(
        status="warning_seniority" if seniority_blocked else "ready",
        portal=portal,
        job_title=job_title,
        company_name=company_name,
        extraction_failed=extraction_failed,
        match_score=round(match_score, 1),
        match_tier=match_tier,
        seniority_warning=seniority_warning,
        seniority_blocked=seniority_blocked,
        matched_skills=matched_skills,
        missing_skills=missing_skills,
        gaps=vacancy_gaps,
        match_explanation=match_explanation,
        salary_info=salary_info,
        company_intel=company_intel,
        tailored_cv={
            "pdf_filename": cv_res.get("pdf_filename"),
            "pdf_url": cv_res.get("pdf_url"),
            "docx_filename": cv_res.get("docx_filename"),
            "docx_url": cv_res.get("docx_url"),
            "cv_language": cv_lang,
        },
        cover_letter=narratives.get("cover_letter") or narratives["dou_motivational_letter"],
        motivational_letter=narratives["dou_motivational_letter"],
        applicant_summary=narratives["human_tone_summary"],
        field_answers=field_answers,
    )


_PRE_APPLIED_STATUSES = {"DISCOVERED", "SAVED", "STAGED", "AUDITED", "Discovered", "Saved"}
_LEGAL_SUFFIX_EXT_RE = re.compile(r"\b(?:ltd|llc|jsc|inc|corp|gmbh|georgia|სს|შპს)\b", re.I)
_JOBS_GE_ID_EXT_RE = re.compile(r"jobs\.ge/(?:ge|en)/?\?.*?\bid=(\d+)", re.I)


def _norm_dedup_token(val: Optional[str]) -> str:
    cleaned = _LEGAL_SUFFIX_EXT_RE.sub("", str(val or "").lower())
    return re.sub(r"[^a-z0-9\u10A0-\u10FF]+", " ", cleaned).strip()


def _canon_ext_url(url: Optional[str]) -> str:
    raw = str(url or "").strip().lower()
    if not raw or "portal.local/" in raw:
        return ""
    raw = re.sub(r"^https?://(?:www\.)?", "", raw).rstrip("/")
    m_jge = _JOBS_GE_ID_EXT_RE.search(raw)
    if m_jge:
        return f"jobs.ge/id={m_jge.group(1)}"
    return raw


def _companies_match_fuzzy(a: str, b: str) -> bool:
    if not a or not b:
        return False
    if a == b:
        return True
    if len(a) >= 5 and len(b) >= 5 and (a in b or b in a):
        return True
    return False


def _titles_match_fuzzy(a: str, b: str) -> bool:
    if not a or not b:
        return False
    if a == b or (len(a) >= 6 and len(b) >= 6 and (a in b or b in a)):
        return True
    toks_a = {t for t in a.split() if len(t) >= 3}
    toks_b = {t for t in b.split() if len(t) >= 3}
    if not toks_a or not toks_b:
        return False
    overlap = len(toks_a & toks_b) / max(len(toks_a), len(toks_b))
    return overlap >= 0.6


def _find_existing_application_for_user(
    *,
    user_id: int,
    url: str,
    company: str = "",
    title: str = "",
) -> Optional[Dict[str, Any]]:
    init_db()
    canon_url = _canon_ext_url(url)
    norm_comp = _norm_dedup_token(company)
    norm_title = _norm_dedup_token(title)
    bad_comps = {"hiring company", "unknown", "unknown company", "jobs", "company", "employer"}

    with Session(engine) as session:
        rows = session.exec(
            select(ApplicationTracker)
            .where(
                ApplicationTracker.user_id == user_id,
                ApplicationTracker.is_deleted == False,
            )
            .order_by(col(ApplicationTracker.updated_at).desc())
        ).all()

    matched_row: Optional[ApplicationTracker] = None
    match_reason = ""
    for row in rows:
        row_canon_url = _canon_ext_url(row.job_url)
        if canon_url and row_canon_url and row_canon_url == canon_url:
            matched_row = row
            match_reason = "exact_url"
            break
        row_comp = _norm_dedup_token(row.company_name)
        row_title = _norm_dedup_token(row.job_title)
        if norm_comp and norm_comp not in bad_comps and _companies_match_fuzzy(row_comp, norm_comp):
            if norm_title and _titles_match_fuzzy(row_title, norm_title):
                matched_row = row
                match_reason = "same_company_and_role"
                break
            if not norm_title and row.status not in _PRE_APPLIED_STATUSES:
                matched_row = row
                match_reason = "same_company_applied"

    if not matched_row:
        return None

    raw_status = (matched_row.status or "APPLIED").upper()
    ui_status = DB_TO_UI_STATUS.get(raw_status, raw_status)
    already_applied = raw_status not in _PRE_APPLIED_STATUSES and ui_status not in _PRE_APPLIED_STATUSES
    dt = matched_row.applied_at or matched_row.updated_at
    raw_cv = (matched_row.cv_pdf_path or "").strip()
    cv_fname = Path(raw_cv).name if raw_cv else None
    cv_dl_url = f"/api/extension/download-cv/{cv_fname}" if cv_fname else None
    return {
        "already_tracked": True,
        "already_applied": already_applied,
        "match_reason": match_reason,
        "application_id": f"app-{matched_row.id}",
        "status": ui_status,
        "raw_status": raw_status,
        "applied_date": dt.strftime("%Y-%m-%d") if dt else None,
        "portal": matched_row.portal or "custom",
        "company_name": matched_row.company_name,
        "job_title": matched_row.job_title,
        "existing_cv_filename": cv_fname,
        "existing_cv_pdf_url": cv_dl_url,
        "cover_letter_text": matched_row.cover_letter_text or "",
    }


@router.get("/check-url")
def check_extension_duplicate_application(
    url: str = Query(default=""),
    company: str = Query(default=""),
    title: str = Query(default=""),
    current_user: User = Depends(require_extension_user),
) -> Dict[str, Any]:
    """Checks whether the current user has already saved or applied to this vacancy (canonical URL or company+title)."""
    if current_user.id is None:
        return {"already_tracked": False, "already_applied": False}
    found = _find_existing_application_for_user(
        user_id=current_user.id,
        url=url,
        company=company,
        title=title,
    )
    if not found:
        return {"already_tracked": False, "already_applied": False}
    return found


@router.post("/prepare-gmail-draft")
def prepare_extension_gmail_draft(
    req: PrepareGmailDraftRequest,
    current_user: User = Depends(require_extension_user),
) -> Dict[str, Any]:
    """
    Prepares a Gmail draft (with tailored DOCX/PDF attached via Gmail IMAP/OAuth when configured,
    plus an instant pre-filled Gmail compose URL fallback) and optionally marks the job APPLIED on the Tracker board.
    """
    init_db()
    if current_user.id is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authenticated user required.")

    from ..services.narrative_fallback import build_quick_email_pitch

    recipient = req.recipient_email.strip()
    subject = f"Application: {req.job_title.strip()} — {current_user.full_name or 'Candidate'}"
    body_text = (req.cover_letter or "").strip() or build_quick_email_pitch(
        company_name=req.company_name,
        job_title=req.job_title,
        candidate_name=current_user.full_name or "Candidate",
    )

    # Resolve owned generated attachment (prefer PDF for universal compatibility, fallback to DOCX)
    attachment_path: Optional[Path] = None
    attached_filename: Optional[str] = None
    for cand_name in (req.pdf_filename, req.docx_filename):
        if cand_name:
            resolved, err = resolve_owned_generated_document(cand_name, user_id=current_user.id, is_guest=False)
            if not err and resolved is not None and resolved.is_file():
                attachment_path = resolved
                attached_filename = resolved.name
                break

    draft_res = gmail_service.create_gmail_draft(
        recipient_email=recipient,
        subject=subject,
        body_text=body_text,
        attachment_paths=[str(attachment_path)] if attachment_path else None,
        user=current_user,
    )

    gmail_compose_url = (
        "https://mail.google.com/mail/?view=cm&fs=1"
        f"&to={quote(recipient)}"
        f"&su={quote(subject)}"
        f"&body={quote(body_text)}"
    )
    gmail_draft_saved = bool(draft_res.get("draft_created"))
    open_url = draft_res.get("drafts_url") if (gmail_draft_saved and draft_res.get("drafts_url")) else gmail_compose_url

    tracker_result = None
    if req.mark_applied:
        tracker_result = tracker_store.upsert_external_application(
            user_id=current_user.id,
            company_name=req.company_name,
            job_title=req.job_title,
            job_url=req.job_url,
            portal=req.portal or "custom",
            status="APPLIED",
            salary_offered=req.salary_offered,
            cv_pdf_path=req.pdf_filename or attached_filename,
            cover_letter_text=body_text,
        )

    return {
        "status": "ready",
        "recipient_email": recipient,
        "subject": subject,
        "gmail_draft_saved": gmail_draft_saved,
        "gmail_drafts_url": draft_res.get("drafts_url"),
        "gmail_compose_url": gmail_compose_url,
        "open_url": open_url,
        "attached_filename": attached_filename,
        "draft_mode_used": draft_res.get("mode_used"),
        "draft_error": draft_res.get("error"),
        "tracker": tracker_result,
    }


@router.get("/download-cv/{filename}")
def download_extension_cv(
    filename: str,
    current_user: User = Depends(require_extension_user),
):
    """Strictly authenticated download endpoint for extension-generated PDF/DOCX CVs."""
    path, err = resolve_owned_generated_document(
        filename,
        user_id=current_user.id,
        is_guest=False,
    )
    if err == "invalid":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid CV filename.")
    if err == "forbidden":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden: CV belongs to another user.")
    if err or path is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tailored CV file not found.")

    low = path.name.lower()
    media = (
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        if low.endswith(".docx")
        else "application/pdf"
    )
    return FileResponse(
        path=str(path),
        filename=path.name,
        media_type=media,
        headers={"Content-Disposition": f'attachment; filename="{path.name}"'},
    )


@router.post("/log-application")
def log_extension_application(
    req: LogApplicationRequest,
    current_user: User = Depends(require_extension_user),
) -> Dict[str, Any]:
    """Records a human-reviewed submission atomically in both ApplicationRecord and ApplicationTracker."""
    init_db()
    if current_user.id is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authenticated user required.")
    return tracker_store.upsert_external_application(
        user_id=current_user.id,
        company_name=req.company_name,
        job_title=req.job_title,
        job_url=req.job_url,
        portal=req.portal or "custom",
        status=req.status or "APPLIED",
        salary_offered=req.salary_offered,
        cv_pdf_path=req.cv_pdf_path,
        cover_letter_text=req.cover_letter_text,
    )
