"""Domain-adaptive & Education-first CV tailoring helper for cross-domain pivots and public-sector internships."""

import re
from .domain_taxonomy import education_text
from typing import Any, Dict, List, Optional, Tuple
from .domain_taxonomy import QA_TECH_NOISE_SKILLS, detect_domain_from_text, normalize_domain_key
from .georgian_utils import localize_degree_ka, localize_skill_ka

_QA_ONLY_SKILL_TOKENS = QA_TECH_NOISE_SKILLS

_TRANSFERABLE_SKILL_CUES = (
    "sql", "postgresql", "mysql", "python", "excel", "power bi", "tableau", "looker",
    "requirements analysis", "data", "analytics", "statistics", "econometrics",
    "financial", "economics", "research", "reporting", "agile", "scrum", "jira",
    "git", "crm", "zendesk", "salesforce", "sap", "erp", "1c", "oris", "ifrs",
    "compliance", "legal", "communication", "project management", "sdlc",
    "autocad", "revit", "haccp", "gmp", "figma", "photoshop", "pedagogy", "amadeus",
)

_TRANSFERABLE_BULLET_CUES = (
    "sql", "postgresql", "database", "data", "analy", "specification", "business",
    "financial", "calculation", "report", "python", "parsing", "requirements",
    "collaborated", "stakeholder", "process", "policy", "consistency", "rule",
    "metric", "research", "document", "validation", "workflow", "client", "patient",
    "student", "design", "budget", "contract", "compliance",
)

_QA_NOISE_BULLET_CUES = (
    "vividus", "playwright", "selenium", "chrome devtools", "viewport",
    "smoke", "retest", "bug report", "defect", "testrail", "allure", "pom",
    "equivalence partitioning", "boundary value",
)

# Bilingual EN/KA verified academic competency extractors across all major university faculties
_EDU_COMPETENCY_EXTRACTORS: Tuple[Tuple[str, str], ...] = (
    ("statistics", "Statistics"),
    ("სტატისტიკ", "Statistics"),
    ("econometrics", "Econometrics"),
    ("ეკონომეტრ", "Econometrics"),
    ("financial markets", "Financial Markets"),
    ("ფინანსური ბაზრ", "Financial Markets"),
    ("macroeconomic", "Macroeconomic Policy"),
    ("მაკროეკონომ", "Macroeconomic Policy"),
    ("empirical analysis", "Empirical Analysis"),
    ("ემპირიულ", "Empirical Analysis"),
    ("business process", "Business Process Analysis"),
    ("ბიზნეს-პროცეს", "Business Process Analysis"),
    ("financial logic", "Financial Logic"),
    ("accounting", "Accounting"),
    ("ბუღალტ", "Accounting"),
    ("finance", "Financial Analysis"),
    ("ფინანს", "Financial Analysis"),
    ("economics", "Economic Analysis"),
    ("ეკონომიკ", "Economic Analysis"),
    ("public administration", "Public Administration"),
    ("საჯარო მმართველ", "Public Administration"),
    ("საჯარო ადმინისტრ", "Public Administration"),
    ("marketing", "Digital Marketing"),
    ("მარკეტინგ", "Digital Marketing"),
    ("logistics", "Logistics"),
    ("ლოჯისტიკ", "Logistics"),
    ("law", "Legal Research"),
    ("სამართალ", "Legal Research"),
    ("იურიდ", "Legal Research"),
    ("medicine", "Clinical & Medical Sciences"),
    ("სამედიცინო", "Clinical & Medical Sciences"),
    ("მედიცინ", "Clinical & Medical Sciences"),
    ("pharmacy", "Pharmacology & Pharmacy"),
    ("ფარმაც", "Pharmacology & Pharmacy"),
    ("biotech", "Biotechnology & Lab Analysis"),
    ("ბიოტექ", "Biotechnology & Lab Analysis"),
    ("civil engineering", "Civil & Structural Engineering"),
    ("სამშენებლო", "Civil & Structural Engineering"),
    ("architecture", "Architectural Design"),
    ("არქიტექტურ", "Architectural Design"),
    ("psychology", "Psychology & People Assessment"),
    ("ფსიქოლოგ", "Psychology & People Assessment"),
    ("pedagogy", "Pedagogy & Curriculum Design"),
    ("პედაგოგ", "Pedagogy & Curriculum Design"),
    ("განათლების", "Education & Academic Instruction"),
    ("agriculture", "Agronomy & Food Science"),
    ("აგრონომ", "Agronomy & Food Science"),
    ("სურსათის", "Food Safety & HACCP"),
    ("journalism", "Media & Communications"),
    ("ჟურნალისტ", "Media & Communications"),
    ("graphic design", "Visual & Graphic Design"),
    ("დიზაინ", "Visual & Graphic Design"),
    ("tourism", "Tourism & Hospitality Management"),
    ("ტურიზმ", "Tourism & Hospitality Management"),
    ("computer science", "Computer Science"),
    ("კომპიუტერულ", "Computer Science"),
    ("informatics", "Information Systems"),
    ("ინფორმატიკ", "Information Systems"),
)


def detect_vacancy_language(
    *,
    job_title: str,
    description: str,
    portal: str = "",
) -> str:
    """
    Universal vacancy-driven language detector:
    If Georgian script (`[\\u10A0-\\u10FF]`) makes up >25% of alphabetic characters in the posting
    (or the posting comes from Georgian public-sector portal `hr.gov.ge`), returns `'ka'`; else `'en'`.
    """
    if (portal or "").strip().lower() == "hr.gov.ge":
        return "ka"
    combined = f"{job_title or ''}\n{description or ''}"
    ka_chars = len(re.findall(r"[\u10A0-\u10FF]", combined))
    alpha_chars = len(re.findall(r"[\u10A0-\u10FFA-Za-z]", combined))
    if alpha_chars == 0:
        return "en"
    if (ka_chars / alpha_chars) > 0.25:
        return "ka"
    return "en"


def is_georgian_public_or_non_swe_posting(
    *,
    job_title: str,
    description: str,
    portal: str,
    company: str = "",
) -> bool:
    """True when a vacancy is Georgian-language (>25% Georgian script or `hr.gov.ge`)."""
    del company
    return detect_vacancy_language(job_title=job_title, description=description, portal=portal) == "ka"


def resolve_auto_cv_language(
    *,
    requested_language: str,
    job_title: str,
    description: str,
    portal: str,
    company: str = "",
    candidate_industry: str = "general_professional",
) -> Tuple[str, str]:
    """
    Resolves `(cv_language, cover_letter_language)` strictly from the vacancy text in `auto` mode:
    Both CV and Cover Letter share the exact same `target_language` determined by the vacancy (>25% Georgian -> `ka`, else `en`).
    """
    del company, candidate_industry
    req = (requested_language or "auto").strip().lower()
    if req in ("en", "ka"):
        return req, req
    target_lang = detect_vacancy_language(job_title=job_title, description=description, portal=portal)
    return target_lang, target_lang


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

    # A role such as QA Analyst should follow its discipline before a generic analyst rule.
    if re.search(r"\b(?:qa|sdet|quality assurance|software test(?:er|ing)?)\b", title_low):
        return "qa_tech"
    if re.search(r"\b(?:help ?desk|it support|technical support|service desk)\b", title_low):
        return "technical_support"
    # Check finance/accounting FIRST so "Financial Analyst" routes to finance_accounting rather than data_analytics
    if any(w in title_low for w in ("ფინანს", "ბუღალტ", "აუდიტ", "financial", "finance", "accountant", "accounting", "audit")):
        return "finance_accounting"
    if any(w in title_low for w in ("ანალიტიკ", "analyst", "analytics", "data analyst", "data science", "სტატისტიკ", "ეკონომიკ", "კვლევ", "bi ")):
        return "data_analytics"

    detected = detect_domain_from_text(text_low, fallback_industry="")
    if detected and detected != "general_professional":
        return detected
    if (portal or "").lower() == "hr.gov.ge":
        return "public_admin_legal"
    return normalize_domain_key(fallback_industry)


def _extract_academic_skills_from_education(education: List[Dict[str, Any]]) -> List[str]:
    """Extracts verified academic competencies explicitly written in the candidate's own education records (EN + KA)."""
    if not education:
        return []
    blob = " ".join(education_text(e) for e in education if isinstance(e, dict)).lower()
    found: List[str] = []
    for kw, label in _EDU_COMPETENCY_EXTRACTORS:
        if kw in blob and label not in found:
            found.append(label)
    return found


_DOMAIN_KA_MAP: Dict[str, str] = {
    "data_analytics": "მონაცემთა და ბიზნეს-ანალიტიკა",
    "finance_accounting": "ფინანსური და ეკონომიკური ანალიზი",
    "banking_insurance": "საბანკო საქმე, დაკრედიტება და დაზღვევა",
    "public_admin_legal": "სამართალი, შესაბამისობა და საჯარო ადმინისტრირება",
    "customer_service": "მომხმარებელთა მომსახურება და კომუნიკაცია",
    "receptionist_hospitality": "სტუმარმასპინძლობა და ადმინისტრაციული მხარდაჭერა",
    "technical_support": "IT მხარდაჭერა და სისტემების ადმინისტრირება",
    "healthcare_hospital": "ჯანდაცვის ადმინისტრირება და პაციენტთა კოორდინაცია",
    "pharmacy_biotech": "ფარმაცია, ბიოტექნოლოგია და ლაბორატორიული ანალიზი",
    "logistics_supply_chain": "ლოჯისტიკა, შესყიდვები და მიწოდების ჯაჭვი",
    "marketing_growth": "ციფრული მარკეტინგი და ბრენდის განვითარება",
    "media_design": "დიზაინი, მედია და ვიზუალური კომუნიკაცია",
    "sales_bd": "გაყიდვები და ბიზნესის განვითარება",
    "hr_recruiting": "ადამიანური რესურსები და ტალანტების შერჩევა",
    "education_teaching": "განათლება, სწავლება და აკადემიური კოორდინაცია",
    "engineering_construction": "ინჟინერია, არქიტექტურა და მშენებლობა",
    "agriculture_food": "აგრონომია და სურსათის უვნებლობა",
    "aviation_tourism": "ტურიზმი, მოგზაურობა და ავიაცია",
    "software_engineering": "პროგრამული უზრუნველყოფის ინჟინერია",
    "qa_tech": "ხარისხის უზრუნველყოფა (QA) და ტესტირება",
}

_DOMAIN_EN_MAP: Dict[str, str] = {
    "data_analytics": "Data & Business Analytics",
    "finance_accounting": "Finance, Accounting & Economic Analysis",
    "banking_insurance": "Banking, Credit & Insurance Operations",
    "public_admin_legal": "Legal, Compliance & Public Administration",
    "customer_service": "Customer Operations & Client Support",
    "receptionist_hospitality": "Front Office & Hospitality Operations",
    "technical_support": "IT Support & Systems Troubleshooting",
    "healthcare_hospital": "Healthcare Administration & Patient Coordination",
    "pharmacy_biotech": "Pharmacy, Biotechnology & Lab Operations",
    "logistics_supply_chain": "Logistics, Procurement & Supply Chain",
    "marketing_growth": "Digital Marketing & Brand Growth",
    "media_design": "Media, Creative & Visual Design",
    "sales_bd": "Sales & Business Development",
    "hr_recruiting": "Human Resources & Talent Acquisition",
    "education_teaching": "Education, Teaching & Academic Coordination",
    "engineering_construction": "Civil Engineering, Architecture & Construction",
    "agriculture_food": "Agronomy, Agriculture & Food Safety",
    "aviation_tourism": "Aviation, Travel & Tourism Operations",
    "software_engineering": "Software Engineering & Web Systems",
    "qa_tech": "Quality Assurance & Software Testing",
}


def _build_pivot_headline(
    *,
    target_domain: str,
    education: List[Dict[str, Any]],
    transferable_skills: List[str],
    cv_language: str,
) -> str:
    """Builds a 100% truthful headline anchored to verified Education + transferable skills (zero fake titles)."""
    top_tools = [s for s in transferable_skills if s.lower() in ("sql", "postgresql", "python", "excel", "power bi", "tableau", "autocad", "revit", "figma", "haccp", "ifrs", "1c", "oris", "sap", "amadeus")][:3]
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
        dom_ka = _DOMAIN_KA_MAP.get(target_domain, "პროფესიული და ოპერაციული მხარდაჭერა")
        if deg_ka:
            return f"{deg_ka} | {dom_ka}{tools_suffix}"
        return f"{dom_ka}{tools_suffix}"

    dom_en = _DOMAIN_EN_MAP.get(target_domain, "Professional & Operations Support")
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
    """Generates a factual, domain-adaptive Education-first summary grounded in verified degrees + competencies."""
    top_sk = skills[:6]
    edu_parts: List[str] = []
    for ed in (education or [])[:2]:
        if not isinstance(ed, dict):
            continue
        deg = str(ed.get("degree") or "").strip()
        inst = str(ed.get("institution") or "").strip()
        fac = str(ed.get("faculty") or "").strip()
        if cv_language == "ka":
            deg = localize_degree_ka(deg)
            inst = localize_degree_ka(inst)
        inst_part = f"{inst} — {fac}" if (inst and fac) else (inst or fac)
        if deg and inst_part:
            edu_parts.append(f"{deg} ({inst_part})")
        elif deg:
            edu_parts.append(deg)
    edu_str = " და ".join(edu_parts) if cv_language == "ka" else " and ".join(edu_parts)
    work_comps = list(dict.fromkeys(str(w.get("company") or "").strip() for w in (work_history or [])[:2] if isinstance(w, dict) and w.get("company")))
    comp_str = ", ".join(work_comps)

    if cv_language == "ka":
        dom_lbl_ka = _DOMAIN_KA_MAP.get(target_domain, "პროფესიული მიმართულება")
        sk_ka = ", ".join(localize_skill_ka(s) for s in top_sk)
        edu_lead = f"აკადემიური განათლება — {edu_str}." if edu_str else f"მიზანმიმართული აკადემიური მომზადება ({dom_lbl_ka})."
        exp_clause = (
            f" პრაქტიკული გამოცდილება ({comp_str}) აძლიერებს გუნდური მუშაობის, სტრუქტურირებული დოკუმენტაციისა და მიზნობრივი ამოცანების შესრულების უნარებს."
            if comp_str
            else f" აკადემიური კვლევითი და პრაქტიკული მომზადება მიმართულია {dom_lbl_ka}-ის ამოცანების ეფექტურ შესრულებაზე."
        )
        sk_clause = f" ძირითადი კომპეტენციები მოიცავს: {sk_ka}." if sk_ka else ""
        return f"{edu_lead}{sk_clause}{exp_clause}".strip()

    dom_lbl_en = _DOMAIN_EN_MAP.get(target_domain, "professional operations")
    sk_en = ", ".join(top_sk)
    edu_lead = f"Grounded in {edu_str} with strong academic training aligned to {dom_lbl_en}." if edu_str else f"Early-career candidate with academic training aligned to {dom_lbl_en}."
    exp_clause = (
        f" Complemented by practical experience at {comp_str} across structured documentation, analysis, and collaborative execution."
        if comp_str
        else f" Ready to apply verified coursework, projects, and core discipline standards in {dom_lbl_en}."
    )
    sk_clause = f" Verified competencies include {sk_en}." if sk_en else ""
    return f"{edu_lead}{sk_clause}{exp_clause}".strip()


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
    experience_years: Optional[float] = None,
) -> Dict[str, Any]:
    """
    Adapts CV domain framing, headline, skills, work-experience depth, and section order (Education-First):
    - Automatically enables `education_first = True` whenever a candidate has `< 1.0` year of commercial
      experience (or empty `work_history`) and verified education across ALL editions and ALL sectors.
    - When pivoting away from QA/Tech, strips QA-only noise while keeping non-IT specialist skills intact.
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
    is_minimal_work_grad = (
        not work_history
        or (experience_years is not None and float(experience_years) < 1.0)
    )
    education_first = bool(education) and (
        is_minimal_work_grad
        or (
            cv_style == "tailored"
            and (
                is_domain_pivot
                or (is_internship and target_domain in ("data_analytics", "finance_accounting", "public_admin_legal", "banking_insurance", "education_teaching", "pharmacy_biotech"))
            )
        )
    )

    if not is_domain_pivot:
        return {
            "target_domain": target_domain,
            "is_domain_pivot": False,
            "education_first": education_first,
            "adapted_headline": candidate_headline,
            "adapted_skills": core_skills,
            "adapted_work_history": work_history,
            "pivot_summary": (
                build_education_first_summary(
                    target_domain=target_domain,
                    education=education,
                    skills=core_skills,
                    work_history=work_history,
                    cv_language=cv_language,
                )
                if (education_first and not work_history)
                else ""
            ),
        }

    req_low_set = {r.lower() for r in req_list}
    filtered_skills: List[str] = []
    # Only strip QA-only noise when pivoting AWAY from QA/Software Engineering — never drop non-IT specialist skills!
    pivoting_away_from_qa = cand_ind in ("qa_tech", "software_engineering") and target_domain not in ("qa_tech", "software_engineering")
    if pivoting_away_from_qa:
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
        filtered_skills = [
            sk for sk in core_skills
            if sk.lower().strip() not in _QA_ONLY_SKILL_TOKENS or sk.lower().strip() in req_low_set or target_domain == "qa_tech"
        ]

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
