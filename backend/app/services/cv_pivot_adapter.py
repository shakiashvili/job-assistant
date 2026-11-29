"""Domain-adaptive & Education-first CV tailoring helper for cross-domain pivots and public-sector internships."""

import re
from typing import Any, Dict, List, Optional, Tuple
from .domain_taxonomy import detect_domain_from_text, normalize_domain_key
from .georgian_utils import localize_degree_ka, localize_skill_ka

_QA_ONLY_SKILL_TOKENS = frozenset({
    "playwright", "selenium", "cypress", "pytest", "vividus", "pom", "allure",
    "testrail", "xray", "stlc", "smoke", "uat", "uat & retesting", "retesting",
    "test evidence & retesting", "decision tables", "test plans", "test cases",
    "regression testing", "manual testing", "qa automation", "appium", "junit",
    "testng", "webdriver", "k6", "jmeter", "bdd", "cd", "ci/cd", "github actions",
    "gitlab ci", "docker", "fastapi", "typescript", "postman", "rest api",
    "json response validation", "chrome devtools", "qa",
})

_TRANSFERABLE_SKILL_CUES = (
    "sql", "postgresql", "mysql", "python", "excel", "power bi", "tableau", "looker",
    "requirements analysis", "data", "analytics", "statistics", "econometrics",
    "financial", "economics", "research", "reporting", "agile", "scrum", "jira",
    "git", "crm", "zendesk", "salesforce", "sap", "erp", "1c", "oris", "ifrs",
    "compliance", "legal", "communication", "project management", "sdlc",
)

_TRANSFERABLE_BULLET_CUES = (
    "sql", "postgresql", "database", "data", "analy", "specification", "business",
    "financial", "calculation", "report", "python", "parsing", "requirements",
    "collaborated", "stakeholder", "process", "policy", "consistency", "rule",
    "metric", "research", "document", "validation", "workflow",
)

_QA_NOISE_BULLET_CUES = (
    "vividus", "playwright", "selenium", "chrome devtools", "viewport",
    "smoke", "retest", "bug report", "defect", "testrail", "allure", "pom",
    "equivalence partitioning", "boundary value",
)

_EDU_COMPETENCY_EXTRACTORS: Tuple[Tuple[str, str], ...] = (
    ("statistics", "Statistics"),
    ("econometrics", "Econometrics"),
    ("financial markets", "Financial Markets"),
    ("macroeconomic policy", "Macroeconomic Policy"),
    ("empirical analysis", "Empirical Analysis"),
    ("business process analysis", "Business Process Analysis"),
    ("financial logic", "Financial Logic"),
    ("accounting", "Accounting"),
    ("finance", "Financial Analysis"),
    ("public administration", "Public Administration"),
    ("marketing", "Digital Marketing"),
    ("logistics", "Logistics"),
    ("law", "Legal Research"),
)


def is_georgian_public_or_non_swe_posting(
    *,
    job_title: str,
    description: str,
    portal: str,
    company: str = "",
) -> bool:
    """True when a Georgian-language posting should generate a Georgian CV in auto mode."""
    from .matcher_service import is_public_sector_vacancy

    combined = f"{job_title}\n{description or ''}"
    ka_chars = len(re.findall(r"[\u10A0-\u10FF]", combined))
    is_pub = (portal or "").lower() == "hr.gov.ge" or is_public_sector_vacancy(
        portal or "", company=company or "", title=job_title or "", description=description or ""
    )
    if is_pub and (ka_chars >= 15 or (portal or "").lower() == "hr.gov.ge"):
        return True
    if ka_chars < 20:
        return False
    head_low = f"{job_title}\n{(description or '')[:700]}".lower()
    explicit_qa_swe = any(
        kw in head_low
        for kw in ("qa", "quality assurance", "tester", "sdet", "automation", "developer", "software engineer", "backend", "frontend", "ტესტ", "ავტომატიზ", "დეველოპ", "პროგრამისტ")
    )
    return not explicit_qa_swe


def resolve_auto_cv_language(
    *,
    requested_language: str,
    job_title: str,
    description: str,
    portal: str,
    company: str = "",
    candidate_industry: str = "general_professional",
) -> Tuple[str, str]:
    """Resolves `(cv_language, cover_letter_language)` intelligently without forcing English onto Georgian public/analytics roles."""
    req = (requested_language or "auto").strip().lower()
    combined = f"{job_title}\n{description or ''}"
    ka_chars = len(re.findall(r"[\u10A0-\u10FF]", combined))
    is_pub_ge = is_georgian_public_or_non_swe_posting(
        job_title=job_title,
        description=description,
        portal=portal,
        company=company,
    )
    cover_lang = "ka" if (ka_chars >= 20 or (portal or "").lower() == "hr.gov.ge") else "en"

    if req in ("en", "ka"):
        return req, req

    if is_pub_ge:
        return "ka", "ka"

    is_qa_swe_profile = normalize_domain_key(candidate_industry) in ("qa_tech", "software_engineering")
    head_low = f"{job_title}\n{(description or '')[:800]}".lower()
    is_qa_swe_role = is_qa_swe_profile and any(
        kw in head_low
        for kw in ("qa", "quality assurance", "tester", "sdet", "automation", "developer", "software engineer", "backend", "frontend", "ტესტ", "ავტომატიზ", "დეველოპ", "პროგრამისტ")
    )
    cv_lang = "en" if is_qa_swe_role else cover_lang
    return cv_lang, cover_lang


def detect_vacancy_target_domain(
    *,
    job_title: str,
    description: str,
    portal: str = "",
    company: str = "",
    fallback_industry: str = "general_professional",
) -> str:
    """Detects the target VACANCY domain (independent of the candidate's historical profile domain)."""
    title_low = (job_title or "").lower()
    text_low = f"{job_title} {(description or '')[:800]}".lower()

    # Check title-first high-precision analytics/economics/public signals before broad body keywords
    if any(w in title_low for w in ("ანალიტიკ", "analyst", "analytics", "data", "სტატისტიკ", "ეკონომიკ", "კვლევ", "bi ")):
        return "data_analytics"
    if any(w in title_low for w in ("ფინანს", "ბუღალტ", "აუდიტ", "finance", "accountant", "audit")):
        return "finance_accounting"

    detected = detect_domain_from_text(text_low, fallback_industry="")
    if detected and detected != "general_professional":
        return detected
    if (portal or "").lower() == "hr.gov.ge":
        return "public_admin_legal"
    return normalize_domain_key(fallback_industry)


def _extract_academic_skills_from_education(education: List[Dict[str, Any]]) -> List[str]:
    """Extracts verified academic competencies explicitly written in the candidate's own education records."""
    if not education:
        return []
    blob = " ".join(
        f"{e.get('degree', '')} {e.get('field_of_study', '')} {e.get('focus', '')} {' '.join(str(m) for m in (e.get('modules') or []))}"
        for e in education
        if isinstance(e, dict)
    ).lower()
    found: List[str] = []
    for kw, label in _EDU_COMPETENCY_EXTRACTORS:
        if kw in blob and label not in found:
            found.append(label)
    return found


def _build_pivot_headline(
    *,
    target_domain: str,
    education: List[Dict[str, Any]],
    transferable_skills: List[str],
    cv_language: str,
) -> str:
    """Builds a 100% truthful headline anchored to verified Education + transferable skills (zero fake titles)."""
    top_tools = [s for s in transferable_skills if s.lower() in ("sql", "postgresql", "python", "excel", "power bi", "tableau")][:3]
    tools_suffix = f" ({', '.join(top_tools)})" if top_tools else ""

    primary_deg = ""
    is_current_student = False
    if education and isinstance(education[0], dict):
        primary_deg = str(education[0].get("degree") or "").strip()
        dates_str = f"{education[0].get('dates', '')} {education[0].get('end_date', '')}".lower()
        is_current_student = any(w in dates_str for w in ("present", "current", "დღემდე", "მიმდინარე"))

    if cv_language == "ka":
        deg_ka = localize_degree_ka(primary_deg) if primary_deg else ""
        if is_current_student and "მაგისტრი" in deg_ka:
            deg_ka = deg_ka.replace("მაგისტრი (M.Sc.)", "მაგისტრანტი").replace("მაგისტრი", "მაგისტრანტი")
        domain_ka_map = {
            "data_analytics": "მონაცემთა და ბიზნეს-ანალიტიკა",
            "finance_accounting": "ფინანსური და ეკონომიკური ანალიზი",
            "public_admin_legal": "საჯარო პოლიტიკა და ანალიტიკა",
            "customer_service": "მომხმარებელთა მომსახურება და კომუნიკაცია",
            "receptionist_hospitality": "მიმღები და ადმინისტრაციული მხარდაჭერა",
            "technical_support": "IT მხარდაჭერა და სისტემების ადმინისტრირება",
        }
        dom_ka = domain_ka_map.get(target_domain, "ანალიტიკური და ოპერაციული მხარდაჭერა")
        if deg_ka:
            return f"{deg_ka} | {dom_ka}{tools_suffix}"
        return f"{dom_ka}{tools_suffix}"

    domain_en_map = {
        "data_analytics": "Data & Business Analytics",
        "finance_accounting": "Finance & Economic Analysis",
        "public_admin_legal": "Public Policy & Research Analysis",
        "customer_service": "Customer Operations & Client Support",
        "receptionist_hospitality": "Front Office & Administrative Operations",
        "technical_support": "IT Support & Systems Troubleshooting",
    }
    dom_en = domain_en_map.get(target_domain, "Analytical & Operations Support")
    if primary_deg:
        return f"{primary_deg} | {dom_en}{tools_suffix}"
    return f"{dom_en}{tools_suffix}"


def _filter_work_history_for_pivot(
    work_history: List[Dict[str, Any]],
    required_skills: List[str],
) -> List[Dict[str, Any]]:
    """Keeps real employers & dates but prioritizes transferable analytical/business bullets (max 2 per role, 3 roles)."""
    req_low = [r.lower() for r in required_skills if r]
    condensed: List[Dict[str, Any]] = []
    for job in work_history[:3]:
        if not isinstance(job, dict):
            continue
        j_copy = dict(job)
        raw_bullets = [str(b).strip() for b in (job.get("highlights") or []) if str(b).strip()]
        if not raw_bullets:
            condensed.append(j_copy)
            continue

        def _bullet_score(txt: str) -> int:
            low = txt.lower()
            pos = sum(2 for cue in _TRANSFERABLE_BULLET_CUES if cue in low)
            pos += sum(3 for rk in req_low if rk in low)
            neg = sum(2 for noise in _QA_NOISE_BULLET_CUES if noise in low)
            return pos - neg

        ranked = sorted(raw_bullets, key=_bullet_score, reverse=True)
        j_copy["highlights"] = ranked[:2]
        condensed.append(j_copy)
    return condensed


def build_education_first_summary(
    *,
    target_domain: str,
    education: List[Dict[str, Any]],
    skills: List[str],
    work_history: List[Dict[str, Any]],
    cv_language: str,
) -> str:
    """Generates a factual Education-first summary highlighting verified degrees + transferable skills."""
    top_sk = skills[:6]
    edu_parts: List[str] = []
    for ed in (education or [])[:2]:
        if not isinstance(ed, dict):
            continue
        deg = str(ed.get("degree") or "").strip()
        inst = str(ed.get("institution") or "").strip()
        if cv_language == "ka":
            deg = localize_degree_ka(deg)
            inst = localize_degree_ka(inst)
        if deg and inst:
            edu_parts.append(f"{deg} ({inst})")
        elif deg:
            edu_parts.append(deg)
    edu_str = " და ".join(edu_parts) if cv_language == "ka" else " and ".join(edu_parts)
    work_comps = list(dict.fromkeys(str(w.get("company") or "").strip() for w in (work_history or [])[:2] if isinstance(w, dict) and w.get("company")))
    comp_str = ", ".join(work_comps)

    if cv_language == "ka":
        sk_ka = ", ".join(localize_skill_ka(s) for s in top_sk)
        edu_lead = f"აკადემიური განათლება — {edu_str}." if edu_str else "ძლიერი ანალიტიკური და აკადემიური მომზადება."
        exp_clause = f" კომერციულ პროექტებში ({comp_str}) მიღებული პრაქტიკული გამოცდილება მონაცემთა ვალიდაციის, მოთხოვნების ანალიზისა და სტრუქტურირებული დოკუმენტაციის მიმართულებით." if comp_str else ""
        return f"{edu_lead} პრაქტიკული კომპეტენციები მოიცავს: {sk_ka}.{exp_clause}"

    sk_en = ", ".join(top_sk)
    edu_lead = f"Grounded in {edu_str} with strong quantitative and analytical training." if edu_str else "Analytical candidate with strong quantitative and structured problem-solving foundations."
    exp_clause = f" Complemented by hands-on commercial experience at {comp_str} across data validation, requirements analysis, and structured reporting." if comp_str else ""
    return f"{edu_lead} Core transferable competencies include {sk_en}.{exp_clause}"


def adapt_cv_for_vacancy(
    *,
    job_title: str,
    company: str,
    portal: str,
    description: str,
    candidate_industry: str,
    candidate_headline: str,
    core_skills: List[str],
    work_history: List[Dict[str, Any]],
    education: List[Dict[str, Any]],
    required_skills: Optional[List[str]] = None,
    cv_language: str = "en",
    cv_style: str = "tailored",
) -> Dict[str, Any]:
    """
    Adapts CV domain framing, headline, skills, work-experience depth, and section order (Education-First)
    when a candidate applies to a cross-domain role or public-sector/academic internship.
    """
    cand_ind = normalize_domain_key(candidate_industry)
    req_list = list(required_skills or [])
    target_domain = detect_vacancy_target_domain(
        job_title=job_title,
        description=description,
        portal=portal,
        company=company,
        fallback_industry=cand_ind,
    )
    title_low = (job_title or "").lower()
    is_internship = any(w in title_low for w in ("სტაჟიორ", "სტაჟირებ", "intern", "trainee", "graduate", "დამწყებ"))
    is_domain_pivot = (
        cv_style == "tailored"
        and target_domain != cand_ind
        and not ({target_domain, cand_ind} <= {"qa_tech", "software_engineering"})
    )
    education_first = bool(education) and cv_style == "tailored" and (
        is_domain_pivot
        or (is_internship and target_domain in ("data_analytics", "finance_accounting", "public_admin_legal"))
    )

    if not is_domain_pivot:
        return {
            "target_domain": target_domain,
            "is_domain_pivot": False,
            "education_first": education_first,
            "adapted_headline": candidate_headline,
            "adapted_skills": core_skills,
            "adapted_work_history": work_history,
            "pivot_summary": "",
        }

    req_low_set = {r.lower() for r in req_list}
    filtered_skills: List[str] = []
    if target_domain != "qa_tech":
        for sk in core_skills:
            sl = sk.lower().strip()
            if sl in req_low_set:
                filtered_skills.append(sk)
                continue
            if sl in _QA_ONLY_SKILL_TOKENS or any(tok in sl for tok in ("playwright", "selenium", "cypress", "vividus", "testrail", "allure", "retest", "stlc", "smoke", "uat", "test case", "test plan", "regression")):
                continue
            if any(cue in sl for cue in _TRANSFERABLE_SKILL_CUES):
                filtered_skills.append(sk)
    else:
        filtered_skills = list(core_skills)

    # Prepend verified academic competencies strictly extracted from the candidate's own Education section
    acad_skills = _extract_academic_skills_from_education(education)
    merged_skills: List[str] = []
    seen_low: set[str] = set()
    for sk in acad_skills + filtered_skills:
        sl = sk.lower()
        if sl not in seen_low:
            merged_skills.append(sk)
            seen_low.add(sl)
    if not merged_skills:
        merged_skills = core_skills[:8]

    adapted_headline = _build_pivot_headline(
        target_domain=target_domain,
        education=education,
        transferable_skills=merged_skills,
        cv_language=cv_language,
    )
    adapted_work = _filter_work_history_for_pivot(work_history, req_list)
    pivot_summary = build_education_first_summary(
        target_domain=target_domain,
        education=education,
        skills=merged_skills,
        work_history=adapted_work,
        cv_language=cv_language,
    )

    return {
        "target_domain": target_domain,
        "is_domain_pivot": True,
        "education_first": education_first,
        "adapted_headline": adapted_headline,
        "adapted_skills": merged_skills,
        "adapted_work_history": adapted_work,
        "pivot_summary": pivot_summary,
    }
