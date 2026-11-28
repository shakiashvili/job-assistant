"""Runtime zero-fabrication groundedness, anti-cliché, and sign-off validation gate for generated CVs and letters."""

import json
import re
from typing import Any, Dict, List, Set

_KNOWN_FABRICATED_EMPLOYERS = (
    "google", "meta", "amazon", "microsoft", "apple", "netflix", "stripe", "goldman sachs",
)
_KNOWN_FABRICATED_HONORS = (
    "graduated with honors", "summa cum laude", "magna cum laude", "erasmus+",
)
_PERCENT_RE = re.compile(r"\b(\d{1,3}(?:\.\d+)?)\s*%")
_NUMBER_TOKEN_RE = re.compile(r"\b\d+(?:[.,]\d+)?%?\+?\b")

BANNED_OPENINGS = (
    "i am writing to apply for",
    "i am excited to share my motivation",
    "i was thrilled to see your opening",
    "i am a passionate",
    "i am a results-driven",
)

BANNED_CLOSINGS = (
    "please find my tailored cv attached",
    "thank you for your time and consideration",
)

BANNED_CLICHES = (
    "passionate",
    "results-driven",
    "fast-paced environment",
    "synergy",
    "detail-oriented team player",
    "hardworking",
    "hit the ground running",
    "eager to contribute",
    "aligns seamlessly",
    "proven track record",
    "cutting-edge",
)

_FIRST_PERSON_RE = re.compile(r"\b(?:i|my|me|mine|myself)\b", re.IGNORECASE)


def check_groundedness(generated_text: str, profile: Dict[str, Any], company: str = "") -> List[str]:
    """
    Verifies a generated CV summary, bullet, or cover letter contains zero fabricated claims:
    - No unverified famous employers absent from profile or target company
    - No unverified numeric percentages absent from profile text/bullets
    - No unverified honors/Erasmus awards absent from profile
    """
    violations: List[str] = []
    text_low = (generated_text or "").lower()
    allowed_blob = json.dumps(profile, ensure_ascii=False).lower() + " " + (company or "").lower()

    for employer in _KNOWN_FABRICATED_EMPLOYERS:
        if re.search(rf"\b{re.escape(employer)}\b", text_low) and employer not in allowed_blob:
            violations.append(f"Unverified employer mentioned: '{employer}'")

    for honor in _KNOWN_FABRICATED_HONORS:
        if honor in text_low and honor not in allowed_blob:
            violations.append(f"Unverified academic honor/award mentioned: '{honor}'")

    allowed_percents: Set[str] = set(_PERCENT_RE.findall(allowed_blob))
    for pct in _PERCENT_RE.findall(text_low):
        if pct not in allowed_percents:
            violations.append(f"Unverified percentage metric: '{pct}%'")

    return violations


def validate_generated_narrative(
    text: str,
    *,
    field_name: str,
    profile: Dict[str, Any],
    company: str = "",
    candidate_name: str = "",
    lang: str = "en",
) -> List[str]:
    """
    Full runtime guard combining groundedness + anti-AI cliché, banned opening/closing,
    first-person CV summary check, and candidate sign-off validation.
    """
    violations = check_groundedness(text, profile, company=company)
    low = (text or "").lower()
    if not low.strip():
        return violations

    if lang == "en":
        for phrase in BANNED_OPENINGS:
            if phrase in low:
                violations.append(f"{field_name}: banned AI opening '{phrase}'")
        for phrase in BANNED_CLOSINGS:
            if phrase in low:
                violations.append(f"{field_name}: banned AI closing '{phrase}'")
        for cliche in BANNED_CLICHES:
            if re.search(rf"\b{re.escape(cliche)}\b", low):
                violations.append(f"{field_name}: banned AI cliché '{cliche}'")
        if field_name == "human_tone_summary" and _FIRST_PERSON_RE.search(low):
            violations.append("human_tone_summary: contains first-person pronoun")

    clean_name = (candidate_name or "").strip()
    if (
        field_name in ("email_body", "cover_letter")
        and clean_name
        and clean_name.lower() != "candidate"
        and clean_name.lower() not in low
    ):
        violations.append(f"{field_name}: missing candidate sign-off '{clean_name}'")

    return violations


def validate_tailored_bullets(
    tailored_bullets: List[Dict[str, Any]],
    source_bullets_by_id: Dict[str, str],
    *,
    profile: Dict[str, Any],
    company: str = "",
    lang: str = "en",
) -> tuple[Dict[str, str], List[str]]:
    """
    Truth-locks every LLM-rewritten bullet 1-to-1 to its `source_bullet_id`:
    - Rejects unknown IDs
    - Rejects newly invented numbers not present in the original bullet
    - Rejects groundedness or banned-cliché violations
    Returns `(verified_bullet_map, violations)`.
    """
    verified: Dict[str, str] = {}
    violations: List[str] = []

    for item in tailored_bullets:
        if not isinstance(item, dict):
            continue
        bid = str(item.get("source_bullet_id") or "").strip()
        new_text = str(item.get("tailored_text") or "").strip()
        if not bid or bid not in source_bullets_by_id:
            violations.append(f"tailored_bullets: unknown source_bullet_id '{bid}'")
            continue
        if not new_text:
            continue
        orig_text = source_bullets_by_id[bid]
        orig_nums = set(_NUMBER_TOKEN_RE.findall(orig_text))
        new_nums = set(_NUMBER_TOKEN_RE.findall(new_text))
        invented_nums = new_nums - orig_nums
        if invented_nums:
            violations.append(f"tailored_bullets[{bid}]: unverified numbers {sorted(invented_nums)}")
            continue
        bullet_issues = validate_generated_narrative(
            new_text,
            field_name=f"bullet:{bid}",
            profile=profile,
            company=company,
            lang=lang,
        )
        if bullet_issues:
            violations.extend(bullet_issues)
            continue
        verified[bid] = new_text

    return verified, violations
