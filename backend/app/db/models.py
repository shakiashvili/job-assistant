from datetime import datetime, UTC
from typing import Optional, List, Dict, Any
from sqlmodel import SQLModel, Field, Column, Relationship
from sqlalchemy import JSON, Text, UniqueConstraint, Index, event
from ..services.crypto_service import EncryptedString, EncryptedText, EncryptedJSON, blind_index
from ..schemas.api_schemas import (  # noqa: F401
    JobDetails,
    GapItem,
    CompanyValidation,
    TailoredCVResult,
    Blocker,
    JobAuditRequest,
    ScoreBreakdown,
    JobAuditResponse,
    ScreeningQuestion,
    GenerateAnswersRequest,
    ScreeningAnswer,
    GenerateAnswersResponse,
    PortalVacancyItem,
    ApplicationItem,
    ApplicationCreate,
    ApplicationUpdate,
    TrackerAnalyticsResponse,
    SavedSearchCreate,
    SavedSearchOut,
    NotificationOut,
)


def utc_now() -> datetime:
    return datetime.now(UTC)


class User(SQLModel, table=True):
    __tablename__ = "users"

    id: Optional[int] = Field(default=None, primary_key=True)
    email: str = Field(sa_column=Column(EncryptedString, nullable=False))
    email_hash: str = Field(default="", unique=True, index=True)
    hashed_password: str
    full_name: str = Field(default="Candidate", sa_column=Column(EncryptedString, nullable=False))
    is_active: bool = Field(default=True)
    is_admin: bool = Field(default=False)
    gmail_oauth_token: Optional[Dict[str, Any]] = Field(default=None, sa_column=Column(EncryptedJSON))
    telegram_chat_id: Optional[str] = Field(default=None)
    telegram_min_score: int = Field(default=80)
    digest_channels: str = Field(default="in_app,email,telegram")
    digest_min_score: float = Field(default=55.0)
    digest_language: str = Field(default="en")
    preferred_language: str = Field(default="en")
    weekly_goals_json: Optional[Dict[str, Any]] = Field(default=None, sa_column=Column(JSON, nullable=True))
    created_at: datetime = Field(default_factory=utc_now)

    # Relationships
    applications: List["ApplicationTracker"] = Relationship(back_populates="user")
    action_plans: List["SkillActionPlan"] = Relationship(back_populates="user")


class UserOTP(SQLModel, table=True):
    __tablename__ = "user_otps"

    id: Optional[int] = Field(default=None, primary_key=True)
    email: str = Field(sa_column=Column(EncryptedString, nullable=False))
    email_hash: str = Field(default="", index=True)
    otp_code: str = Field(sa_column=Column(EncryptedString, nullable=False))
    expires_at: datetime = Field(index=True)
    is_used: bool = Field(default=False, index=True)
    created_at: datetime = Field(default_factory=utc_now)


class CandidateProfile(SQLModel, table=True):
    __tablename__ = "candidate_profiles"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: Optional[int] = Field(default=None, foreign_key="users.id", index=True)
    raw_markdown: str = Field(default="", sa_column=Column(EncryptedText, nullable=False))
    full_name: str = Field(default="", sa_column=Column(EncryptedString, nullable=False))
    email: str = Field(default="", sa_column=Column(EncryptedString, nullable=False))
    phone: str = Field(default="", sa_column=Column(EncryptedString, nullable=False))
    location: str = Field(default="", sa_column=Column(EncryptedString, nullable=False))
    github_url: str = Field(default="", sa_column=Column(EncryptedString, nullable=False))
    linkedin_url: str = Field(default="", sa_column=Column(EncryptedString, nullable=False))
    parsed_skills: Dict[str, Any] = Field(default_factory=dict, sa_column=Column(EncryptedJSON, nullable=False))
    experience_years: Optional[float] = Field(default=None)
    updated_at: datetime = Field(default_factory=utc_now, index=True)


class CandidateSkill(SQLModel, table=True):
    __tablename__ = "candidate_skills"
    __table_args__ = (
        Index("ix_candidate_skills_user_cat", "user_id", "category"),
    )

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: Optional[int] = Field(default=None, foreign_key="users.id", index=True)
    profile_id: Optional[int] = Field(default=None, foreign_key="candidate_profiles.id", index=True)
    skill_name: str = Field(index=True)
    category: str = Field(default="core")  # core, secondary, language, tool
    proficiency: Optional[str] = Field(default=None)
    years_used: Optional[float] = Field(default=None)
    is_verified: bool = Field(default=True)
    created_at: datetime = Field(default_factory=utc_now)


class CandidateExperience(SQLModel, table=True):
    __tablename__ = "candidate_experiences"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: Optional[int] = Field(default=None, foreign_key="users.id", index=True)
    profile_id: Optional[int] = Field(default=None, foreign_key="candidate_profiles.id", index=True)
    company: str = Field(default="")
    role_title: str = Field(default="")
    location: Optional[str] = Field(default=None)
    start_date: Optional[str] = Field(default=None)
    end_date: Optional[str] = Field(default=None)
    is_current: bool = Field(default=False)
    highlights: List[str] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    created_at: datetime = Field(default_factory=utc_now)


class CandidateEducation(SQLModel, table=True):
    __tablename__ = "candidate_educations"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: Optional[int] = Field(default=None, foreign_key="users.id", index=True)
    profile_id: Optional[int] = Field(default=None, foreign_key="candidate_profiles.id", index=True)
    institution: str = Field(default="")
    degree: str = Field(default="")
    field_of_study: Optional[str] = Field(default=None)
    graduation_year: Optional[str] = Field(default=None)
    coursework: List[str] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    created_at: datetime = Field(default_factory=utc_now)


class CandidateDocument(SQLModel, table=True):
    __tablename__ = "candidate_documents"
    __table_args__ = (
        Index("ix_candidate_documents_user_type", "user_id", "doc_type"),
    )

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: Optional[int] = Field(default=None, foreign_key="users.id", index=True)
    job_posting_id: Optional[int] = Field(default=None, foreign_key="job_postings.id", index=True)
    filename: str = Field(index=True)
    original_filename: str = Field(default="")
    storage_path: str = Field(default="")
    storage_backend: str = Field(default="local")  # s3, db_blob, local
    object_key: Optional[str] = Field(default=None)
    encrypted_content: Optional[str] = Field(default=None, sa_column=Column(Text, nullable=True))
    doc_type: str = Field(default="generated_pdf", index=True)  # uploaded_cv, generated_pdf, generated_docx, generated_html
    cv_style: str = Field(default="tailored")  # ats, recruiter, tailored, base
    cv_language: str = Field(default="en")
    version_number: int = Field(default=1)
    size_bytes: int = Field(default=0)
    sha256_hash: Optional[str] = Field(default=None)
    created_at: datetime = Field(default_factory=utc_now, index=True)


class JobPosting(SQLModel, table=True):
    __tablename__ = "job_postings"
    __table_args__ = (
        UniqueConstraint("portal", "external_id", name="uq_portal_external_id"),
        Index("ix_job_postings_user_status_score", "user_id", "status", "suitability_score"),
        Index("ix_job_postings_portal_status_score", "portal", "status", "suitability_score"),
        Index("ix_discovery_score_page", "portal", "suitability_score", "id"),
    )

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: Optional[int] = Field(default=None, foreign_key="users.id", index=True)
    portal: str = Field(index=True)  # "jobs.ge", "hr.ge", "dou.ua", "djinni.co", "lever", "greenhouse", "linkedin.com", "custom"
    external_id: str = Field(index=True)
    title: str = Field(index=True)
    company: str = Field(index=True)
    url: str = Field(unique=True, index=True)
    market: str = Field(default="GLOBAL_REMOTE", index=True)
    is_remote: bool = Field(default=False)
    source_evidence: Optional[Dict[str, Any]] = Field(default=None, sa_column=Column(JSON, nullable=True))
    remote_type: str = Field(default="UNKNOWN")  # REMOTE, HYBRID, ONSITE
    employment_type: str = Field(default="UNKNOWN")  # FULL_TIME, CONTRACT_B2B, INTERNSHIP, PART_TIME
    experience_min_years: Optional[float] = Field(default=None)
    seniority_level: Optional[str] = Field(default=None)
    country: Optional[str] = Field(default=None)
    city: Optional[str] = Field(default=None)
    channel: str = Field(default="WEB_FORM")
    delivery_channel: str = Field(default="WEB_FORM")
    target_email: Optional[str] = Field(default=None)
    email_subject: Optional[str] = Field(default=None)
    email_subject_template: Optional[str] = Field(default=None)
    description_raw: str = Field(default="", sa_column=Column(Text, nullable=False))
    detected_languages: List[str] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    language_requirements: List[str] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    salary_min: Optional[float] = Field(default=None)
    salary_max: Optional[float] = Field(default=None)
    salary_currency: Optional[str] = Field(default=None)
    salary_is_estimated: bool = Field(default=False)
    salary_estimated_by_ai: bool = Field(default=False)
    suitability_score: float = Field(default=0.0, index=True)
    match_score: float = Field(default=0.0)
    match_tier: str = Field(default="DIRECT", index=True)  # "DIRECT", "ADJACENT", "PUBLIC_INTERNSHIP"
    adjacent_role_tag: Optional[str] = Field(default=None)
    skill_overlap_pct: Optional[int] = Field(default=None)
    match_breakdown: Dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON, nullable=False))
    status: str = Field(default="DISCOVERED", index=True)
    filter_out_reason: Optional[str] = Field(default=None)
    match_rationale: str = Field(default="", sa_column=Column(Text, nullable=False))
    posting_date: Optional[str] = Field(default=None)
    published_at: Optional[datetime] = Field(default=None, index=True)
    deadline_text: Optional[str] = Field(default=None)
    is_expired: bool = Field(default=False)
    is_link_live: bool = Field(default=True)
    scraped_at: datetime = Field(default_factory=utc_now, index=True)


class UserJobMatch(SQLModel, table=True):
    """Per-candidate evaluation of a shared JobPosting, preventing multi-user match overwrites."""
    __tablename__ = "user_job_matches"
    __table_args__ = (
        UniqueConstraint("user_id", "job_posting_id", name="uq_user_job_match"),
        Index("ix_user_job_matches_user_status_score", "user_id", "status", "suitability_score"),
    )

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    job_posting_id: int = Field(foreign_key="job_postings.id", index=True)
    suitability_score: float = Field(default=0.0, index=True)
    match_score: float = Field(default=0.0)
    match_tier: str = Field(default="DIRECT", index=True)
    adjacent_role_tag: Optional[str] = Field(default=None)
    skill_overlap_pct: Optional[int] = Field(default=None)
    matched_skills: List[str] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    missing_skills: List[str] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    mismatch_gap_summary: Optional[str] = Field(default=None, sa_column=Column(Text, nullable=True))
    match_breakdown: Dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON, nullable=False))
    status: str = Field(default="STAGED", index=True)  # DISCOVERED, STAGED, AUDITED, FILTERED_OUT, APPLIED, IGNORED
    filter_out_reason: Optional[str] = Field(default=None)
    match_rationale: str = Field(default="", sa_column=Column(Text, nullable=False))
    is_saved: bool = Field(default=False, index=True)
    is_ignored: bool = Field(default=False)
    is_new: bool = Field(default=True, index=True)
    evaluated_at: datetime = Field(default_factory=utc_now, index=True)


class SavedJob(SQLModel, table=True):
    __tablename__ = "saved_jobs"
    __table_args__ = (
        UniqueConstraint("user_id", "job_posting_id", name="uq_user_saved_job"),
    )

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    job_posting_id: int = Field(foreign_key="job_postings.id", index=True)
    notes: Optional[str] = Field(default=None)
    jd_snapshot: Optional[Dict[str, Any]] = Field(default=None, sa_column=Column(JSON, nullable=True))
    created_at: datetime = Field(default_factory=utc_now, index=True)


class ApplicationTracker(SQLModel, table=True):
    __tablename__ = "application_tracker"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: Optional[int] = Field(default=None, foreign_key="users.id", index=True)
    job_posting_id: Optional[int] = Field(default=None, foreign_key="job_postings.id", index=True)
    company_name: str = Field(index=True)
    job_title: str
    job_url: Optional[str] = None
    portal: str = Field(default="custom")
    status: str = Field(default="STAGED", index=True)
    salary_expected: Optional[str] = None
    salary_offered: Optional[str] = None
    recruiter_name: Optional[str] = None
    recruiter_email: Optional[str] = None
    follow_up_date: Optional[str] = None
    cv_pdf_path: Optional[str] = None
    cv_version_id: Optional[int] = Field(default=None, foreign_key="cv_versions.id")
    calendar_event_id: Optional[str] = Field(default=None)
    prep_calendar_event_id: Optional[str] = Field(default=None)
    rejection_stage: Optional[str] = Field(default=None)
    rejection_reason: Optional[str] = Field(default=None, sa_column=Column(Text, nullable=True))
    offer_details: Optional[Dict[str, Any]] = Field(default=None, sa_column=Column(JSON, nullable=True))
    cover_letter_text: Optional[str] = None
    jd_snapshot: Optional[Dict[str, Any]] = Field(default=None, sa_column=Column(JSON, nullable=True))
    outcome: Optional[str] = None
    applied_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
    is_deleted: bool = Field(default=False, index=True)

    user: Optional[User] = Relationship(back_populates="applications")
    interviews: List["InterviewRound"] = Relationship(back_populates="application")


class ApplicationRecord(SQLModel, table=True):
    __tablename__ = "application_records"
    __table_args__ = (
        Index("ix_application_records_user_status", "user_id", "submission_status"),
    )

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: Optional[int] = Field(default=None, foreign_key="users.id", index=True)
    vacancy_id: Optional[int] = Field(default=None, foreign_key="job_postings.id", index=True)
    job_id: Optional[int] = Field(default=None, foreign_key="job_postings.id", index=True)
    job_posting_id: Optional[int] = Field(default=None, foreign_key="job_postings.id", index=True)
    cv_pdf_path: str = Field(default="")
    custom_cv_path: str = Field(default="")
    cv_version_id: Optional[int] = Field(default=None, foreign_key="cv_versions.id")
    cover_letter: str = Field(default="", sa_column=Column(Text, nullable=False))
    cover_letter_text: str = Field(default="", sa_column=Column(Text, nullable=False))
    submitted_salary: Optional[str] = Field(default=None)
    salary_offered: Optional[str] = Field(default=None)
    recruiter_name: Optional[str] = Field(default=None)
    recruiter_email: Optional[str] = Field(default=None)
    follow_up_date: Optional[str] = Field(default=None)
    outcome: Optional[str] = Field(default=None)
    screening_answers: Dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON, nullable=False))
    submission_status: str = Field(default="STAGED", index=True)
    interview_date: Optional[datetime] = Field(default=None)
    interview_notes: Optional[str] = Field(default=None, sa_column=Column(Text, nullable=True))
    applied_at: Optional[datetime] = Field(default=None, index=True)
    updated_at: datetime = Field(default_factory=utc_now, index=True)


class ApplicationEvent(SQLModel, table=True):
    __tablename__ = "application_events"

    id: Optional[int] = Field(default=None, primary_key=True)
    application_id: int = Field(index=True)
    user_id: Optional[int] = Field(default=None, foreign_key="users.id", index=True)
    from_status: Optional[str] = Field(default=None)
    to_status: str = Field(default="STAGED")
    event_type: str = Field(default="status_change")
    note: Optional[str] = Field(default=None)
    created_at: datetime = Field(default_factory=utc_now, index=True)


class InterviewRound(SQLModel, table=True):
    __tablename__ = "interview_rounds"

    id: Optional[int] = Field(default=None, primary_key=True)
    application_id: int = Field(foreign_key="application_tracker.id", index=True)
    user_id: Optional[int] = Field(default=None, foreign_key="users.id", index=True)
    round_type: str = Field(default="HR_SCREEN")  # HR_SCREEN, TECH_INTERVIEW, FINAL_ROUND, SYSTEM_DESIGN
    scheduled_at: Optional[datetime] = None
    company_intel_summary: Optional[str] = None
    predicted_questions: Optional[List[Dict[str, Any]]] = Field(default_factory=list, sa_column=Column(JSON))
    technical_glossary: Optional[List[Dict[str, Any]]] = Field(default_factory=list, sa_column=Column(JSON))
    follow_up_questions: Optional[List[str]] = Field(default_factory=list, sa_column=Column(JSON))
    candidate_notes: Optional[str] = None
    reflection_notes: Optional[str] = Field(default=None, sa_column=Column(Text, nullable=True))
    status: str = Field(default="SCHEDULED")  # SCHEDULED, COMPLETED, CANCELLED

    application: Optional[ApplicationTracker] = Relationship(back_populates="interviews")


class InterviewNote(SQLModel, table=True):
    __tablename__ = "interview_notes"

    id: Optional[int] = Field(default=None, primary_key=True)
    interview_round_id: Optional[int] = Field(default=None, foreign_key="interview_rounds.id", index=True)
    application_id: Optional[int] = Field(default=None, index=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    note_type: str = Field(default="reflection")  # preparation, reflection, question_note
    content: str = Field(default="", sa_column=Column(Text, nullable=False))
    created_at: datetime = Field(default_factory=utc_now, index=True)
    updated_at: datetime = Field(default_factory=utc_now)


class SkillActionPlan(SQLModel, table=True):
    __tablename__ = "skill_action_plans"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: Optional[int] = Field(default=None, foreign_key="users.id", index=True)
    skill_name: str = Field(index=True)
    category: str = Field(default="AUTOMATION")
    days_to_learn: int = Field(default=7)
    milestones: List[Dict[str, Any]] = Field(default_factory=list, sa_column=Column(JSON))
    is_completed: bool = Field(default=False)
    created_at: datetime = Field(default_factory=utc_now)

    user: Optional[User] = Relationship(back_populates="action_plans")


class SavedSearch(SQLModel, table=True):
    __tablename__ = "saved_searches"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    name: str = Field(index=True)
    filters: Dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON, nullable=False))
    notify_on_new: bool = Field(default=True)
    last_run_at: Optional[datetime] = Field(default=None)
    created_at: datetime = Field(default_factory=utc_now, index=True)


class Notification(SQLModel, table=True):
    __tablename__ = "notifications"
    __table_args__ = (
        Index("ix_notifications_user_read_created", "user_id", "is_read", "created_at"),
    )

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    job_posting_id: Optional[int] = Field(default=None, foreign_key="job_postings.id", index=True)
    saved_search_id: Optional[int] = Field(default=None, foreign_key="saved_searches.id")
    title: str
    message: str = Field(default="", sa_column=Column(Text, nullable=False))
    notification_type: str = Field(default="new_match", index=True)  # new_match, follow_up_due, system
    is_read: bool = Field(default=False, index=True)
    created_at: datetime = Field(default_factory=utc_now, index=True)


class ScrapeTask(SQLModel, table=True):
    __tablename__ = "scrape_tasks"

    id: Optional[int] = Field(default=None, primary_key=True)
    task_id: str = Field(unique=True, index=True)
    user_id: Optional[int] = Field(default=None, foreign_key="users.id", index=True)
    status: str = Field(default="QUEUED", index=True)  # QUEUED, RUNNING, COMPLETED, FAILED
    portals: List[str] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    allow_network: bool = Field(default=True)
    progress_pct: int = Field(default=0)
    current_portal: Optional[str] = Field(default=None)
    worker_id: Optional[str] = Field(default=None)
    started_at: Optional[datetime] = Field(default=None)
    heartbeat_at: Optional[datetime] = Field(default=None, index=True)
    attempt_count: int = Field(default=0)
    max_attempts: int = Field(default=2)
    timeout_seconds: int = Field(default=180)
    result_summary: Dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON, nullable=False))
    error_message: Optional[str] = Field(default=None)
    created_at: datetime = Field(default_factory=utc_now, index=True)
    completed_at: Optional[datetime] = Field(default=None)


class CVVersion(SQLModel, table=True):
    """Editable versioned snapshot of a candidate's CV and separated cover / motivational letters."""
    __tablename__ = "cv_versions"
    __table_args__ = (
        Index("ix_cv_versions_user_created", "user_id", "created_at"),
    )

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: Optional[int] = Field(default=None, foreign_key="users.id", index=True)
    job_posting_id: Optional[int] = Field(default=None, index=True)
    title: str = Field(default="Tailored CV")
    target_role: str = Field(default="")
    target_company: str = Field(default="")
    edition: str = Field(default="tailored")  # ats, recruiter, tailored
    cv_language: str = Field(default="en")
    version_number: int = Field(default=1)
    structured_content: Dict[str, Any] = Field(default_factory=dict, sa_column=Column(EncryptedJSON, nullable=False))
    rendered_html: str = Field(default="", sa_column=Column(EncryptedText, nullable=False))
    cover_letter: str = Field(default="", sa_column=Column(EncryptedText, nullable=False))
    motivational_letter: str = Field(default="", sa_column=Column(EncryptedText, nullable=False))
    pdf_filename: Optional[str] = Field(default=None)
    docx_filename: Optional[str] = Field(default=None)
    is_active: bool = Field(default=True)
    created_at: datetime = Field(default_factory=utc_now, index=True)
    updated_at: datetime = Field(default_factory=utc_now)


class AIOperationLog(SQLModel, table=True):
    """Observability log for all centralized Gemini AI operations, latency, tokens, and failures."""
    __tablename__ = "ai_operation_logs"
    __table_args__ = (
        Index("ix_ai_ops_user_created", "user_id", "created_at"),
        Index("ix_ai_ops_type_status", "operation_type", "status"),
    )

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: Optional[int] = Field(default=None, foreign_key="users.id", index=True)
    operation_type: str = Field(index=True)
    model_name: str = Field(default="")
    prompt_hash: str = Field(default="", index=True)
    duration_ms: int = Field(default=0)
    input_tokens: Optional[int] = Field(default=None)
    output_tokens: Optional[int] = Field(default=None)
    total_tokens: Optional[int] = Field(default=None)
    estimated_cost_usd: Optional[float] = Field(default=None)
    cache_hit: bool = Field(default=False)
    status: str = Field(default="SUCCESS", index=True)  # SUCCESS, FAILED, RATE_LIMITED, VALIDATION_ERROR, UNCONFIGURED
    retry_count: int = Field(default=0)
    error_category: Optional[str] = Field(default=None)
    error_message: Optional[str] = Field(default=None)
    schema_valid: bool = Field(default=True)
    created_at: datetime = Field(default_factory=utc_now, index=True)


class AICacheEntry(SQLModel, table=True):
    """Persistent content-addressed cache for structured Gemini responses."""
    __tablename__ = "ai_cache_entries"

    id: Optional[int] = Field(default=None, primary_key=True)
    cache_key: str = Field(unique=True, index=True)
    operation_type: str = Field(index=True)
    model_name: str = Field(default="")
    response_payload: Dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON, nullable=False))
    hit_count: int = Field(default=0)
    created_at: datetime = Field(default_factory=utc_now)
    expires_at: Optional[datetime] = Field(default=None, index=True)


class AuthRateLimit(SQLModel, table=True):
    """Shared persistent brute-force & OTP rate-limit counters across worker processes."""
    __tablename__ = "auth_rate_limits"

    bucket_key: str = Field(primary_key=True, max_length=255)
    attempts: int = Field(default=0)
    window_started_at: float = Field(default=0.0)
    expires_at: float = Field(default=0.0, index=True)


class DigestDeliveryLog(SQLModel, table=True):
    """Tracks every vacancy sent in a daily Email/Telegram digest so jobs are never resent."""
    __tablename__ = "digest_delivery_logs"
    __table_args__ = (
        Index("ix_digest_delivery_user_job", "user_id", "job_posting_id"),
        Index("ix_digest_delivery_user_date", "user_id", "digest_date"),
    )

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    job_posting_id: Optional[int] = Field(default=None, foreign_key="job_postings.id", index=True)
    digest_date: str = Field(max_length=16, index=True)  # Local YYYY-MM-DD (e.g. Asia/Tbilisi)
    channels: str = Field(default="email,telegram", max_length=64)
    sent_at: datetime = Field(default_factory=utc_now, index=True)


class RefreshTokenSession(SQLModel, table=True):
    """Persistent refresh-token rotation ledger enabling immediate logout revocation and reuse detection."""
    __tablename__ = "refresh_token_sessions"
    __table_args__ = (
        Index("ix_refresh_sessions_user_family", "user_id", "family_id"),
    )

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    token_jti: str = Field(unique=True, index=True, max_length=64)
    family_id: str = Field(index=True, max_length=64)
    expires_at: datetime = Field(index=True)
    revoked_at: Optional[datetime] = Field(default=None, index=True)
    replaced_by_jti: Optional[str] = Field(default=None, max_length=64)
    created_at: datetime = Field(default_factory=utc_now)


class NetworkingContact(SQLModel, table=True):
    """Recruiter, Hiring Manager, Referral & Alumni CRM entries scoped strictly per user."""
    __tablename__ = "networking_contacts"
    __table_args__ = (
        Index("ix_networking_contacts_user_app", "user_id", "application_id"),
    )

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    application_id: Optional[int] = Field(default=None, foreign_key="application_tracker.id", index=True)
    name: str = Field(index=True)
    role_title: str = Field(default="")
    company: str = Field(default="", index=True)
    contact_type: str = Field(default="RECRUITER")  # RECRUITER | HIRING_MANAGER | REFERRAL | ALUMNI
    linkedin_url: Optional[str] = Field(default=None)
    email: Optional[str] = Field(default=None)
    status: str = Field(default="NEW")  # NEW | CONTACTED | REPLIED | REFERRED | CLOSED
    last_contacted_at: Optional[datetime] = Field(default=None)
    next_followup_at: Optional[datetime] = Field(default=None)
    notes: Optional[str] = Field(default=None, sa_column=Column(Text, nullable=True))
    created_at: datetime = Field(default_factory=utc_now, index=True)


class AssessmentTask(SQLModel, table=True):
    """Take-home assessment / case study copilot workspace linked to an application."""
    __tablename__ = "assessment_tasks"
    __table_args__ = (
        Index("ix_assessment_tasks_user_app", "user_id", "application_id"),
    )

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    application_id: int = Field(foreign_key="application_tracker.id", index=True)
    title: str = Field(default="Take-Home Assessment")
    brief_text: str = Field(default="", sa_column=Column(Text, nullable=False))
    deadline_at: Optional[datetime] = Field(default=None, index=True)
    checklist_json: List[Dict[str, Any]] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    edge_cases_json: List[str] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    rubric_json: List[Dict[str, Any]] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    submission_notes: Optional[str] = Field(default=None, sa_column=Column(Text, nullable=True))
    calendar_event_id: Optional[str] = Field(default=None)
    status: str = Field(default="NOT_STARTED")  # NOT_STARTED | IN_PROGRESS | SUBMITTED | REVIEWED
    created_at: datetime = Field(default_factory=utc_now, index=True)


# Canonical and backwards-compatible aliases
Application = ApplicationTracker
JobVacancy = JobPosting
LiveJobVacancy = JobPosting


@event.listens_for(User, "before_insert")
@event.listens_for(User, "before_update")
def _sync_user_email_hash(mapper, connection, target: User) -> None:
    target.email_hash = blind_index(target.email)


@event.listens_for(UserOTP, "before_insert")
@event.listens_for(UserOTP, "before_update")
def _sync_otp_email_hash(mapper, connection, target: UserOTP) -> None:
    target.email_hash = blind_index(target.email)


@event.listens_for(CandidateProfile, "before_delete")
def _cascade_delete_profile_children(mapper, connection, target: CandidateProfile) -> None:
    if target.id is not None:
        connection.execute(CandidateSkill.__table__.delete().where(CandidateSkill.profile_id == target.id))
        connection.execute(CandidateExperience.__table__.delete().where(CandidateExperience.profile_id == target.id))
        connection.execute(CandidateEducation.__table__.delete().where(CandidateEducation.profile_id == target.id))


@event.listens_for(ApplicationTracker, "before_delete")
def _cascade_delete_tracker_children(mapper, connection, target: ApplicationTracker) -> None:
    if target.id is not None:
        from sqlalchemy import select as sa_select
        round_ids_subq = sa_select(InterviewRound.id).where(InterviewRound.application_id == target.id)
        connection.execute(
            InterviewNote.__table__.delete().where(
                (InterviewNote.application_id == target.id)
                | (InterviewNote.interview_round_id.in_(round_ids_subq))
            )
        )
        connection.execute(InterviewRound.__table__.delete().where(InterviewRound.application_id == target.id))
        connection.execute(ApplicationEvent.__table__.delete().where(ApplicationEvent.application_id == target.id))
        connection.execute(NetworkingContact.__table__.delete().where(NetworkingContact.application_id == target.id))
        connection.execute(AssessmentTask.__table__.delete().where(AssessmentTask.application_id == target.id))


@event.listens_for(JobPosting, "before_delete")
def _cascade_delete_job_posting_children(mapper, connection, target: JobPosting) -> None:
    if target.id is not None:
        from sqlalchemy import select as sa_select
        tracker_ids_subq = sa_select(ApplicationTracker.id).where(ApplicationTracker.job_posting_id == target.id)
        round_ids_subq = sa_select(InterviewRound.id).where(InterviewRound.application_id.in_(tracker_ids_subq))
        connection.execute(
            InterviewNote.__table__.delete().where(
                (InterviewNote.application_id.in_(tracker_ids_subq))
                | (InterviewNote.interview_round_id.in_(round_ids_subq))
            )
        )
        connection.execute(InterviewRound.__table__.delete().where(InterviewRound.application_id.in_(tracker_ids_subq)))
        connection.execute(ApplicationEvent.__table__.delete().where(ApplicationEvent.application_id.in_(tracker_ids_subq)))
        connection.execute(NetworkingContact.__table__.delete().where(NetworkingContact.application_id.in_(tracker_ids_subq)))
        connection.execute(AssessmentTask.__table__.delete().where(AssessmentTask.application_id.in_(tracker_ids_subq)))
        connection.execute(UserJobMatch.__table__.delete().where(UserJobMatch.job_posting_id == target.id))
        connection.execute(SavedJob.__table__.delete().where(SavedJob.job_posting_id == target.id))
        connection.execute(DigestDeliveryLog.__table__.delete().where(DigestDeliveryLog.job_posting_id == target.id))
        connection.execute(Notification.__table__.delete().where(Notification.job_posting_id == target.id))
        connection.execute(CandidateDocument.__table__.delete().where(CandidateDocument.job_posting_id == target.id))
        connection.execute(
            ApplicationRecord.__table__.delete().where(
                (ApplicationRecord.job_id == target.id)
                | (ApplicationRecord.job_posting_id == target.id)
                | (ApplicationRecord.vacancy_id == target.id)
            )
        )
        connection.execute(ApplicationTracker.__table__.delete().where(ApplicationTracker.job_posting_id == target.id))



class EmployerBoard(SQLModel, table=True):
    __tablename__ = "employer_boards"
    __table_args__ = (
        UniqueConstraint("user_id", "provider", "slug", name="uq_board_owner"),
        Index("ix_board_due", "paused", "next_scan"),
    )
    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", ondelete="CASCADE")
    provider: str
    slug: str
    label: str
    paused: bool = False
    status: str = "pending"
    next_scan: int = 0
    last_checked: int = 0
    last_success: int = 0
    found: int = 0
    matched: int = 0
    cursor: int = 0
    scan_state: Optional[Dict[str, Any]] = Field(default=None, sa_column=Column(JSON, nullable=True))
    lease: str = ""
    lease_until: int = 0


class DeliveryClaim(SQLModel, table=True):
    __tablename__ = "delivery_claims"
    key: str = Field(primary_key=True)
    owner: str
    state: str
    expires: int = Field(index=True)
