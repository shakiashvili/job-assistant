"""Comprehensive regression & feature tests for the 4-Pillar Principal Audit & Upgrade."""

import io
import uuid
import zipfile
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from app.db.database import init_db
from app.main import app
from app.services.audit_service import _build_pinned_request_target, resolve_and_validate_external_url
from app.services.cv_formatting_utils import normalize_contact_href
from app.services.cv_generator_service import cv_generator_service
from app.services.cv_parser_service import MAX_DOCX_ZIP_ENTRIES, validate_docx_archive_bytes
from app.services.cv_pivot_adapter import adapt_cv_for_vacancy, detect_vacancy_target_domain
from app.services.domain_taxonomy import DOMAIN_DETECTION_RULES, DOMAIN_PROFILE_CATALOG, QA_TECH_NOISE_SKILLS
from app.services.gemini_service import GeminiService
from app.services.groundedness_guard import check_groundedness, validate_generated_narrative
from app.services.matcher_service import matcher_service
from app.services.plan_service import _build_dynamic_skill_roadmap
from app.services.profile_intelligence_service import compute_profile_intelligence
from app.services.scrapers.query_builder import build_search_queries

client = TestClient(app)


def _register_and_auth(prefix: str) -> tuple[str, dict[str, str], TestClient]:
    init_db()
    c = TestClient(app)
    email = f"{prefix}_{uuid.uuid4().hex[:8]}@example.ge"
    res = c.post(
        "/api/auth/register",
        json={"email": email, "password": "StrongPassword123!", "full_name": "Ana Kiknadze"},
    )
    assert res.status_code == 201
    token = res.json()["access_token"]
    return email, {"Authorization": f"Bearer {token}"}, c


# ---------------------------------------------------------------------------
# Pillar 1: CV Studio & Cover Letter Pipeline
# ---------------------------------------------------------------------------

def test_pillar1_partial_llm_preservation_and_skip_letters_flag(monkeypatch):
    # Mock the provider availability boundary without constructing a real SDK client.
    svc = GeminiService(api_key="", openrouter_api_key="")
    svc._client = object()
    monkeypatch.setattr(svc, "_run_guarded_cv_tailor", lambda *a, **kw: {
        "headline_suggestion": "Junior Financial Analyst — Economics & IFRS",
        "human_tone_summary": "Economics graduate skilled in IFRS financial analysis and Excel modeling.",
        "tailored_bullets": {},
        "ats_alignment_note": "Strong IFRS alignment.",
    })
    monkeypatch.setattr(svc, "_run_guarded_letter_craft", lambda *a, **kw: None)

    # 1. Partial LLM: CV succeeds, letter fails -> preserve CV LLM summary & headline, fallback only letter
    out = svc.craft_human_tone_narratives(
        job_details={"title": "Junior Financial Analyst", "company": "TBC Bank", "industry": "finance_accounting"},
        skills_md="IFRS, Excel, Financial Analysis",
        matched_skills=["IFRS", "Excel"],
        missing_skills=[],
        cv_language="en",
        candidate_name="Ana Kiknadze",
        include_letters=True,
    )
    assert out["generation_mode"] == "partial_llm"
    assert out["cv_generation_mode"] == "llm"
    assert out["letter_generation_mode"] == "deterministic_fallback"
    assert out["headline_suggestion"] == "Junior Financial Analyst — Economics & IFRS"
    assert "IFRS financial analysis" in out["human_tone_summary"]
    assert len(out["cover_letter"]) >= 80

    # 2. include_letters=False skips letter generation completely
    letter_called = MagicMock()
    monkeypatch.setattr(svc, "_run_guarded_letter_craft", letter_called)
    out_no_letters = svc.craft_human_tone_narratives(
        job_details={"title": "Junior Financial Analyst", "company": "TBC Bank", "industry": "finance_accounting"},
        skills_md="IFRS, Excel",
        matched_skills=["IFRS", "Excel"],
        missing_skills=[],
        cv_language="en",
        candidate_name="Ana Kiknadze",
        include_letters=False,
    )
    letter_called.assert_not_called()
    assert out_no_letters["cover_letter"] == ""
    assert out_no_letters["dou_motivational_letter"] == ""


def test_pillar1_export_cover_letter_docx_and_pdf_endpoint():
    _, headers, c = _register_and_auth("letter_export")
    for fmt in ("docx", "pdf"):
        res = c.post(
            "/api/resumes/export-letter",
            headers=headers,
            json={
                "letter_text": "Dear Hiring Team,\n\nI am writing to apply for the Junior Analyst position at TBC Bank.\n\nBest regards,\nAna Kiknadze",
                "format": fmt,
                "letter_type": "cover_letter",
                "target_role": "Junior Analyst",
                "target_company": "TBC Bank",
                "cv_language": "en",
            },
        )
        assert res.status_code == 200
        body = res.json()
        assert body["filename"].endswith(f".{fmt}")
        assert body["url"].startswith("/api/resumes/generated/")
        dl = c.get(body["url"], headers=headers)
        assert dl.status_code == 200
        assert len(dl.content) > 200


def test_pillar1_localize_cv_skips_already_georgian_and_preserves_education_modules():
    svc = GeminiService(api_key="", openrouter_api_key="")
    res = svc.localize_cv_to_georgian(
        headline="ეკონომიკის ანალიტიკოსი",
        skills=["ეკონომიკა", "სტატისტიკა", "Excel"],
        work_history=[{"role": "სტაჟიორი", "company": "თიბისი ბანკი", "highlights": ["მოვამზადე ფინანსური ანგარიშგება."]}],
        education=[{
            "degree": "ეკონომიკის მაგისტრი",
            "institution": "თბილისის სახელმწიფო უნივერსიტეტი",
            "faculty": "ეკონომიკისა და ბიზნესის ფაკულტეტი",
            "field_of_study": "ეკონომიკა",
            "modules": ["ეკონომეტრიკა", "მაკროეკონომიკა"],
        }],
        projects=[{"title": "ბიუჯეტის კვლევა", "highlights": ["შევადარე მაკროეკონომიკური ინდიკატორები."]}],
        certifications=["IFRS საბაზისო სერტიფიკატი"],
    )
    assert res["education"][0]["faculty"] == "ეკონომიკისა და ბიზნესის ფაკულტეტი"
    assert res["education"][0]["modules"] == ["ეკონომეტრიკა", "მაკროეკონომიკა"]
    assert res["education"][0]["field_of_study"] == "ეკონომიკა"
    assert res["certifications"] == ["IFRS საბაზისო სერტიფიკატი"]
    assert res["work_history"][0]["highlights"] == ["მოვამზადე ფინანსური ანგარიშგება."]


# ---------------------------------------------------------------------------
# Pillar 2: Multi-Sector, Georgian & Graduate/Education Intelligence
# ---------------------------------------------------------------------------

def test_pillar2_seven_new_sectors_and_zero_experience_graduate_pivot():
    catalog_keys = {entry["target_industry"] for entry in DOMAIN_PROFILE_CATALOG}
    detection_keys = {key for key, _ in DOMAIN_DETECTION_RULES}
    for expected_sector in (
        "education_teaching",
        "engineering_construction",
        "agriculture_food",
        "banking_insurance",
        "media_design",
        "pharmacy_biotech",
        "aviation_tourism",
    ):
        assert expected_sector in catalog_keys
        assert expected_sector in detection_keys
    assert "playwright" in QA_TECH_NOISE_SKILLS

    assert detect_vacancy_target_domain(job_title="ფარმაცევტი / Pharmacist", description="GMP pharmacovigilance pharmacy") == "pharmacy_biotech"
    assert detect_vacancy_target_domain(job_title="Civil Structural Engineer", description="AutoCAD Revit construction drawings") == "engineering_construction"
    assert detect_vacancy_target_domain(job_title="Agronomist / Food Safety Specialist", description="HACCP agriculture viticulture") == "agriculture_food"

    # Zero-experience graduate auto-enables education_first=True across all sectors (even ats edition!)
    adapted = adapt_cv_for_vacancy(
        job_title="Junior Legal Specialist",
        company="BGI Legal",
        portal="jobs.ge",
        description="Contract review, civil law research, administrative compliance.",
        candidate_industry="public_admin_legal",
        candidate_headline="Law Graduate",
        core_skills=["Legal Research", "Civil Law", "Excel"],
        work_history=[],
        education=[{
            "degree": "Bachelor of Laws (LL.B.)",
            "institution": "Tbilisi State University",
            "faculty": "Faculty of Law",
            "thesis_topic": "Administrative Contract Remedies in Georgia",
            "modules": ["Civil Law", "Administrative Law", "Legal Research"],
        }],
        cv_language="en",
        cv_style="ats",
        experience_years=0.0,
    )
    assert adapted["education_first"] is True
    assert "Tbilisi State University" in adapted["pivot_summary"] or "Bachelor of Laws" in adapted["pivot_summary"]


def test_pillar2_bidirectional_education_matching_and_query_builder():
    # Georgian education -> English job alignment via classify_domain_alignment
    ka_edu_profile = {
        "target_industry": "general_professional",
        "primary_role": "Economics Graduate",
        "education": [{
            "degree": "ეკონომიკის ბაკალავრი",
            "faculty": "ეკონომიკისა და ბიზნესის ფაკულტეტი",
            "modules": ["ეკონომეტრიკა", "სტატისტიკა", "ფინანსები"],
        }],
        "all_skills": ["Excel"],
        "eligible_internships": True,
    }
    tier, _ = matcher_service.classify_domain_alignment(
        ka_edu_profile,
        "Junior Economist Intern",
        "Entry internship requiring degree in Economics, Statistics, or Finance.",
        portal="hr.gov.ge",
    )
    assert tier != "NONE"

    queries = build_search_queries(
        parsed_skills={
            "primary_role": "Graduate Specialist",
            "all_skills": ["Excel"],
            "target_industry": "general_professional",
            "education": [{
                "degree": "B.Sc. in Pharmacy",
                "faculty": "Faculty of Pharmacy",
                "thesis_topic": "Clinical Pharmacovigilance",
                "modules": ["Pharmacology", "GMP"],
            }],
        },
        headline="Pharmacy Graduate",
    )
    assert isinstance(queries, dict)
    assert len(queries) > 0


def test_pillar2_groundedness_blocks_georgian_cliches_and_unverified_tools():
    profile = {
        "all_skills": ["Excel", "IFRS", "Accounting"],
        "employers": ["TBC Bank"],
        "education": ["TSU"],
    }
    text = (
        "მე ვარ შედეგზე ორიენტირებული გუნდური მოთამაშე და დინამიურ გარემოში ვმუშაობ. "
        "ყოველდღიურად ვიყენებ Kubernetes და Terraform სისტემებს."
    )
    ground_violations = check_groundedness(text, profile, company="Credo Bank")
    assert any("kubernetes" in v.lower() or "terraform" in v.lower() for v in ground_violations)
    full_violations = validate_generated_narrative(
        text,
        field_name="cover_letter",
        profile=profile,
        company="Credo Bank",
        candidate_name="Ana Kiknadze",
        lang="ka",
    )
    assert any("cliché" in v.lower() or "cliche" in v.lower() for v in full_violations)


# ---------------------------------------------------------------------------
# Pillar 3: Profile Vault Verification Tiers & Multi-Sector Action Plans
# ---------------------------------------------------------------------------

def test_pillar3_skill_verification_tiers_and_bilingual_dedup():
    gt = {
        "candidate": {"full_name": "Nino Beridze", "email": "nino@example.ge", "phone": "+995555112233", "location": {"city": "Tbilisi", "country": "Georgia"}},
        "skills": {"core": ["IFRS", "Econometrics", "GAAP", "ბუღალტერია", "Accounting", "Public Speaking"]},
        "work_history": [{"role": "Junior Accountant", "company": "Credo Bank", "highlights": ["Prepared IFRS monthly statements."]}],
        "education": [{"degree": "B.Sc. in Economics", "institution": "TSU", "faculty": "Faculty of Economics", "modules": ["Econometrics", "Statistics"]}],
        "certifications": ["US GAAP Foundations Certificate"],
    }
    intel = compute_profile_intelligence(gt)
    tiers = {item["name"]: item["tier"] for item in intel["skill_verifications"]}
    assert tiers["IFRS"] == "verified_work"
    assert tiers["Econometrics"] == "verified_academic"
    assert tiers["GAAP"] == "verified_certified"
    assert tiers["Public Speaking"] == "self_declared"
    # Bilingual EN/KA alias duplicate group detected (ბუღალტერია / Accounting)
    assert any(g["canonical"] == "accounting" for g in intel["duplicate_skills"])


def test_pillar3_multi_sector_action_plan_resources_and_complete_and_verify():
    roadmap = _build_dynamic_skill_roadmap("Georgian Administrative Law", role="Junior Lawyer")
    assert roadmap["category"] == "LEGAL_PUBLIC"
    assert "matsne.gov.ge" in roadmap["milestones"][0]["resource_url"]
    assert not any("roadmap.sh" in m["resource_url"] or "dev.to" in str(m) for m in roadmap["milestones"])

    _, headers, c = _register_and_auth("plan_verify")
    add_res = c.post(
        "/api/action-plans/add-skill",
        headers=headers,
        json={"skill_name": "IFRS 16 Leasing", "target_role": "Financial Analyst"},
    )
    assert add_res.status_code == 200
    plan_id = add_res.json()["id"]

    done_res = c.post(f"/api/action-plans/{plan_id}/complete-and-verify", headers=headers)
    assert done_res.status_code == 200
    assert done_res.json()["is_completed"] is True
    assert done_res.json()["progress_percent"] == 100

    gt_res = c.get("/api/ground-truth", headers=headers)
    assert gt_res.status_code == 200
    gt_body = gt_res.json()
    assert "IFRS 16 Leasing" in gt_body["skills"]["core"]
    verifs = gt_body["skills"].get("verifications") or []
    assert any(v["name"] == "IFRS 16 Leasing" and v["tier"] == "verified_certified" for v in verifs)


# ---------------------------------------------------------------------------
# Pillar 4: Cybersecurity Hardening (Tokens, Headers, Schemes, Zip-Bombs, SSRF)
# ---------------------------------------------------------------------------

def test_pillar4_refresh_token_rotation_reuse_detection_and_logout_revocation():
    email, _, c = _register_and_auth("refresh_sec")
    login_res = c.post(
        "/api/auth/login",
        json={"email": email, "password": "StrongPassword123!"},
        headers={"X-Client-Type": "chrome-extension"},
    )
    assert login_res.status_code == 200
    rt1 = login_res.json()["refresh_token"]
    assert rt1

    # Rotate rt1 -> rt2
    ref1 = c.post(
        "/api/auth/refresh",
        json={"refresh_token": rt1},
        headers={"X-Client-Type": "chrome-extension"},
    )
    assert ref1.status_code == 200
    rt2 = ref1.json()["refresh_token"]
    assert rt2 and rt2 != rt1

    # Replay stolen rt1 -> MUST fail 401 AND revoke the entire family (including rt2!)
    replay = c.post(
        "/api/auth/refresh",
        json={"refresh_token": rt1},
        headers={"X-Client-Type": "chrome-extension"},
    )
    assert replay.status_code == 401
    assert "reuse" in replay.json()["detail"].lower()

    # rt2 from the compromised family is now revoked too!
    after_replay = c.post(
        "/api/auth/refresh",
        json={"refresh_token": rt2},
        headers={"X-Client-Type": "chrome-extension"},
    )
    assert after_replay.status_code == 401

    # Fresh login -> logout revokes session immediately
    login2 = c.post(
        "/api/auth/login",
        json={"email": email, "password": "StrongPassword123!"},
        headers={"X-Client-Type": "chrome-extension"},
    )
    rt3 = login2.json()["refresh_token"]
    out = c.post("/api/auth/logout", json={"refresh_token": rt3})
    assert out.status_code == 200
    after_logout = c.post("/api/auth/refresh", json={"refresh_token": rt3})
    assert after_logout.status_code == 401


def test_pillar4_contact_href_allowlist_docx_zip_bomb_and_ssrf_ip_pinning():
    # Strict URI scheme allowlist
    assert normalize_contact_href("javascript:alert(1)") == ""
    assert normalize_contact_href("java\nscript:alert(1)") == ""
    assert normalize_contact_href("data:text/html,<script>alert(1)</script>") == ""
    assert normalize_contact_href("vbscript:msgbox(1)") == ""
    assert normalize_contact_href("file:///etc/passwd") == ""
    assert normalize_contact_href("https://linkedin.com/in/ana") == "https://linkedin.com/in/ana"
    assert normalize_contact_href("ana@example.ge", is_email=True) == "mailto:ana@example.ge"

    # DOCX zip-bomb / excessive entry count rejection
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for i in range(MAX_DOCX_ZIP_ENTRIES + 5):
            zf.writestr(f"entry_{i}.xml", "x")
    with pytest.raises(ValueError, match="too many entries"):
        validate_docx_archive_bytes(buf.getvalue())

    # DOCX path traversal rejection
    trav_buf = io.BytesIO()
    with zipfile.ZipFile(trav_buf, "w") as zf:
        zf.writestr("../evil.xml", "pwn")
    with pytest.raises(ValueError, match="unsafe entry path"):
        validate_docx_archive_bytes(trav_buf.getvalue())

    # DNS-validated IP pinning helper preserves Host & TLS SNI
    clean_u, pinned_ip, orig_host = resolve_and_validate_external_url(
        "https://jobs.ge/ge/?view=jobs&id=123",
        require_dns=True,
        resolver=lambda _h: ["93.184.216.34"],
    )
    assert pinned_ip == "93.184.216.34"
    assert orig_host == "jobs.ge"
    target_u, hop_headers, hop_ext = _build_pinned_request_target(clean_u, pinned_ip, orig_host)
    assert target_u.startswith("https://93.184.216.34/")
    assert hop_headers["Host"] == "jobs.ge"
    assert hop_ext["sni_hostname"] == b"jobs.ge"


def test_pillar4_modular_cv_renderers_generate_docx_pdf_html(tmp_path):
    cand = {
        "full_name": "Ana Kiknadze",
        "headline": "Junior Economist",
        "email": "ana@example.ge",
        "phone": "+995 555 11 22 33",
        "location": {"city": "Tbilisi", "country": "Georgia"},
        "links": {"linkedin": "javascript:alert(1)", "github": "", "portfolio": "https://ana.ge"},
    }
    docx_p = tmp_path / "test_cv.docx"
    pdf_p = tmp_path / "test_cv.pdf"
    cv_generator_service._build_docx_cv(
        filepath=docx_p,
        candidate=cand,
        target_role="Junior Economist",
        target_company="TBC Bank",
        human_summary="Economics graduate with strong analytical rigor.",
        display_skills=["Economics", "Statistics", "Excel"],
        work_history=[],
        education=[{"degree": "B.Sc. Economics", "institution": "TSU", "faculty": "Economics"}],
        education_first=True,
    )
    cv_generator_service._build_reportlab_single_column_pdf(
        filepath=pdf_p,
        candidate=cand,
        target_role="Junior Economist",
        target_company="TBC Bank",
        human_summary="Economics graduate with strong analytical rigor.",
        display_skills=["Economics", "Statistics", "Excel"],
        work_history=[],
        education=[{"degree": "B.Sc. Economics", "institution": "TSU", "faculty": "Economics"}],
        education_first=True,
    )
    html_out = cv_generator_service._build_cv_html(
        candidate=cand,
        target_role="Junior Economist",
        target_company="TBC Bank",
        human_summary="Economics graduate with strong analytical rigor.",
        display_skills=["Economics", "Statistics", "Excel"],
        work_history=[],
        education=[{"degree": "B.Sc. Economics", "institution": "TSU", "faculty": "Economics"}],
        education_first=True,
    )
    assert docx_p.exists() and docx_p.stat().st_size > 1000
    assert pdf_p.exists() and pdf_p.stat().st_size > 1000
    assert "javascript:" not in html_out
    assert "https://ana.ge" in html_out
