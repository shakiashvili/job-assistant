import os
import ipaddress
import logging
import socket
import urllib.parse
import urllib.request
import httpx
from pathlib import Path
from typing import List, Optional, Dict, Any
from ..config import TEST_FORMS_DIR
from ..db.document_repository import record_candidate_document, resolve_user_id_by_email
from ..db.profile_repository import ground_truth_store
from ..services.gemini_service import gemini_service
from ..services.portal_detector import detect_portal_from_html, detect_portal_from_url
from ..services.company_validator import company_validator
from ..services.cv_generator_service import cv_generator_service
from ..services.matcher_service import skills_match_token
from ..services.salary_service import salary_service
from ..services.scrapers.base_scraper import evaluate_remote_and_language_gate
from ..db.models import (
    JobAuditResponse, JobDetails, ScoreBreakdown, Blocker, GapItem, TailoredCVResult
)

logger = logging.getLogger(__name__)


def _resolve_host_ips(host: str) -> List[str]:
    """Resolves a hostname to IP strings; isolated for deterministic offline testing."""
    addr_info = socket.getaddrinfo(host, None)
    return [item[4][0].split("%")[0] for item in addr_info]


def resolve_and_validate_external_url(
    url: str,
    require_dns: bool = False,
    resolver: Optional[Any] = None,
) -> tuple[str, Optional[str], Optional[str]]:
    """
    Validates that a user-supplied URL does not target loopback, RFC1918 private networks,
    link-local cloud metadata endpoints (169.254.169.254), or arbitrary local files (SSRF protection).
    Returns `(clean_url, pinned_public_ip, original_hostname)` so outbound HTTP callers can pin to the
    exact validated IP and prevent DNS rebinding TOCTOU attacks.
    """
    clean = (url or "").strip()
    if not clean:
        return clean, None, None
    if clean.startswith("file://"):
        if os.getenv("PYTEST_CURRENT_TEST"):
            try:
                parsed_file = urllib.parse.urlparse(clean)
                local_path = Path(urllib.request.url2pathname(parsed_file.path)).resolve()
                if local_path.is_relative_to(TEST_FORMS_DIR.resolve()):
                    return clean, None, None
            except (OSError, ValueError) as file_err:
                logger.debug("Blocked invalid test file:// URL '%s': %s", clean, file_err)
        raise ValueError("SSRF Protection: arbitrary file:// URLs are forbidden.")

    parsed = urllib.parse.urlparse(clean)
    if parsed.scheme not in ("http", "https"):
        raise ValueError(f"SSRF Protection: unsupported URL scheme '{parsed.scheme}'. Only http/https allowed.")
    if parsed.username or parsed.password:
        raise ValueError("SSRF Protection: URLs containing embedded credentials are forbidden.")

    host = (parsed.hostname or "").strip().lower()
    if not host:
        raise ValueError("SSRF Protection: URL is missing a valid hostname.")

    blocked_hosts = {
        "localhost",
        "127.0.0.1",
        "0.0.0.0",
        "::1",
        "169.254.169.254",
        "metadata.google.internal",
        "metadata",
    }
    if host in blocked_hosts or host.endswith((".local", ".internal", ".localhost")):
        raise ValueError(f"SSRF Protection: internal or loopback host '{host}' is forbidden.")

    def _check_ip_public(ip_str: str) -> str:
        ip_obj = ipaddress.ip_address(ip_str)
        # Unmap IPv4-mapped IPv6 addresses (e.g., ::ffff:127.0.0.1)
        if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped:
            ip_obj = ip_obj.ipv4_mapped
        if (
            ip_obj.is_loopback
            or ip_obj.is_private
            or ip_obj.is_link_local
            or ip_obj.is_multicast
            or ip_obj.is_reserved
            or ip_obj.is_unspecified
        ):
            raise ValueError(f"SSRF Protection: non-public IP address '{ip_str}' is forbidden.")
        return str(ip_obj)

    pinned_ip: Optional[str] = None
    try:
        pinned_ip = _check_ip_public(host)
    except ValueError as ve:
        if "SSRF Protection" in str(ve):
            raise
        # Hostname rather than literal IP: resolve via DNS once and inspect every returned IP
        resolve_fn = resolver or _resolve_host_ips
        try:
            resolved_ips = list(resolve_fn(host))
            validated_ips: List[str] = []
            for resolved_ip in resolved_ips:
                validated_ips.append(_check_ip_public(resolved_ip))
            if validated_ips:
                pinned_ip = validated_ips[0]
            elif require_dns:
                raise ValueError("SSRF Protection: Target hostname resolved to no public IP addresses.")
        except ValueError as dns_ve:
            if "SSRF Protection" in str(dns_ve):
                raise
        except socket.gaierror:
            if require_dns:
                raise ValueError("SSRF Protection: Target hostname could not be resolved safely.")

    return clean, pinned_ip, host


def validate_safe_external_url(
    url: str,
    require_dns: bool = False,
    resolver: Optional[Any] = None,
) -> str:
    """Validates an external URL against SSRF and returns the cleaned URL."""
    clean, _, _ = resolve_and_validate_external_url(url, require_dns=require_dns, resolver=resolver)
    return clean


def _build_pinned_request_target(url: str, pinned_ip: Optional[str], original_host: Optional[str]) -> tuple[str, Dict[str, str], Dict[str, Any]]:
    """Rewrites the outbound request URL to connect directly to the DNS-validated IP with Host + TLS SNI preserved."""
    if not pinned_ip or not original_host:
        return url, {}, {}
    parsed = urllib.parse.urlparse(url)
    ip_host = f"[{pinned_ip}]" if ":" in pinned_ip else pinned_ip
    port = parsed.port
    default_port = 443 if parsed.scheme == "https" else 80
    netloc = f"{ip_host}:{port}" if port and port != default_port else ip_host
    pinned_url = urllib.parse.urlunparse((
        parsed.scheme,
        netloc,
        parsed.path or "/",
        parsed.params,
        parsed.query,
        "",
    ))
    host_header = f"{original_host}:{port}" if port and port != default_port else original_host
    req_headers = {"Host": host_header}
    extensions: Dict[str, Any] = {}
    if parsed.scheme == "https":
        extensions["sni_hostname"] = original_host.encode("ascii", errors="ignore")
    return pinned_url, req_headers, extensions


class AuditService:
    async def fetch_url_content(self, url: str) -> str:
        """
        SSRF-hardened job page fetcher:
        1. Validates URL against SSRF blocklist (loopback, RFC1918 private IPs, cloud metadata, file://).
        2. Resolves DNS once per hop and pins outbound httpx connections to the validated public IP (with Host & TLS SNI) to prevent DNS rebinding.
        """
        resolve_and_validate_external_url(url, require_dns=True)
        html_text = ""
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
            ),
            "Accept-Language": "en-US,en;q=0.9,ka;q=0.8",
        }
        try:
            current_url = url
            async with httpx.AsyncClient(timeout=10.0, follow_redirects=False, headers=headers) as client:
                resp = None
                for _ in range(5):
                    clean_hop, pinned_ip, orig_host = resolve_and_validate_external_url(current_url, require_dns=True)
                    target_url, hop_headers, hop_ext = _build_pinned_request_target(clean_hop, pinned_ip, orig_host)
                    req = client.build_request("GET", target_url, headers=hop_headers, extensions=hop_ext)
                    resp = await client.send(req)
                    if resp.status_code in (301, 302, 303, 307, 308):
                        redirect_target = resp.headers.get("location", "")
                        if not redirect_target:
                            break
                        current_url = urllib.parse.urljoin(clean_hop, redirect_target)
                        continue
                    break
                if resp is not None and resp.status_code == 200:
                    html_text = resp.text
        except ValueError:
            raise
        except Exception as e:
            logger.debug(f"Fast httpx fetch note for {url}: {e}")

        return html_text

    async def audit_job(
        self,
        raw_text: Optional[str] = None,
        job_url: Optional[str] = None,
        job_title_hint: Optional[str] = None,
        company_hint: Optional[str] = None,
        variant: str = "qa_automation",
        cv_language: str = "en",
        skills_md_override: Optional[str] = None,
        owner_email: Optional[str] = None,
        user_id: Optional[int] = None,
    ) -> JobAuditResponse:
        """
        Audits job description against the user's CandidateProfile + skills.md across any industry,
        enforces SSRF protection on job_url, validates company reviews, computes transparent match scores,
        and generates a tailored per-vacancy PDF/DOCX CV in English ('en') or Georgian ('ka').
        """
        is_fetchable_url = bool(job_url and ("://" in job_url or not raw_text))
        if is_fetchable_url and job_url:
            validate_safe_external_url(job_url, require_dns=not bool(raw_text))

        ground_truth = ground_truth_store.get_data(owner_email=owner_email, user_id=user_id)
        candidate = ground_truth.get("candidate", {})
        skills_md = (
            skills_md_override
            or ground_truth.get("skills_md_raw")
            or ground_truth_store.get_skills_md(owner_email=owner_email, user_id=user_id)
        )

        md_skills = ground_truth_store.extract_skills_from_md(skills_md) if skills_md else []
        candidate_skills = ground_truth.get("skills", {})
        all_candidate_skills_list = list(dict.fromkeys(
            md_skills + candidate_skills.get("core", []) + candidate_skills.get("secondary", [])
        ))
        all_candidate_skills = set(s.lower() for s in all_candidate_skills_list)
        skills_md_lower = (skills_md or "").lower()

        extracted_text = raw_text or ""
        inferred_portal = detect_portal_from_url(job_url or "")
        url_fetched = False

        if is_fetchable_url and job_url:
            try:
                html_content = await self.fetch_url_content(job_url)
                url_fetched = bool(html_content)
                p_type, meta = detect_portal_from_html(html_content, job_url)
                if not extracted_text:
                    extracted_text = meta["description_text"]
                if p_type != "generic":
                    inferred_portal = p_type
            except ValueError:
                raise
            except Exception as e:
                logger.warning(f"Could not fetch url {job_url}: {e}")
                if not extracted_text:
                    extracted_text = f"Job listing at {job_url}"

        raw_details = gemini_service.extract_job_details(extracted_text, portal=inferred_portal)
        details = JobDetails(**raw_details)

        # Backfill missing/unknown title, company, or portal from request hints or stored JobPosting DB row
        db_title = ""
        db_company = ""
        db_portal = ""
        if job_url and job_url.strip():
            try:
                from sqlmodel import Session, select
                from ..db.database import engine
                from ..db.models import JobPosting

                with Session(engine) as session:
                    matched_job = session.exec(
                        select(JobPosting).where(JobPosting.url == job_url.strip())
                    ).first()
                    if matched_job:
                        db_title = (matched_job.title or "").strip()
                        db_company = (matched_job.company or "").strip()
                        db_portal = (matched_job.portal or "").strip()
            except Exception as db_lookup_err:
                logger.debug("Optional JobPosting lookup skipped for %s: %s", job_url, db_lookup_err)

        bad_titles = {"", "unknown", "unknown title", "specialist", "job posting"}
        bad_companies = {"", "unknown", "unknown company", "hiring company", "your organization"}
        resolved_title_hint = (job_title_hint or "").strip() or db_title
        resolved_company_hint = (company_hint or "").strip() or db_company
        if resolved_title_hint and (details.title or "").strip().lower() in bad_titles:
            details.title = resolved_title_hint
        if resolved_company_hint and (details.company or "").strip().lower() in bad_companies:
            details.company = resolved_company_hint
        if db_portal and (details.portal or "").strip().lower() in ("", "generic"):
            details.portal = db_portal

        # Market & Strict Explicit Salary Extraction (never fabricates unstated salary amounts)
        market = "GE" if details.portal in ("jobs.ge", "hr.ge", "headhunter.ge") else (
            "UA_REMOTE" if details.portal == "dou.ua" else "INT_REMOTE"
        )
        details.market = market
        sal_info = salary_service.extract_vacancy_salary(
            title=details.title,
            description=extracted_text,
        )
        details.salary_min = sal_info["min_salary"]
        details.salary_max = sal_info["max_salary"]
        details.salary_currency = sal_info["currency"]
        details.salary_estimated_by_ai = False
        if sal_info["min_salary"] and sal_info["max_salary"]:
            details.salary_range = f"{sal_info['min_salary']:g} – {sal_info['max_salary']:g} {sal_info['currency']}/mo (Extracted from Job)"
        elif sal_info.get("is_unpaid"):
            details.salary_range = "Unpaid Internship / No Compensation"
        else:
            details.salary_range = "Salary not specified"

        # 1. Skills Match & Gaps Analysis
        req_skills = details.required_skills or []
        nice_skills = details.nice_to_have_skills or []
        matched = []
        missing = []
        gaps: List[GapItem] = []

        is_ka = cv_language == "ka"

        for req in req_skills:
            if skills_match_token(req, all_candidate_skills, skills_md_lower):
                matched.append(req)
            else:
                missing.append(req)
                gaps.append(GapItem(
                    skill_or_area=req,
                    severity="high",
                    gap_description=(
                        f"ვაკანსია მოითხოვს '{req}' უნარს, რომელიც პირდაპირ არ ჩანს თქვენს skills.md ფაილში."
                        if is_ka else
                        f"Vacancy lists '{req}' as a core requirement, which is not explicitly listed in your current skills.md."
                    ),
                    bridge_strategy=(
                        f"რეზიუმეში (CV) ხაზი გაუსვით მომიჯნავე პრაქტიკულ გამოცდილებას და სწრაფი ათვისების უნარს {req} მიმართულებით."
                        if is_ka else
                        f"Emphasize transferable hands-on experience and fast onboarding with {req} in the tailored summary."
                    )
                ))

        matched_nice_count = 0
        for nice in nice_skills:
            if skills_match_token(nice, all_candidate_skills, skills_md_lower):
                matched_nice_count += 1
                if nice not in matched:
                    matched.append(nice)
            else:
                gaps.append(GapItem(
                    skill_or_area=nice,
                    severity="low",
                    gap_description=f"Preferred skill '{nice}' is not currently listed in skills.md.",
                    bridge_strategy=f"Mention adjacent domain familiarity with {nice} during the interview."
                ))

        req_matched_count = len(req_skills) - len(missing)
        skills_score = int(round((req_matched_count / max(len(req_skills), 1)) * 100)) if req_skills else 80
        skills_score = min(100, max(0, skills_score))

        # 2. Experience Match (read real experience from uploaded CandidateProfile; never fabricate 1.5 yrs)
        prof_record = ground_truth_store.get_profile_record(owner_email=owner_email, user_id=user_id)
        raw_exp_years = getattr(prof_record, "experience_years", None)
        required_exp = details.experience_years_required or 0
        if raw_exp_years is None:
            exp_score = 100 if required_exp <= 0 else 55
        else:
            candidate_exp_years = float(raw_exp_years)
            req_eff = required_exp or 1
            if candidate_exp_years >= req_eff:
                exp_score = 100
            else:
                diff = req_eff - candidate_exp_years
                exp_score = max(35, int(round(100 - (diff * 20))))

        # 3. Transparent ATS & Recruiter Match Scores (no arbitrary +24 / +20 inflation constants)
        nice_bonus = int(round((matched_nice_count / max(len(nice_skills), 1)) * 15)) if nice_skills else 10
        ats_score = min(100, max(35, int(round(skills_score * 0.85 + nice_bonus))))
        recruiter_score = min(100, max(35, int(round((skills_score * 0.60) + (exp_score * 0.40)))))

        # 4. Company Validation (3+ Reviews Gate)
        comp_validation = company_validator.validate_company(details.company, extracted_text)
        blockers: List[Blocker] = []

        if not comp_validation.passed_gate:
            blockers.append(Blocker(
                category="company_reviews",
                severity="critical",
                description=f"Company '{details.company}' failed the 3+ reviews validation gate ({comp_validation.review_count} reviews found).",
                candidate_status="Policy requires 3+ verified employee reviews on job portals before applying."
            ))

        # 5. Work Authorization & Remote B2B Compatibility
        visa_score = 100
        visa_text = (details.visa_requirements or "").lower()
        if "us citizen" in visa_text or "citizenship required" in visa_text or "citizenship mandatory" in visa_text:
            visa_score = 10
            blockers.append(Blocker(
                category="visa",
                severity="critical",
                description="Position mandates US Citizenship / Clearances.",
                candidate_status="Candidate operates from Georgia / Remote B2B Contractor."
            ))
        elif "security clearance" in visa_text:
            visa_score = 10
            blockers.append(Blocker(
                category="clearance",
                severity="critical",
                description="Active government security clearance required.",
                candidate_status="No government security clearance held."
            ))

        lang_score = 100
        _, gate_status, gate_reason, detected_langs = evaluate_remote_and_language_gate(
            title=details.title,
            description=extracted_text,
            location_text=details.location or "Remote",
            portal=details.portal,
        )
        if gate_status == "FILTERED_OUT":
            lang_score = 0
            blockers.append(Blocker(
                category="language",
                severity="critical",
                description=f"Filtered Out ({gate_reason}): Vacancy requires local Slavic/Polish fluency or non-remote attendance.",
                candidate_status="Strict English Remote filter active for international portals."
            ))

        overall_score = int(round(
            (skills_score * 0.45) +
            (ats_score * 0.25) +
            (recruiter_score * 0.25) +
            (visa_score * 0.05)
        ))
        if any(b.severity == "critical" for b in blockers):
            overall_score = min(overall_score, 45)

        # 6. Craft Human-Tone Narratives & Generate Per-Vacancy PDF CV (Single Source of Truth)
        from .cv_pivot_adapter import adapt_cv_for_vacancy, detect_vacancy_target_domain, resolve_auto_cv_language
        from .groundedness_guard import check_language_purity

        resolved_uid = user_id if user_id is not None else resolve_user_id_by_email(owner_email)
        cand_ind = str((ground_truth.get("_parsed_skills") or {}).get("target_industry") or "general_professional")
        resolved_cv_lang, resolved_ltr_lang = resolve_auto_cv_language(
            requested_language=cv_language,
            job_title=details.title,
            description=extracted_text,
            portal=details.portal,
            company=details.company,
            candidate_industry=cand_ind,
        )
        vacancy_domain = detect_vacancy_target_domain(
            job_title=details.title,
            description=extracted_text,
            portal=details.portal,
            company=details.company,
            fallback_industry=details.industry or "general_professional",
        )
        core_skills = list((ground_truth.get("skills") or {}).get("core") or [])
        pre_pivot = adapt_cv_for_vacancy(
            job_title=details.title,
            company=details.company,
            portal=details.portal,
            description=extracted_text,
            candidate_industry=cand_ind,
            candidate_headline=str(candidate.get("headline") or ""),
            core_skills=core_skills,
            work_history=list(ground_truth.get("work_history") or []),
            education=list(ground_truth.get("education") or []),
            required_skills=list(details.required_skills or []),
            cv_language=resolved_cv_lang,
            cv_style="tailored",
        )
        ssot_work_history = list(pre_pivot["adapted_work_history"])
        ssot_skills = list(pre_pivot["adapted_skills"])
        ssot_education = list(ground_truth.get("education") or [])
        ssot_cv_payload = {
            "headline": pre_pivot["adapted_headline"],
            "target_domain": vacancy_domain,
            "education_first": bool(pre_pivot["education_first"]),
            "skills": ssot_skills[:14],
            "work_history": [
                {
                    "company": str(w.get("company") or ""),
                    "role": str(w.get("role") or ""),
                    "highlights": list(w.get("highlights") or [])[:2],
                }
                for w in ssot_work_history
                if isinstance(w, dict)
            ],
            "education": ssot_education[:2],
        }

        audit_job_dict = details.model_dump()
        audit_job_dict["industry"] = vacancy_domain
        audit_job_dict["description"] = extracted_text[:4200]
        audit_job_dict["work_history"] = ssot_work_history
        audit_job_dict["education"] = ssot_education

        from .georgian_utils import resolve_candidate_name_for_lang

        resolved_cand_name = resolve_candidate_name_for_lang(
            candidate,
            resolved_ltr_lang,
            ground_truth.get("profile_ka") if isinstance(ground_truth.get("profile_ka"), dict) else None,
        )

        narratives = gemini_service.craft_human_tone_narratives(
            job_details=audit_job_dict,
            skills_md=skills_md,
            matched_skills=ssot_skills[:6] if pre_pivot["is_domain_pivot"] else matched,
            missing_skills=missing,
            cv_language=resolved_cv_lang,
            letter_language=resolved_ltr_lang,
            candidate_name=resolved_cand_name,
            user_id=resolved_uid,
            adapted_cv_json=ssot_cv_payload,
        )

        cv_result_dict = cv_generator_service.generate_vacancy_cv(
            job_title=details.title,
            company=details.company,
            portal=details.portal,
            matched_skills=matched,
            missing_skills=missing,
            human_summary=narratives["human_tone_summary"],
            motivation_statement=narratives["motivation_statement"],
            dou_motivational_letter=narratives["dou_motivational_letter"],
            cover_letter=narratives.get("cover_letter", ""),
            tailored_bullets=narratives.get("tailored_bullets") or None,
            skills_md_override=skills_md,
            cv_language=resolved_cv_lang,
            required_skills=list(details.required_skills or []),
            owner_email=owner_email,
            user_id=resolved_uid,
            job_description=extracted_text,
            headline_suggestion=str(narratives.get("headline_suggestion") or ""),
            precomputed_pivot=pre_pivot,
            summary_from_llm=(narratives.get("cv_generation_mode") == "llm" or narratives.get("generation_mode") == "llm"),
        )
        work_comps_allowed = [
            str(w.get("company") or "")
            for w in ((cv_result_dict.get("cv_sections") or {}).get("work_history") or [])
            if isinstance(w, dict)
        ]
        cv_result_dict["generation_mode"] = str(narratives.get("generation_mode") or "deterministic_fallback")
        cv_result_dict["fallback_reason"] = narratives.get("fallback_reason")
        cv_result_dict["language_purity_warnings"] = check_language_purity(
            f"{cv_result_dict.get('applicant_summary', '')}\n{cv_result_dict.get('cover_letter', '')}\n{cv_result_dict.get('dou_motivational_letter', '')}",
            target_language=resolved_cv_lang,
            allowed_latin_terms=work_comps_allowed + [details.company, candidate.get("full_name", "")],
        )
        tailored_cv = TailoredCVResult(**cv_result_dict)
        if details.salary_range:
            tailored_cv.expected_salary = details.salary_range

        if resolved_uid is not None and tailored_cv.pdf_filename:
            record_candidate_document(
                user_id=resolved_uid,
                filename=tailored_cv.pdf_filename,
                file_path=Path(cv_result_dict["pdf_path"]),
                doc_type="generated_audit_cv",
                target_company=details.company,
                target_role=details.title,
            )

        recommended_variant = variant
        lang_label = "Georgian (ქართული)" if resolved_cv_lang == "ka" else "English"
        notes = (
            f"Generated {lang_label} Human-Tone PDF ({tailored_cv.pdf_filename}) tailored for {details.company} ({vacancy_domain}). "
            f"Company validation: {comp_validation.review_count} reviews ({comp_validation.rating}★, {comp_validation.verification_status})."
        )

        taxonomy = ground_truth.get("parsed_skills_taxonomy") or {}
        provenance: Dict[str, str] = {
            "url_fetched": "VERIFIED" if url_fetched else "RAW_TEXT",
            "ai_assisted": "GEMINI_LIVE" if gemini_service.is_available else "DETERMINISTIC_ENGINE",
            "profile_user_uploaded": "VERIFIED" if taxonomy.get("user_uploaded", False) else "SEED_PROFILE",
            "company_verification_status": str(comp_validation.verification_status),
            "salary_source": "EXTRACTED_FROM_TEXT" if sal_info.get("min_salary") else "UNAVAILABLE",
        }

        return JobAuditResponse(
            job_details=details,
            match_score=overall_score,
            score_breakdown=ScoreBreakdown(
                skills_match=skills_score,
                ats_match=ats_score,
                recruiter_match=recruiter_score,
                experience_match=exp_score,
                visa_match=visa_score,
                language_match=lang_score
            ),
            matched_skills=matched,
            missing_skills=missing,
            gaps=gaps,
            company_validation=comp_validation,
            tailored_cv=tailored_cv,
            blockers=blockers,
            recommended_variant=recommended_variant,
            recommendation_notes=notes,
            data_provenance=provenance,
        )


audit_service = AuditService()
