import logging
from typing import Dict, Any, List, Optional
from urllib.parse import quote_plus
from pydantic import BaseModel, Field
from ..domain_taxonomy import DOMAIN_QUERY_TEMPLATES, normalize_domain_key

logger = logging.getLogger(__name__)


class SearchQueryPackage(BaseModel):
    target_role: str = "Specialist"
    detected_industry: str = "General Professional"
    primary_queries_ge: List[str] = Field(default_factory=list)
    adjacent_queries_ge: List[str] = Field(default_factory=list)
    internship_queries: List[str] = Field(default_factory=lambda: ["სტაჟიორი", "დამწყები", "Junior", "Trainee"])
    remote_keywords_int: List[str] = Field(default_factory=list)
    jobs_ge_urls: List[str] = Field(default_factory=list)
    hr_ge_urls: List[str] = Field(default_factory=list)
    headhunter_urls: List[str] = Field(default_factory=list)
    hr_gov_queries: List[str] = Field(default_factory=list)
    djinni_url: Optional[str] = None
    dou_url: Optional[str] = None
    justjoin_url: Optional[str] = None
    linkedin_urls: List[str] = Field(default_factory=list)
    linkedin_boolean_queries: List[Dict[str, Any]] = Field(default_factory=list)
    xray_queries: List[Dict[str, Any]] = Field(default_factory=list)
    domain_keywords: List[str] = Field(default_factory=list)
    adjacent_keywords: List[str] = Field(default_factory=list)
    search_queries_en: List[str] = Field(default_factory=list)
    search_queries_ka: List[str] = Field(default_factory=list)
    negative_keywords: List[str] = Field(default_factory=list)


_LINKEDIN_REGIONS: List[Dict[str, str]] = [
    {"region": "European Union", "geo_id": "91000000", "short": "EU"},
    {"region": "EMEA", "geo_id": "91000007", "short": "EMEA"},
]


def _quote_bool_term(term: str) -> str:
    cleaned = " ".join(str(term or "").replace('"', "").split()).strip()
    if not cleaned:
        return ""
    return f'"{cleaned}"' if (" " in cleaned or "-" in cleaned or "/" in cleaned) else cleaned


def build_linkedin_boolean_searches(
    *,
    primary_role: str,
    target_industry: str,
    ai_queries_en: List[str],
    remote_int: List[str],
    ai_negative_kw: List[str],
    cap_exp: float,
) -> tuple[List[Dict[str, Any]], List[str]]:
    """
    Builds dynamic, profile-driven LinkedIn Boolean Job Searches for European Union and EMEA:
    - Strictly tailored to the candidate's actual role/profession (zero hardcoded QA defaults for non-QA users).
    - Uses Boolean syntax for Contractor / B2B, Part-Time, and Full-Time remote vacancies.
    - Applies LinkedIn experience level filters (`f_E`) and seniority exclusions matching candidate's experience band.
    """
    import re as _re

    role_candidates: List[str] = []
    # Prioritize AI-extracted English queries, then cleaned primary_role and remote_int
    for raw in list(ai_queries_en or []) + [primary_role] + list(remote_int or []):
        t = str(raw or "").strip()
        if not t:
            continue
        # Strip parenthetical noise like "(Test Design & API Quality)" so Boolean stays crisp
        base = _re.sub(r"\([^)]*\)", "", t).strip(" -–—/|")
        if not base or not _re.search(r"[A-Za-z]", base):
            continue
        if base.lower() not in {x.lower() for x in role_candidates}:
            role_candidates.append(base)
        if len(role_candidates) >= 4:
            break

    # For early-career candidates of ANY profession, include a clean "Junior <role>" variant
    # without hardcoding any single domain.
    if cap_exp <= 2.5 and role_candidates:
        lead_role = role_candidates[0]
        if not _re.search(r"\b(junior|jr\.?|entry|intern|trainee)\b", lead_role, _re.I):
            jr_variant = f"Junior {lead_role}"
            if jr_variant.lower() not in {x.lower() for x in role_candidates}:
                role_candidates.insert(0, jr_variant)
        role_candidates = role_candidates[:4]

    if not role_candidates:
        return [], []

    role_bool = " OR ".join(q for q in (_quote_bool_term(r) for r in role_candidates) if q)
    role_lower_blob = " ".join(role_candidates).lower()
    is_senior_target = any(w in role_lower_blob for w in ("senior", "lead", "principal", "staff", "director", "head", "manager"))

    # LinkedIn f_E codes: 1=Internship, 2=Entry level, 3=Associate, 4=Mid-Senior, 5=Director
    not_terms: List[str] = []
    if cap_exp <= 1.5:
        f_e = "1,2"
        exp_label = "Internship & Entry Level (0–1.5 yrs)"
        if not is_senior_target:
            not_terms.extend(["Senior", "Lead", "Principal", "Staff", "Director", "Architect"])
    elif cap_exp <= 3.0:
        f_e = "2,3"
        exp_label = "Entry & Associate (0–3 yrs)"
        if not is_senior_target:
            not_terms.extend(["Senior", "Lead", "Principal", "Staff", "Director", "Architect"])
    elif cap_exp <= 6.0:
        f_e = "3,4"
        exp_label = "Associate & Mid-Senior (3–6 yrs)"
        if not is_senior_target:
            not_terms.extend(["Director", "VP", "Head of"])
    else:
        f_e = "4"
        exp_label = "Mid-Senior & Senior (6+ yrs)"

    for nkw in (ai_negative_kw or [])[:4]:
        clean_nkw = str(nkw or "").strip()
        if clean_nkw and _re.search(r"[A-Za-z]", clean_nkw):
            if clean_nkw.lower() not in {x.lower() for x in not_terms}:
                not_terms.append(clean_nkw)

    not_clause = ""
    if not_terms:
        not_joined = " OR ".join(q for q in (_quote_bool_term(t) for t in not_terms[:8]) if q)
        not_clause = f" NOT ({not_joined})"

    # Employment variants: Contractor/B2B, Part-Time, Full-Time (all Remote: f_WT=2)
    employment_variants = [
        {
            "key": "b2b_contractor",
            "title_suffix": "B2B / Contractor (Remote)",
            "f_jt": "C",
            "employment_types": ["CONTRACT_B2B"],
            "bool_suffix": 'AND ("B2B" OR "contractor" OR "contract" OR "freelance")',
        },
        {
            "key": "part_time",
            "title_suffix": "Part-Time (Remote)",
            "f_jt": "P",
            "employment_types": ["PART_TIME"],
            "bool_suffix": 'AND ("part-time" OR "part time" OR "flexible")',
        },
        {
            "key": "full_time_or_contract",
            "title_suffix": "Full-Time / Contractor / Part-Time (Remote)",
            "f_jt": "F,C,P",
            "employment_types": ["FULL_TIME", "CONTRACT_B2B", "PART_TIME"],
            "bool_suffix": 'AND ("contractor" OR "B2B" OR "part-time" OR "full-time")',
        },
    ]

    queries: List[Dict[str, Any]] = []
    urls: List[str] = []
    for reg in _LINKEDIN_REGIONS:
        for var in employment_variants:
            bool_q = f"({role_bool}) {var['bool_suffix']}{not_clause}".strip()
            params = (
                f"keywords={quote_plus(bool_q)}"
                f"&location={quote_plus(reg['region'])}"
                f"&geoId={reg['geo_id']}"
                f"&f_WT=2"
                f"&f_JT={quote_plus(var['f_jt'])}"
                f"&f_E={quote_plus(f_e)}"
                f"&sortBy=DD"
            )
            search_url = f"https://www.linkedin.com/jobs/search/?{params}"
            guest_api_url = f"https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search?{params}&start=0"
            queries.append({
                "id": f"linkedin_{reg['short'].lower()}_{var['key']}",
                "label": f"LinkedIn {reg['short']} — {var['title_suffix']}",
                "region": reg["region"],
                "geo_id": reg["geo_id"],
                "employment_types": var["employment_types"],
                "f_jt": var["f_jt"],
                "f_wt": "2",
                "experience_filter": f_e,
                "experience_label": exp_label,
                "boolean_query": bool_q,
                "search_url": search_url,
                "guest_api_url": guest_api_url,
            })
            urls.append(search_url)

    return queries, urls


def build_xray_search_queries(
    *,
    primary_role: str,
    ai_queries_en: List[str],
    remote_int: List[str],
    ai_negative_kw: List[str],
    cap_exp: float,
) -> List[Dict[str, Any]]:
    """
    Constructs Google X-Ray Boolean search queries targeting LinkedIn Jobs and public ATS boards
    (Greenhouse, Lever, Ashby) for Remote / B2B / Contract / Part-Time roles across ANY profession.
    """
    import re as _re

    terms: List[str] = []
    for raw in list(ai_queries_en or []) + [primary_role] + list(remote_int or []):
        base = _re.sub(r"\([^)]*\)", "", str(raw or "")).strip(" -–—/|")
        if base and _re.search(r"[A-Za-z]", base) and base.lower() not in {t.lower() for t in terms}:
            terms.append(base)
        if len(terms) >= 3:
            break
    if not terms:
        return []

    role_clause = " OR ".join(q for q in (_quote_bool_term(t) for t in terms) if q)
    excl_terms: List[str] = []
    if cap_exp <= 2.5 and not any(w in " ".join(terms).lower() for w in ("senior", "lead", "principal", "director")):
        excl_terms.extend(["Senior", "Lead", "Principal", "Director"])
    for nkw in (ai_negative_kw or [])[:3]:
        clean = str(nkw or "").strip()
        if clean and _re.search(r"[A-Za-z]", clean) and clean.lower() not in {e.lower() for e in excl_terms}:
            excl_terms.append(clean)
    neg_clause = " " + " ".join(f"-{_quote_bool_term(t)}" for t in excl_terms[:5]) if excl_terms else ""

    targets = [
        (
            "xray_linkedin_remote_b2b",
            "X-Ray: LinkedIn Jobs (Remote / B2B / Contractor)",
            'site:linkedin.com/jobs/view ({roles}) ("remote" OR "EMEA" OR "Europe") ("B2B" OR "contractor" OR "contract" OR "part-time"){neg}',
        ),
        (
            "xray_greenhouse_remote",
            "X-Ray: Greenhouse ATS Boards (Remote)",
            'site:boards.greenhouse.io ({roles}) ("remote" OR "EMEA" OR "worldwide"){neg}',
        ),
        (
            "xray_lever_remote",
            "X-Ray: Lever ATS Boards (Remote)",
            'site:jobs.lever.co ({roles}) ("remote" OR "EMEA" OR "contractor"){neg}',
        ),
        (
            "xray_ashby_remote",
            "X-Ray: Ashby ATS Boards (Remote)",
            'site:jobs.ashbyhq.com ({roles}) ("remote" OR "EMEA" OR "worldwide"){neg}',
        ),
    ]
    out: List[Dict[str, Any]] = []
    for qid, label, tmpl in targets:
        q_str = tmpl.format(roles=role_clause, neg=neg_clause).strip()
        out.append({
            "id": qid,
            "label": label,
            "xray_query": q_str,
            "search_url": f"https://www.google.com/search?q={quote_plus(q_str)}",
        })
    return out


_DOMAIN_QUERY_TEMPLATES: Dict[str, Dict[str, Any]] = DOMAIN_QUERY_TEMPLATES


def build_search_queries(
    parsed_skills: Optional[Dict[str, Any]] = None,
    headline: str = "",
) -> Dict[str, Any]:
    """
    Universal Dynamic Real-Time Search Query Generator (query_builder.py).
    Builds primary, adjacent, public-sector internship, and international remote search queries
    dynamically for ANY uploaded candidate profile (Tech, Logistics, Finance, Marketing, Public, etc.).
    """
    skills = parsed_skills or {}
    target_industry = normalize_domain_key(str(skills.get("target_industry") or "general_professional"))
    detected_ind = str(skills.get("detected_industry") or target_industry)
    primary_role = str(skills.get("primary_role") or headline or skills.get("headline") or "Specialist").strip()
    adj_roles = [str(r) for r in (skills.get("adjacent_roles") or []) if r]
    verified = [str(s) for s in (skills.get("verified_skills") or skills.get("all_skills") or []) if s]
    raw_exp = skills.get("years_of_experience")
    exp_years = float(raw_exp) if raw_exp is not None else 0.0
    explicit_cap = skills.get("max_allowed_years")
    if explicit_cap is not None and not (raw_exp is None and float(explicit_cap) == 2.0):
        cap_exp = float(explicit_cap)
    elif exp_years <= 0.5:
        cap_exp = 1.0
    elif exp_years <= 1.5:
        cap_exp = 1.5
    elif exp_years <= 2.5:
        cap_exp = round(exp_years + 0.5, 1)
    elif exp_years <= 5.0:
        cap_exp = round(exp_years + 1.5, 1)
    else:
        cap_exp = round(exp_years + 3.0, 1)

    tmpl = _DOMAIN_QUERY_TEMPLATES.get(target_industry)
    if tmpl:
        primary_ge = list(tmpl["primary_ge"])
        adjacent_ge = list(tmpl["adjacent_ge"])
        remote_int = list(tmpl["remote_int"])
        is_it = bool(tmpl["is_it_category"])
        jobs_ge_cid = tmpl.get("jobs_ge_cid")
        djinni_kw = tmpl["djinni_kw"]
        dou_cat = tmpl["dou_cat"]
        justjoin_cat = tmpl["justjoin_cat"]
        domain_kw = list(tmpl["domain_kw"])
        adjacent_kw = list(tmpl["adjacent_kw"])
    else:
        # Completely dynamic construction for any arbitrary/custom industry!
        role_tokens = [w for w in primary_role.replace("/", " ").split() if len(w) >= 3][:2]
        primary_ge = role_tokens or [primary_role]
        adjacent_ge = [r.split()[0] for r in adj_roles[:2] if len(r.split()[0]) >= 3] or (verified[:2] if verified else ["Coordinator"])
        remote_int = role_tokens[:2]
        is_it = any(s.lower() in ("python", "sql", "javascript", "typescript", "docker", "aws", "qa") for s in verified)
        jobs_ge_cid = 6 if is_it else None
        djinni_kw = role_tokens[0] if (is_it and role_tokens) else None
        dou_cat = None
        justjoin_cat = None
        domain_kw = [t.lower() for t in role_tokens] + [s.lower() for s in verified[:6]]
        adjacent_kw = [r.lower() for r in adj_roles] + [s.lower() for s in verified[:8]]

    # Prioritize AI-extracted English and Georgian precision search queries ahead of fallback templates
    ai_queries_ka = [str(q).strip() for q in (skills.get("search_queries_ka") or []) if str(q).strip()]
    ai_queries_en = [str(q).strip() for q in (skills.get("search_queries_en") or []) if str(q).strip()]
    ai_negative_kw = [str(q).strip() for q in (skills.get("negative_keywords") or []) if str(q).strip()]

    if ai_queries_ka:
        primary_ge = list(dict.fromkeys(ai_queries_ka + primary_ge))
        for aq in ai_queries_ka:
            for tok in aq.lower().split():
                if len(tok) >= 3 and tok not in domain_kw:
                    domain_kw.append(tok)
    if ai_queries_en:
        remote_int = list(dict.fromkeys(ai_queries_en + remote_int))
        for aq in ai_queries_en:
            for tok in aq.lower().split():
                if len(tok) >= 3 and tok not in domain_kw:
                    domain_kw.append(tok)

    # Dual-track academic industry & crossover query enrichment (e.g., Sales + Medical/Rehab university -> Medical Rep + Rehab Intern)
    academic_industry = normalize_domain_key(str(skills.get("academic_industry") or ""))
    if academic_industry and academic_industry not in ("general_professional", target_industry):
        ac_tmpl = _DOMAIN_QUERY_TEMPLATES.get(academic_industry)
        if ac_tmpl:
            for q in (ac_tmpl.get("primary_ge") or [])[:2]:
                if q not in adjacent_ge:
                    adjacent_ge.append(q)
            for kw in (ac_tmpl.get("domain_kw") or [])[:6]:
                if kw not in adjacent_kw:
                    adjacent_kw.append(kw)
        if {target_industry, academic_industry} >= {"sales_bd", "healthcare_hospital"} or {target_industry, academic_industry} >= {"sales_bd", "pharmacy_biotech"}:
            for xq in ("სამედიცინო წარმომადგენელი", "Medical Representative"):
                if xq not in adjacent_ge:
                    adjacent_ge.insert(0, xq)

    # Enrich adjacent keywords cleanly with candidate's actual adjacent roles + verified transferable tools
    for ar in adj_roles:
        for tok in ar.lower().split():
            if len(tok) >= 4 and tok not in adjacent_kw and tok not in ("junior", "associate", "specialist"):
                adjacent_kw.append(tok)

    edu_entries = skills.get("education") or []
    courses_certs = skills.get("courses_and_certifications") or []
    eligible_internships = bool(
        exp_years <= 2.5 and (skills.get("eligible_internships", True) or edu_entries or courses_certs or raw_exp is None)
    )
    for e in edu_entries:
        if isinstance(e, dict):
            raw_mods = list(e.get("modules") or e.get("coursework") or e.get("relevant_subjects") or [])[:8]
            edu_text = " ".join(
                str(x or "").strip()
                for x in (
                    e.get("degree"),
                    e.get("faculty"),
                    e.get("field_of_study"),
                    e.get("thesis_topic"),
                    " ".join(str(m) for m in raw_mods),
                )
            )
            for tok in edu_text.lower().replace(",", " ").replace("/", " ").split():
                if len(tok) >= 4 and tok not in ("bachelor", "master", "degree", "university", "faculty", "science", "arts", "ფაკულტეტი", "უნივერსიტეტი"):
                    if tok not in domain_kw:
                        domain_kw.append(tok)
                    if tok not in adjacent_kw and len(adjacent_kw) < 24:
                        adjacent_kw.append(tok)

    internship_queries = ["სტაჟიორი", "დამწყები", "Junior", "Trainee"]
    if primary_ge:
        internship_queries.append(primary_ge[0])
    if eligible_internships and primary_ge:
        internship_queries.append(f"{primary_ge[0]} სტაჟიორი")

    # Jobs.ge: always include the newest industry category feed (cid=...) + localized queries + internship feed
    cid_suffix = f"&cid={jobs_ge_cid}" if jobs_ge_cid else ""
    jobs_ge_urls: List[str] = []
    if jobs_ge_cid:
        jobs_ge_urls.append(f"https://jobs.ge/ge/?page=1&cid={jobs_ge_cid}")
    for idx, q in enumerate(primary_ge[:3] + adjacent_ge[:1]):
        enc = quote_plus(q)
        cat_part = cid_suffix if idx < len(primary_ge[:3]) else ""
        u = f"https://jobs.ge/ge/?page=1&q={enc}{cat_part}"
        if u not in jobs_ge_urls:
            jobs_ge_urls.append(u)
    if eligible_internships:
        intern_url = f"https://jobs.ge/ge/?page=1&q={quote_plus('სტაჟირება')}{cid_suffix}"
        if intern_url not in jobs_ge_urls:
            jobs_ge_urls.append(intern_url)

    hr_ge_urls = [
        f"https://www.hr.ge/search-posting?q={quote_plus(q)}"
        for q in dict.fromkeys(primary_ge[:2] + adjacent_ge[:1])
    ]
    if cap_exp <= 1.2:
        hh_exp_filters = ["&experience=noExperience", "&experience=between1And3"]
    elif cap_exp <= 3.0:
        hh_exp_filters = ["&experience=between1And3"]
    elif cap_exp <= 6.0:
        hh_exp_filters = ["&experience=between3And6"]
    else:
        hh_exp_filters = [""]
    headhunter_urls = [
        f"https://headhunter.ge/search/vacancy?text={quote_plus(q)}&area=28&order_by=publication_time{exp_f}"
        for q in list(dict.fromkeys(primary_ge[:2] + adjacent_ge[:1]))[:2]
        for exp_f in hh_exp_filters
    ]

    # Adapt exp_years filter on Djinni to candidate's actual experience band
    djinni_url = None
    djinni_exp_url = None
    if djinni_kw:
        if djinni_kw.startswith("kw:"):
            djinni_url = f"https://djinni.co/jobs/?all_keywords={quote_plus(djinni_kw[3:])}&employment=remote"
        else:
            djinni_url = f"https://djinni.co/jobs/?primary_keyword={quote_plus(djinni_kw)}&employment=remote"
        if cap_exp <= 1.2:
            exp_param = "&exp_years=0-1"
        elif cap_exp <= 2.5:
            exp_param = "&exp_years=1"
        elif cap_exp <= 5.5:
            exp_param = "&exp_years=3"
        else:
            exp_param = "&exp_years=5"
        djinni_exp_url = f"{djinni_url}{exp_param}"

    dou_url = f"https://jobs.dou.ua/vacancies/?category={quote_plus(dou_cat)}&remote" if dou_cat else None
    jj_exp = "junior" if cap_exp <= 1.5 else ("junior,mid" if cap_exp <= 3.5 else "mid,senior")
    justjoin_url = (
        f"https://justjoin.it/job-offers/all-locations/{justjoin_cat}?workplace=remote&experience-level={jj_exp}"
        if justjoin_cat
        else None
    )

    hr_gov_queries = list(dict.fromkeys(
        (primary_ge[:2] + ["IT", "ანალიტიკ"]) if is_it else (primary_ge[:2] + adjacent_ge[:1])
    ))

    linkedin_boolean_queries, linkedin_urls = build_linkedin_boolean_searches(
        primary_role=primary_role,
        target_industry=target_industry,
        ai_queries_en=ai_queries_en,
        remote_int=remote_int,
        ai_negative_kw=ai_negative_kw,
        cap_exp=cap_exp,
    )
    xray_queries = build_xray_search_queries(
        primary_role=primary_role,
        ai_queries_en=ai_queries_en,
        remote_int=remote_int,
        ai_negative_kw=ai_negative_kw,
        cap_exp=cap_exp,
    )

    pkg = SearchQueryPackage(
        target_role=primary_role,
        detected_industry=detected_ind,
        primary_queries_ge=primary_ge,
        adjacent_queries_ge=adjacent_ge,
        internship_queries=internship_queries,
        remote_keywords_int=remote_int,
        jobs_ge_urls=jobs_ge_urls,
        hr_ge_urls=hr_ge_urls,
        headhunter_urls=headhunter_urls,
        hr_gov_queries=hr_gov_queries,
        djinni_url=djinni_url,
        dou_url=dou_url,
        justjoin_url=justjoin_url,
        linkedin_urls=linkedin_urls,
        linkedin_boolean_queries=linkedin_boolean_queries,
        xray_queries=xray_queries,
        domain_keywords=domain_kw,
        adjacent_keywords=adjacent_kw,
        search_queries_en=ai_queries_en or remote_int,
        search_queries_ka=ai_queries_ka or primary_ge,
        negative_keywords=ai_negative_kw,
    )
    res = pkg.model_dump()
    res["djinni_exp_url"] = djinni_exp_url
    res["search_terms"] = list(dict.fromkeys(primary_ge + adjacent_ge))
    res["hr_ge_url"] = hr_ge_urls[0] if hr_ge_urls else "https://www.hr.ge/search-posting?q="
    res["headhunter_url"] = headhunter_urls[0] if headhunter_urls else None
    return res
