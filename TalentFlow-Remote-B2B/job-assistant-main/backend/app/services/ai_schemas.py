"""Strict Pydantic output schemas for every LLM task in TalentFlow AI."""

from typing import List, Optional
from pydantic import BaseModel, Field, field_validator


class ExtractedJobDetailsSchema(BaseModel):
    title: str = Field(..., min_length=2, max_length=200)
    company: str = Field(..., min_length=1, max_length=200)
    portal: str = Field(default="generic", max_length=80)
    industry: str = Field(default="general_professional", max_length=80)
    experience_years_required: Optional[float] = Field(default=None, ge=0.0, le=30.0)
    required_skills: List[str] = Field(default_factory=list)
    nice_to_have_skills: List[str] = Field(default_factory=list)
    visa_requirements: str = Field(default="", max_length=400)
    language_requirements: List[str] = Field(default_factory=list)
    location: str = Field(default="Remote", max_length=200)
    remote_policy: str = Field(default="Remote", max_length=80)
    salary_range: Optional[str] = Field(default=None, max_length=160)
    summary: str = Field(default="", max_length=1200)

    @field_validator("required_skills", "nice_to_have_skills", "language_requirements", mode="before")
    @classmethod
    def _coerce_str_list(cls, value: object) -> List[str]:
        if not isinstance(value, list):
            return []
        return [str(v).strip() for v in value if str(v).strip()][:40]


class NarrativePackageSchema(BaseModel):
    human_tone_summary: str = Field(..., min_length=20, max_length=1600)
    motivation_statement: str = Field(default="", max_length=1200)
    email_body: str = Field(default="", max_length=2000)
    cover_letter: str = Field(..., min_length=40, max_length=4000)
    dou_motivational_letter: str = Field(default="", max_length=4500)


class TailoredBulletSchema(BaseModel):
    source_bullet_id: str = Field(..., min_length=2, max_length=40)
    tailored_text: str = Field(..., min_length=10, max_length=400)
    matched_keywords: List[str] = Field(default_factory=list)


class CVTailorSchema(BaseModel):
    human_tone_summary: str = Field(..., min_length=20, max_length=1200)
    headline_suggestion: str = Field(default="", max_length=120)
    tailored_bullets: List[TailoredBulletSchema] = Field(default_factory=list)
    ats_alignment_note: str = Field(default="", max_length=500)


class CoverLetterCraftSchema(BaseModel):
    email_body: str = Field(..., min_length=40, max_length=2000)
    cover_letter: str = Field(..., min_length=80, max_length=4000)
    motivation_statement: str = Field(..., min_length=20, max_length=900)


class SemanticRerankItemSchema(BaseModel):
    job_key: str = Field(..., min_length=1, max_length=120)
    semantic_score: float = Field(..., ge=0.0, le=100.0)
    fit_insight: str = Field(..., min_length=10, max_length=320)


class SemanticRerankBatchSchema(BaseModel):
    rankings: List[SemanticRerankItemSchema] = Field(default_factory=list)


class SingleVacancyAIMatch(BaseModel):
    vacancy_id: str = Field(..., description="ID or unique key of the vacancy")
    is_role_match: bool = Field(default=True, description="False if this job is an entirely different profession/domain")
    semantic_score: float = Field(default=50.0, ge=0.0, le=100.0, description="Semantic match score between 0 and 100")
    matched_skills: List[str] = Field(default_factory=list, description="Candidate skills explicitly relevant to this job")
    missing_skills: List[str] = Field(default_factory=list, description="Requirements from the JD not found in candidate profile")
    mismatch_gap_summary: str = Field(default="", max_length=500, description="1-2 sentence grounded summary of role alignment or gaps")
    role_alignment_category: str = Field(default="DIRECT", description="DIRECT, ADJACENT, or IRRELEVANT")


class BatchVacancyAIMatchSchema(BaseModel):
    matches: List[SingleVacancyAIMatch] = Field(default_factory=list)


class CVLocalizedWorkItemSchema(BaseModel):
    role: str = Field(default="", max_length=200)
    highlights: List[str] = Field(default_factory=list)


class CVLocalizedEduItemSchema(BaseModel):
    degree: str = Field(default="", max_length=240)
    institution: str = Field(default="", max_length=240)
    faculty: str = Field(default="", max_length=240)
    details: str = Field(default="", max_length=400)
    modules: List[str] = Field(default_factory=list)


class CVLocalizedProjectItemSchema(BaseModel):
    name: str = Field(default="", max_length=200)
    description: str = Field(default="", max_length=600)
    highlights: List[str] = Field(default_factory=list)


class CVLocalizationKaSchema(BaseModel):
    headline: str = Field(default="", max_length=200)
    skills: List[str] = Field(default_factory=list)
    work_history: List[CVLocalizedWorkItemSchema] = Field(default_factory=list)
    education: List[CVLocalizedEduItemSchema] = Field(default_factory=list)
    projects: List[CVLocalizedProjectItemSchema] = Field(default_factory=list)
    certifications: List[str] = Field(default_factory=list)


class ScreeningAnswerItemSchema(BaseModel):
    index: int = Field(..., ge=0)
    answer: str = Field(default="", max_length=2000)


class ScreeningAnswerListSchema(BaseModel):
    answers: List[ScreeningAnswerItemSchema] = Field(default_factory=list)


class CompanyResearchSchema(BaseModel):
    summary: str = Field(..., min_length=15, max_length=1500)
    talking_points: List[str] = Field(default_factory=list)

    @field_validator("talking_points", mode="before")
    @classmethod
    def _coerce_points(cls, value: object) -> List[str]:
        if not isinstance(value, list):
            return []
        return [str(v).strip() for v in value if str(v).strip()][:6]


class TranslationListSchema(BaseModel):
    translated: List[str] = Field(default_factory=list)
