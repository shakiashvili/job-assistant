from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Protocol

from ..matcher_service import matcher_service


@dataclass(frozen=True)
class GateResult:
    """Typed outcome emitted by an individual matching gate."""

    gate_name: str
    passed: bool
    reason: str = ""
    penalty: float = 0.0
    metadata: Optional[Dict[str, Any]] = None


class MatchingGate(Protocol):
    name: str

    def evaluate(
        self,
        *,
        title: str,
        description: str,
        parsed_skills: Dict[str, Any],
        portal: str,
        company: str,
    ) -> GateResult: ...


class SeniorityGate:
    """Rejects vacancies whose seniority ceiling exceeds the candidate's verified experience band."""

    name = "seniority_gate"

    def evaluate(
        self,
        *,
        title: str,
        description: str,
        parsed_skills: Dict[str, Any],
        portal: str = "generic",
        company: str = "",
    ) -> GateResult:
        candidate_years = float(parsed_skills.get("years_experience", 0.0) or 0.0)
        candidate_seniority = str(parsed_skills.get("seniority_level", "Junior") or "Junior")
        max_allowed = parsed_skills.get("max_allowed_years")
        ok, reason = matcher_service.validate_seniority_gate(
            candidate_years=candidate_years,
            candidate_seniority=candidate_seniority,
            job_title=title,
            job_description=description,
            max_allowed_years=max_allowed,
        )
        return GateResult(gate_name=self.name, passed=ok, reason="" if ok else reason)


class ExperienceGate:
    """Evaluates whether explicit experience years in the JD exceed candidate max_allowed_years."""

    name = "experience_gate"

    def evaluate(
        self,
        *,
        title: str,
        description: str,
        parsed_skills: Dict[str, Any],
        portal: str = "generic",
        company: str = "",
    ) -> GateResult:
        max_allowed = parsed_skills.get("max_allowed_years")
        if max_allowed is None:
            return GateResult(gate_name=self.name, passed=True, reason="Unknown candidate experience cap")
        candidate_years = float(parsed_skills.get("years_experience", 0.0) or 0.0)
        candidate_seniority = str(parsed_skills.get("seniority_level", "Junior") or "Junior")
        ok, reason = matcher_service.validate_seniority_gate(
            candidate_years=candidate_years,
            candidate_seniority=candidate_seniority,
            job_title=title,
            job_description=description,
            max_allowed_years=max_allowed,
        )
        if not ok and ("year" in reason.lower() or "experience" in reason.lower()):
            return GateResult(gate_name=self.name, passed=False, reason=reason)
        return GateResult(gate_name=self.name, passed=True)


class DisciplineGate:
    """Verifies candidate domain/role alignment (DIRECT, ADJACENT, PUBLIC_INTERNSHIP, or NONE)."""

    name = "discipline_gate"

    def evaluate(
        self,
        *,
        title: str,
        description: str,
        parsed_skills: Dict[str, Any],
        portal: str = "generic",
        company: str = "",
    ) -> GateResult:
        cand_skills = list(parsed_skills.get("all_skills") or [])
        tier_hint, tier_label = matcher_service.classify_domain_alignment(
            parsed_skills,
            title,
            description,
            portal=portal,
            candidate_skills=cand_skills,
            company=company,
        )
        passed = tier_hint != "NONE"
        penalty = 0.0 if tier_hint == "DIRECT" else (10.0 if tier_hint in ("ADJACENT", "PUBLIC_INTERNSHIP") else 100.0)
        return GateResult(
            gate_name=self.name,
            passed=passed,
            reason="" if passed else tier_label,
            penalty=penalty,
            metadata={"tier": tier_hint, "label": tier_label},
        )


class LanguageGate:
    """Checks whether mandatory foreign-language requirements are compatible with candidate spoken languages."""

    name = "language_gate"

    def evaluate(
        self,
        *,
        title: str,
        description: str,
        parsed_skills: Dict[str, Any],
        portal: str = "generic",
        company: str = "",
    ) -> GateResult:
        from ..scrapers.base_scraper import evaluate_remote_and_language_gate

        spoken = list(parsed_skills.get("spoken_languages") or [])
        is_remote, status, filter_reason, langs_detected = evaluate_remote_and_language_gate(
            title=title,
            description=description,
            portal=portal,
            candidate_languages=spoken,
        )
        passed = status != "FILTERED_OUT"
        return GateResult(
            gate_name=self.name,
            passed=passed,
            reason="" if passed else filter_reason,
            metadata={"is_remote": is_remote, "status": status, "detected_languages": langs_detected},
        )


def run_gate_pipeline(
    *,
    title: str,
    description: str,
    parsed_skills: Dict[str, Any],
    portal: str = "generic",
    company: str = "",
    gates: Optional[List[MatchingGate]] = None,
) -> List[GateResult]:
    """Runs all matching gates sequentially and returns typed GateResult diagnostics for explainability."""
    active_gates: List[MatchingGate] = gates or [
        SeniorityGate(),
        DisciplineGate(),
        LanguageGate(),
    ]
    return [
        gate.evaluate(
            title=title,
            description=description,
            parsed_skills=parsed_skills,
            portal=portal,
            company=company,
        )
        for gate in active_gates
    ]


def build_vacancy_gaps(
    *,
    gate_results: List[GateResult],
    missing_skills: List[str],
    experience_min_years: Optional[float] = None,
    candidate_years: Optional[float] = None,
    language_requirements: Optional[List[str]] = None,
    spoken_languages: Optional[List[str]] = None,
    eligibility_note: Optional[str] = None,
    georgia_eligible: Optional[bool] = None,
    match_tier: Optional[str] = None,
) -> List[Dict[str, str]]:
    """
    Synthesizes concrete non-skill and skill gaps (experience, language, location/region,
    role alignment, and missing skills) from gate outcomes and vacancy metadata.
    """
    gaps: List[Dict[str, str]] = []
    seen_categories: set[str] = set()

    for g in gate_results:
        if not g.passed and g.reason:
            cat = g.gate_name.replace("_gate", "").replace("_", " ").title()
            gaps.append({"category": cat, "severity": "high", "detail": g.reason})
            seen_categories.add(cat.lower())

    if (
        experience_min_years is not None
        and candidate_years is not None
        and float(experience_min_years) > float(candidate_years) + 0.25
        and "seniority" not in seen_categories
        and "experience" not in seen_categories
    ):
        diff = float(experience_min_years) - float(candidate_years)
        gaps.append({
            "category": "Experience",
            "severity": "high" if diff >= 2.0 else "moderate",
            "detail": f"Requires {experience_min_years:g}+ yrs (your profile: {candidate_years:g} yrs)",
        })

    if language_requirements and spoken_languages and "language" not in seen_categories:
        spoken_low = {str(s).strip().lower() for s in spoken_languages if str(s).strip()}
        missing_langs = [
            str(lang).strip()
            for lang in language_requirements
            if str(lang).strip()
            and not any(str(lang).strip().lower() in sp or sp in str(lang).strip().lower() for sp in spoken_low)
        ]
        if missing_langs:
            gaps.append({
                "category": "Language",
                "severity": "moderate",
                "detail": f"Required language(s) not listed in profile: {', '.join(missing_langs[:4])}",
            })

    if georgia_eligible is False:
        gaps.append({
            "category": "Location / Region",
            "severity": "high",
            "detail": (eligibility_note or "Region-locked outside Georgia").strip(),
        })

    if str(match_tier or "").upper() == "ADJACENT" and "discipline" not in seen_categories:
        gaps.append({
            "category": "Role Alignment",
            "severity": "low",
            "detail": "Adjacent role transition — highlight transferable experience",
        })

    clean_missing = [str(s).strip() for s in (missing_skills or []) if str(s).strip()]
    if clean_missing:
        gaps.append({
            "category": "Skills",
            "severity": "moderate" if len(clean_missing) >= 3 else "low",
            "detail": f"Missing {len(clean_missing)} skill(s): {', '.join(clean_missing[:6])}",
        })

    return gaps
