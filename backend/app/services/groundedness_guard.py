"""Runtime zero-fabrication groundedness, anti-cliché, and sign-off validation gate for generated CVs and letters."""

import contextlib
import json
import re
from typing import Any, Dict, FrozenSet, Iterable, List, Optional, Set

_KNOWN_FABRICATED_EMPLOYERS = (
    "google", "meta", "amazon", "microsoft", "apple", "netflix", "stripe", "goldman sachs",
)
_KNOWN_FABRICATED_HONORS = (
    "graduated with honors", "summa cum laude", "magna cum laude", "erasmus+",
)
_PERCENT_RE = re.compile(r"\b(\d{1,3}(?:\.\d+)?)\s*%")
_NUMBER_TOKEN_RE = re.compile(r"\b\d+(?:[.,]\d+)?%?\+?\b")
_URL_OR_EMAIL_RE = re.compile(r"https?://\S+|\b[\w.+-]+@[\w-]+\.[\w.-]+\b", re.IGNORECASE)
_LATIN_SPAN_RE = re.compile(r"[A-Za-z][A-Za-z0-9'&/+._-]*(?:[\s,;:()–—/-]+[A-Za-z][A-Za-z0-9'&/+._-]*){4,}")
_LATIN_WORD_RE = re.compile(r"[A-Za-z][A-Za-z0-9'_-]*")

_ALLOWED_TECH_AND_BRAND_TOKENS: FrozenSet[str] = frozenset({
    "sql", "postgresql", "mysql", "mongodb", "python", "typescript", "javascript", "java",
    "html", "css", "bash", "go", "rust", "react", "fastapi", "django", "node", "docker",
    "git", "github", "gitlab", "actions", "ci", "cd", "jira", "postman", "rest", "api",
    "json", "xml", "http", "https", "swagger", "openapi", "graphql", "playwright",
    "selenium", "cypress", "pytest", "allure", "testrail", "vividus", "pom", "excel",
    "power", "bi", "tableau", "looker", "pandas", "etl", "sap", "erp", "crm", "zendesk",
    "salesforce", "hubspot", "intercom", "servicenow", "active", "directory", "windows",
    "server", "linux", "tcp", "ip", "dns", "dhcp", "vpn", "microsoft", "office", "365",
    "intune", "vmware", "hyper-v", "itil", "sla", "csat", "kyc", "ifrs", "gaap", "oris",
    "1c", "emr", "ehr", "opera", "pms", "fidelio", "wms", "seo", "sem", "smm", "ga4",
    "aws", "gcp", "azure", "kubernetes", "terraform", "agile", "scrum", "sdlc", "stlc",
    "b2b", "cv", "pdf", "docx", "ats", "hr", "it", "qa", "sdet", "ui", "ux", "gpa",
    "m.sc", "b.sc", "msc", "bsc", "mba", "tsu", "ep", "bva", "crud", "rdp", "anydesk",
})


def check_language_purity(
    text: str,
    target_language: str = "ka",
    allowed_latin_terms: Optional[Iterable[str]] = None,
) -> List[str]:
    """
    Post-generation language purity validator.
    For Georgian (`ka`) outputs, flags any contiguous span of 5+ Latin words that is NOT
    purely composed of URLs/emails/brand names/universal tech stack acronyms.
    """
    if (target_language or "").strip().lower() != "ka":
        return []
    raw = (text or "").strip()
    if not raw:
        return []

    extra_allowed: Set[str] = set(_ALLOWED_TECH_AND_BRAND_TOKENS)
    for term in (allowed_latin_terms or []):
        for tok in _LATIN_WORD_RE.findall(str(term or "").lower()):
            if tok:
                extra_allowed.add(tok)

    cleaned = _URL_OR_EMAIL_RE.sub(" ", raw)
    violations: List[str] = []
    for match in _LATIN_SPAN_RE.finditer(cleaned):
        span = match.group(0).strip()
        words = _LATIN_WORD_RE.findall(span)
        if len(words) < 5:
            continue
        non_tech_words = [w for w in words if w.lower() not in extra_allowed]
        # Flag if 5+ Latin words appear consecutively and at least 3 are ordinary English prose words
        if len(non_tech_words) >= 3:
            preview = span[:90] + ("..." if len(span) > 90 else "")
            violations.append(
                f"Language purity violation (ka): untranslated English phrase '{preview}' — translate fully into Georgian"
            )
    return violations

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

BANNED_CLICHES_KA = (
    "დინამიურ გარემოში",
    "შედეგზე ორიენტირებული გუნდური მოთამაშე",
    "სინერგია",
    "მაქსიმალურად მოტივირებული და შრომისმოყვარე",
    "დაუყოვნებლივ ჩავერთვები",
)

_HIGH_SIGNAL_TOOLS_TO_VERIFY = (
    "kubernetes", "terraform", "sap", "salesforce", "autocad", "revit", "haccp",
    "ifrs", "1c", "oris", "power bi", "tableau", "playwright", "selenium", "cypress",
    "pytorch", "tensorflow", "amadeus", "sabre", "opera pms", "zendesk",
)

_FIRST_PERSON_RE = re.compile(r"\b(?:i|my|me|mine|myself)\b", re.IGNORECASE)


_EXP_YEARS_CLAIM_RE = re.compile(
    r"\b(\d+(?:\.\d+)?)\+?\s*(?:years?|წ(?:ელი|ლის|ლიანი))\s*(?:of\s+experience|გამოცდილებ)?\b"
)
_HEADCOUNT_RE = re.compile(
    r"\b(?:led|managed|supervised|directed|headed|oversaw|mentored|მართავდა|ხელმძღვანელობდა|უძღვებოდა)\s+"
    r"(?:(?:and\s+)?(?:managed|led|supervised|directed)\s+)?"
    r"(?:a\s+)?(?:(?:cross-functional|global|remote|support|engineering|sales)\s+)?"
    r"(?:team|group|squad|staff|department|გუნდ\w*)\s+(?:of\s+)?(\d{1,4})\b|"
    r"\b(?:led|managed|supervised|directed|headed|მართავდა|ხელმძღვანელობდა|უძღვებოდა)\s+"
    r"(?:over\s+)?(\d{1,4})\+?\s+(?:\w+\s+){0,2}(?:engineers|specialists|developers|agents|representatives|analysts|members|people|reports|თანამშრომ|ადამიან|წევრ)"
)
_CURRENCY_RE = re.compile(
    r"(?:[\$€£₾]|usd|eur|gel)\s*(\d+(?:[.,]\d+)?\s*[kmb]?)|\b(\d+(?:[.,]\d+)?\s*[kmb]?)\s*(?:dollars|euros|lari|ლარი|დოლარი|ევრო)\b"
)
_MULTIPLIER_RE = re.compile(r"\b(\d+(?:\.\d+)?)\s*x\b")
_HIGH_STAKES_CERTIFICATIONS = (
    "istqb", "aws certified", "pmp", "cfa", "cpa", "acca", "psm", "cissp", "cisa",
)


def _check_experience_inflation(text_low: str, profile: Dict[str, Any]) -> List[str]:
    raw_prof_yrs = (
        profile.get("experience_years")
        or profile.get("years_of_experience")
        or profile.get("years_experience")
    )
    raw_prof_max = profile.get("max_allowed_years")
    prof_cap_yrs: Optional[float] = None
    if raw_prof_max is not None:
        with contextlib.suppress(ValueError, TypeError):
            prof_cap_yrs = float(raw_prof_max)
    elif raw_prof_yrs is not None:
        with contextlib.suppress(ValueError, TypeError):
            prof_cap_yrs = float(raw_prof_yrs) + 0.5

    if prof_cap_yrs is None or prof_cap_yrs >= 15.0:
        return []

    violations: List[str] = []
    for m in _EXP_YEARS_CLAIM_RE.finditer(text_low):
        with contextlib.suppress(ValueError, TypeError):
            claimed_yrs = float(m.group(1))
            if claimed_yrs > prof_cap_yrs:
                violations.append(
                    f"Experience-year inflation: claimed {claimed_yrs:g} years exceeds verified ceiling ({prof_cap_yrs:g} years)"
                )
    return violations


def _check_fabricated_metrics_and_certs(text_low: str, allowed_blob: str) -> List[str]:
    violations: List[str] = []
    for m in _HEADCOUNT_RE.finditer(text_low):
        hc = m.group(1) or m.group(2) or ""
        if hc and hc not in allowed_blob:
            violations.append(f"Fabricated leadership headcount metric: '{m.group(0)}' absent from verified profile")

    compact_allowed = allowed_blob.replace(",", "").replace(".", "")
    for m in _CURRENCY_RE.finditer(text_low):
        val = m.group(0).strip()
        num_part_clean = (m.group(1) or m.group(2) or "").replace(",", "").replace(".", "").strip()
        if len(num_part_clean) >= 2 and num_part_clean not in compact_allowed:
            violations.append(f"Fabricated currency metric: '{val}' absent from verified profile")

    for m in _MULTIPLIER_RE.finditer(text_low):
        val = m.group(0).strip()
        if val not in allowed_blob:
            violations.append(f"Fabricated multiplier metric: '{val}' absent from verified profile")

    for cert in _HIGH_STAKES_CERTIFICATIONS:
        if re.search(rf"\b{re.escape(cert)}\b", text_low) and cert not in allowed_blob:
            violations.append(f"Unverified certification claimed: '{cert.upper()}' absent from verified profile")

    return violations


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

    for tool in _HIGH_SIGNAL_TOOLS_TO_VERIFY:
        if re.search(rf"\b{re.escape(tool)}\b", text_low) and tool not in allowed_blob:
            violations.append(f"Unverified specialized skill/tool claimed: '{tool}'")

    violations.extend(_check_experience_inflation(text_low, profile))
    violations.extend(_check_fabricated_metrics_and_certs(text_low, allowed_blob))
    return violations


def _check_language_style_rules(
    text: str,
    low: str,
    *,
    field_name: str,
    profile: Dict[str, Any],
    company: str,
    candidate_name: str,
    lang: str,
) -> List[str]:
    issues: List[str] = []
    if lang == "en":
        for phrase in BANNED_OPENINGS:
            if phrase in low:
                issues.append(f"{field_name}: banned AI opening '{phrase}'")
        for phrase in BANNED_CLOSINGS:
            if phrase in low:
                issues.append(f"{field_name}: banned AI closing '{phrase}'")
        for cliche in BANNED_CLICHES:
            if re.search(rf"\b{re.escape(cliche)}\b", low):
                issues.append(f"{field_name}: banned AI cliché '{cliche}'")
        if field_name == "human_tone_summary" and _FIRST_PERSON_RE.search(low):
            issues.append("human_tone_summary: contains first-person pronoun")
        return issues

    if lang == "ka":
        for ka_cliche in BANNED_CLICHES_KA:
            if ka_cliche in low:
                issues.append(f"{field_name}: banned Georgian AI cliché '{ka_cliche}'")
        allowed_terms = [company, candidate_name]
        for w in (profile.get("work_history") or []):
            if isinstance(w, dict) and w.get("company"):
                allowed_terms.append(str(w.get("company")))
        purity_issues = check_language_purity(text, target_language="ka", allowed_latin_terms=allowed_terms)
        issues.extend(f"{field_name}: {p}" for p in purity_issues)
    return issues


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

    violations.extend(
        _check_language_style_rules(
            text,
            low,
            field_name=field_name,
            profile=profile,
            company=company,
            candidate_name=candidate_name,
            lang=lang,
        )
    )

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
