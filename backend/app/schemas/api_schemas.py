from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field


# --- Audit & Validation Schemas ---

class JobDetails(BaseModel):
    title: str = Field(..., description="Detected job title")
    company: str = Field("Unknown Company", description="Company offering the position")
    portal: str = Field("generic", description="Detected job portal (djinni, dou.ua, jobs.ge, hr.ge, headhunter.ge, justjoin.it, greenhouse, lever)")
    industry: str = Field("general", description="Detected industry: qa_tech, hospitality_reception, customer_service, healthcare_hospital, general")
    market: str = Field("INT_REMOTE", description="GE, UA_REMOTE, or INT_REMOTE")
    experience_years_required: Optional[int] = Field(None, description="Minimum years of experience required")
    required_skills: List[str] = Field(default_factory=list, description="Must-have skills / qualifications")
    nice_to_have_skills: List[str] = Field(default_factory=list, description="Nice-to-have or preferred skills")
    visa_requirements: Optional[str] = Field(None, description="Visa sponsorship / work authorization policy")
    language_requirements: List[str] = Field(default_factory=list, description="Languages required")
    location: str = Field("Tbilisi / Remote", description="Location or remote / abroad market policy")
    remote_policy: str = Field("Flexible / On-site / Remote", description="Remote, Hybrid, Abroad, or On-site")
    salary_range: Optional[str] = Field(None, description="Detected or AI-estimated salary range")
    salary_min: Optional[float] = Field(None, description="Extracted or AI-estimated min salary")
    salary_max: Optional[float] = Field(None, description="Extracted or AI-estimated max salary")
    salary_currency: Optional[str] = Field(None, description="Salary currency: USD, EUR, GEL, GBP")
    salary_estimated_by_ai: bool = Field(False, description="True if predicted by AI, False if extracted from posting")
    extraction_failed: bool = Field(False, description="True if company or title could not be reliably extracted")
    summary: str = Field("", description="Executive summary of the job description")


class GapItem(BaseModel):
    skill_or_area: str
    severity: str = Field("moderate", description="high, moderate, low")
    gap_description: str
    bridge_strategy: str = Field(..., description="How our human-tone CV bridges this gap honestly")


class CompanyValidation(BaseModel):
    company_name: str
    reputation: str = Field("UNVERIFIED", description="VERIFIED, UNVERIFIED, or BLACKLISTED")
    review_count: int = Field(0, description="Total reviews found across job portals")
    reviews_count: int = Field(0, description="Total reviews count (canonical field)")
    rating: Optional[float] = Field(None, description="Average star rating out of 5.0, or None if UNVERIFIED")
    is_blacklisted: bool = Field(False, description="True if blacklisted or <3 reviews")
    passed_gate: bool = Field(True, description="True if not blacklisted")
    portals_checked: List[str] = Field(default_factory=list)
    source_urls: List[str] = Field(default_factory=list, description="Source URLs where company information was retrieved")
    retrieved_at: Optional[str] = Field(None, description="ISO timestamp when company data was checked")
    verification_status: str = Field("UNVERIFIED", description="VERIFIED, UNVERIFIED, ESTIMATED, or UNAVAILABLE")
    verdict: str
    pros: List[str] = Field(default_factory=list)
    cons: List[str] = Field(default_factory=list)


class TailoredCVResult(BaseModel):
    pdf_filename: str
    pdf_url: str
    docx_filename: Optional[str] = None
    docx_url: Optional[str] = None
    html_preview_url: Optional[str] = None
    cv_language: str = "en"  # "en" or "ka" (Georgian)
    candidate_name: str = "Candidate"
    target_role: str = ""
    human_tone_summary: str
    applicant_summary: str
    motivation_statement: str
    dou_motivational_letter: str
    tailored_highlights: List[str]
    ats_keywords_covered: List[str]
    start_date_default: Optional[str] = ""
    expected_salary: Optional[str] = ""
    document_id: Optional[int] = None
    version_number: int = 1
    bullet_diffs: List[Dict[str, Any]] = Field(default_factory=list)
    ats_parse_report: Dict[str, Any] = Field(default_factory=dict)
    generation_mode: str = "deterministic_fallback"
    fallback_reason: Optional[str] = None
    language_purity_warnings: List[str] = Field(default_factory=list)


class Blocker(BaseModel):
    category: str = Field(..., description="visa, experience, language, skill, company_reviews")
    severity: str = Field(..., description="critical, warning, or info")
    description: str = Field(..., description="Reason for concern or blocker")
    candidate_status: str = Field(..., description="Candidate's current reality from skills.md / ground_truth")


class JobAuditRequest(BaseModel):
    raw_text: Optional[str] = Field(None, description="Pasted job description text")
    job_url: Optional[str] = Field(None, description="Direct URL to job posting")
    job_title: Optional[str] = Field(None, description="Optional known vacancy title from Discovery Feed")
    company: Optional[str] = Field(None, description="Optional known company/organization name from Discovery Feed")
    variant: Optional[str] = Field(None, description="Selected CV variant")
    cv_language: Optional[str] = Field("en", description="'en' (English) or 'ka' (Georgian / ქართული)")
    skills_md_override: Optional[str] = Field(None, description="Optional live markdown skills override")


class ScoreBreakdown(BaseModel):
    skills_match: int = Field(..., ge=0, le=100)
    ats_match: int = Field(..., ge=0, le=100)
    recruiter_match: int = Field(..., ge=0, le=100)
    experience_match: int = Field(..., ge=0, le=100)
    seniority_match: int = Field(100, ge=0, le=100)
    education_match: int = Field(100, ge=0, le=100)
    location_remote_match: int = Field(100, ge=0, le=100)
    visa_match: int = Field(..., ge=0, le=100)
    language_match: int = Field(..., ge=0, le=100)
    salary_compatibility: str = Field("UNAVAILABLE", description="COMPATIBLE, BELOW_EXPECTATION, or UNAVAILABLE")


class JobAuditResponse(BaseModel):
    job_details: JobDetails
    match_score: int = Field(..., ge=0, le=100, description="Overall weighted match score 0-100")
    score_breakdown: ScoreBreakdown
    matched_skills: List[str]
    missing_skills: List[str]
    gaps: List[GapItem]
    company_validation: CompanyValidation
    tailored_cv: TailoredCVResult
    blockers: List[Blocker]
    recommended_variant: str
    recommendation_notes: str
    data_provenance: Dict[str, str] = Field(
        default_factory=lambda: {
            "candidate_facts": "VERIFIED",
            "salary_data": "UNAVAILABLE",
            "company_reviews": "UNVERIFIED",
            "ai_narratives": "AI_DRAFT_EDITABLE",
        }
    )


# --- Screening Answers Schemas ---

class ScreeningQuestion(BaseModel):
    id: Optional[str] = None
    question: str
    field_type: Optional[str] = "text"
    options: Optional[List[str]] = None


class GenerateAnswersRequest(BaseModel):
    questions: List[ScreeningQuestion]
    job_title: Optional[str] = None
    company: Optional[str] = None
    job_description: Optional[str] = None
    portal: Optional[str] = None
    variant: Optional[str] = None
    cv_language: Optional[str] = "en"


class ScreeningAnswer(BaseModel):
    question: str
    field_type: str = "text"
    answer: str
    confidence: float = Field(1.0, ge=0.0, le=1.0)
    source_ground_truth_field: Optional[str] = None
    verification_status: str = Field("VERIFIED", description="VERIFIED, ESTIMATED, or REQUIRES_CONFIRMATION")


class GenerateAnswersResponse(BaseModel):
    answers: List[ScreeningAnswer]
    variant_used: str
    candidate_name: str
    applicant_summary: str
    motivation_letter: str
    dou_motivational_letter: str
    default_start_date: str = ""


# --- Vacancy Feed Schema ---

class PortalVacancyItem(BaseModel):
    id: str
    title: str
    company: str
    portal: str
    industry: str = "general"
    location: str
    salary: str
    url: str
    company_reviews_count: Optional[int] = None
    company_rating: Optional[float] = None
    verification_status: str = "UNVERIFIED"
    requires_motivational_letter: bool = False
    description: str


# --- Tracker & Analytics Schemas ---

class ApplicationItem(BaseModel):
    id: str
    user_id: Optional[int] = None
    company: str
    role: str
    portal: Optional[str] = "generic"
    url: str
    status: str = "Discovered"
    match_score: Optional[int] = None
    ats_score: Optional[int] = None
    recruiter_score: Optional[int] = None
    salary_estimate: Optional[str] = None
    salary_expected: Optional[str] = None
    salary_offered: Optional[str] = None
    interview_date: Optional[str] = None
    follow_up_date: Optional[str] = None
    recruiter_name: Optional[str] = None
    recruiter_email: Optional[str] = None
    company_reviews: Optional[int] = None
    jd_snapshot: Optional[Dict[str, Any]] = None
    cv_pdf_url: Optional[str] = None
    cv_version_id: Optional[int] = None
    calendar_event_id: Optional[str] = None
    prep_calendar_event_id: Optional[str] = None
    rejection_stage: Optional[str] = None
    rejection_reason: Optional[str] = None
    offer_details: Optional[Dict[str, Any]] = None
    cover_letter_text: Optional[str] = None
    variant_used: Optional[str] = "tailored"
    applied_date: Optional[str] = None
    updated_at: Optional[str] = None
    outcome: Optional[str] = None
    notes: Optional[str] = None


class ApplicationCreate(BaseModel):
    company: str
    role: str
    portal: Optional[str] = "generic"
    url: Optional[str] = None
    status: Optional[str] = "Discovered"
    match_score: Optional[int] = None
    ats_score: Optional[int] = None
    recruiter_score: Optional[int] = None
    salary_estimate: Optional[str] = None
    salary_expected: Optional[str] = None
    salary_offered: Optional[str] = None
    interview_date: Optional[str] = None
    follow_up_date: Optional[str] = None
    recruiter_name: Optional[str] = None
    recruiter_email: Optional[str] = None
    company_reviews: Optional[int] = None
    cv_pdf_url: Optional[str] = None
    cv_version_id: Optional[int] = None
    calendar_event_id: Optional[str] = None
    prep_calendar_event_id: Optional[str] = None
    rejection_stage: Optional[str] = None
    rejection_reason: Optional[str] = None
    offer_details: Optional[Dict[str, Any]] = None
    cover_letter_text: Optional[str] = None
    variant_used: Optional[str] = "tailored"
    applied_date: Optional[str] = None
    outcome: Optional[str] = None
    notes: Optional[str] = None


class ApplicationUpdate(BaseModel):
    company: Optional[str] = None
    role: Optional[str] = None
    portal: Optional[str] = None
    url: Optional[str] = None
    status: Optional[str] = None
    match_score: Optional[int] = None
    ats_score: Optional[int] = None
    recruiter_score: Optional[int] = None
    salary_estimate: Optional[str] = None
    salary_expected: Optional[str] = None
    salary_offered: Optional[str] = None
    interview_date: Optional[str] = None
    follow_up_date: Optional[str] = None
    recruiter_name: Optional[str] = None
    recruiter_email: Optional[str] = None
    company_reviews: Optional[int] = None
    calendar_event_id: Optional[str] = None
    prep_calendar_event_id: Optional[str] = None
    rejection_stage: Optional[str] = None
    rejection_reason: Optional[str] = None
    offer_details: Optional[Dict[str, Any]] = None
    cv_pdf_url: Optional[str] = None
    cv_version_id: Optional[int] = None
    cover_letter_text: Optional[str] = None
    variant_used: Optional[str] = None
    applied_date: Optional[str] = None
    outcome: Optional[str] = None
    notes: Optional[str] = None


class TrackerAnalyticsResponse(BaseModel):
    total_tracked: int
    applications_submitted: int
    awaiting_response: int
    interviews_received: int
    offers_received: int
    rejections: int
    withdrawn: int
    follow_ups_due: int = 0
    response_rate_pct: float
    interview_conversion_rate_pct: float
    offer_rate_pct: float
    by_status: Dict[str, int]
    by_portal: Dict[str, Dict[str, int]]
    by_role: Dict[str, Dict[str, int]]
    by_cv_version: Dict[str, Dict[str, int]] = Field(default_factory=dict)


class SavedSearchCreate(BaseModel):
    name: str
    filters: Dict[str, Any] = Field(default_factory=dict)
    notify_on_new: bool = True


class SavedSearchOut(BaseModel):
    id: int
    user_id: int
    name: str
    filters: Dict[str, Any]
    notify_on_new: bool
    last_run_at: Optional[str] = None
    created_at: str


class NotificationOut(BaseModel):
    id: int
    user_id: int
    job_posting_id: Optional[int] = None
    saved_search_id: Optional[int] = None
    title: str
    message: str
    notification_type: str
    is_read: bool
    created_at: str
