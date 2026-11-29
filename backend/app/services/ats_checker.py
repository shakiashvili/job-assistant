import logging
import re
from pathlib import Path
from typing import Any, Dict, List, Optional
from pypdf import PdfReader

logger = logging.getLogger(__name__)


def _inspect_single_column_layout(reader: PdfReader) -> tuple[bool, bool]:
    """
    Inspects text matrix + CTM coordinates across PDF pages using pypdf visitor callbacks.
    Returns `(layout_check_performed, single_column_layout_ok)`.
    """
    total_fragments = 0
    total_lines = 0
    dual_column_lines = 0

    for page in reader.pages:
        try:
            page_width = float(page.mediabox.width or 595.0)
        except Exception:
            page_width = 595.0
        rows: Dict[float, List[tuple[float, str]]] = {}

        def _visitor(
            text: str,
            cm: Any,
            tm: Any,
            _font_dict: Any,
            _font_size: Any,
            _rows: Dict[float, List[Any]] = rows,
        ) -> None:
            nonlocal total_fragments
            clean = (text or "").strip()
            if len(clean) < 2:
                return
            try:
                tx = float(tm[4]) if tm and len(tm) >= 6 else 0.0
                ty = float(tm[5]) if tm and len(tm) >= 6 else 0.0
                if cm and len(cm) >= 6:
                    x = float(cm[0]) * tx + float(cm[2]) * ty + float(cm[4])
                    y = float(cm[1]) * tx + float(cm[3]) * ty + float(cm[5])
                else:
                    x, y = tx, ty
            except (TypeError, ValueError, IndexError):
                return
            total_fragments += 1
            y_bin = round(y / 4.0) * 4.0
            _rows.setdefault(y_bin, []).append((x, clean))

        try:
            page.extract_text(visitor_text=_visitor)
        except Exception as visit_err:
            logger.debug("PDF layout visitor fallback on page: %s", visit_err)
            continue

        for spans in rows.values():
            total_lines += 1
            left_spans = [s for s in spans if s[0] < page_width * 0.42]
            right_spans = [s for s in spans if s[0] >= page_width * 0.48]
            if left_spans and right_spans:
                right_text = " ".join(s[1] for s in right_spans).strip()
                min_left = min(s[0] for s in left_spans)
                max_right = max(s[0] for s in right_spans)
                if (max_right - min_left) >= (page_width * 0.25) and len(right_text) >= 8:
                    dual_column_lines += 1

    if total_fragments == 0 or total_lines == 0:
        return False, False
    is_single_col = not (dual_column_lines >= 4 and (dual_column_lines / total_lines) >= 0.20)
    return True, is_single_col


def check_pdf_ats_parseability(
    pdf_path: Path,
    candidate_name: str = "",
    expected_email: str = "",
    expected_phone: str = "",
    expected_keywords: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """
    Deterministic PDF text extraction and geometry check via pypdf.
    Verifies selectable text extraction, single/two-page length, mojibake/null-byte cleanliness,
    full candidate name tokens, expected candidate contact details, coordinate-based
    single-column text flow, core section headings (EN/KA), and keyword survival.
    """
    path = Path(pdf_path)
    if not path.exists() or not path.is_file():
        return {
            "audit_label": "PDF Text Extraction & Layout Check",
            "status": "FAIL",
            "score": 0,
            "page_count": 0,
            "selectable_text_ok": False,
            "extracted_char_count": 0,
            "candidate_name_present": False,
            "contact_present": False,
            "mojibake_free": False,
            "layout_check_performed": False,
            "single_column_layout_ok": False,
            "sections_detected": [],
            "keywords_extracted": [],
            "warnings": ["Generated PDF file not found on disk."],
        }

    try:
        reader = PdfReader(str(path))
        page_count = len(reader.pages)
        page_texts = [p.extract_text() or "" for p in reader.pages]
        full_text = "\n".join(page_texts)
        layout_checked, single_col_ok = _inspect_single_column_layout(reader)
    except Exception as exc:
        logger.warning("ATS PDF reader failed on %s: %s", path.name, exc)
        return {
            "audit_label": "PDF Text Extraction & Layout Check",
            "status": "FAIL",
            "score": 0,
            "page_count": 0,
            "selectable_text_ok": False,
            "extracted_char_count": 0,
            "candidate_name_present": False,
            "contact_present": False,
            "mojibake_free": False,
            "layout_check_performed": False,
            "single_column_layout_ok": False,
            "sections_detected": [],
            "keywords_extracted": [],
            "warnings": [f"PDF stream failed to parse cleanly: {exc}"],
        }

    stripped = full_text.strip()
    char_count = len(stripped)
    lower_text = stripped.lower()
    selectable_ok = char_count >= 80
    mojibake_free = ("\ufffd" not in full_text) and ("\x00" not in full_text)

    name_tokens = [tok.lower() for tok in re.split(r"\s+", (candidate_name or "").strip()) if len(tok) >= 2]
    name_ok = bool(name_tokens) and all(tok in lower_text for tok in name_tokens)

    clean_email = (expected_email or "").strip().lower()
    if clean_email == "candidate@example.com":
        clean_email = ""
    raw_phone_digits = re.sub(r"\D+", "", (expected_phone or "").strip())
    clean_phone_digits = raw_phone_digits if len(raw_phone_digits) >= 6 else ""

    if clean_email or clean_phone_digits:
        email_ok = (clean_email in lower_text) if clean_email else True
        extracted_digits = re.sub(r"\D+", "", full_text)
        phone_ok = (clean_phone_digits in extracted_digits) if clean_phone_digits else True
        contact_ok = email_ok and phone_ok
    else:
        contact_ok = False

    section_patterns = {
        "Summary": r"(?:professional\s+summary|executive\s+profile|პროფესიული\s+მიმოხილვა)",
        "Skills": r"(?:technical\s+skills|ტექნიკური\s+კომპეტენციები)",
        "Experience": r"(?:professional\s+experience|work\s+experience|სამუშაო\s+გამოცდილება)",
        "Education": r"(?:education|განათლება)",
    }
    sections_detected = [
        label for label, pat in section_patterns.items()
        if re.search(pat, lower_text, re.IGNORECASE)
    ]

    kw_found: List[str] = []
    for kw in (expected_keywords or [])[:15]:
        k_clean = str(kw or "").strip()
        if k_clean and k_clean.lower() in lower_text and k_clean not in kw_found:
            kw_found.append(k_clean)

    warnings: List[str] = []
    page_density_warning = False
    if not selectable_ok:
        warnings.append("Selectable PDF text is sparse or missing (<80 extracted chars).")
    if page_count > 2:
        warnings.append(f"Resume spans {page_count} pages; 1-2 pages recommended for ATS.")
    elif page_count == 2 and len(page_texts) >= 2 and 0 < len(page_texts[1].strip()) < 450:
        page_density_warning = True
        warnings.append(
            "Page 2 contains only a few overflow lines (<450 chars); tighten spacing or trim 1 bullet to fit cleanly on 1 page."
        )
    if not mojibake_free:
        warnings.append("Detected replacement/unmapped glyph characters in extracted PDF stream.")
    if not layout_checked:
        warnings.append("Coordinate-based layout inspection could not inspect text geometry.")
    elif not single_col_ok:
        warnings.append("Detected multi-column text placement; single-column flow is safer for ATS parsers.")
    if not name_tokens:
        warnings.append("Expected candidate full name was not supplied for identity verification.")
    elif not name_ok:
        warnings.append("Full candidate name tokens were not all found in extracted PDF text.")
    if not (clean_email or clean_phone_digits):
        warnings.append("Expected candidate email/phone was not supplied for contact verification.")
    elif not contact_ok:
        warnings.append("Expected candidate email or phone number is missing from extracted PDF text.")
    if len(sections_detected) < 2:
        warnings.append("Fewer than 2 standard CV section headings detected by text extractor.")

    score = 0
    if selectable_ok:
        score += 30
    if mojibake_free:
        score += 15
    if single_col_ok:
        score += 15
    if name_ok:
        score += 15
    if contact_ok:
        score += 15
    score += min(10, len(sections_detected) * 5)
    if page_count > 2:
        score = max(0, score - 10)

    status = (
        "PASS"
        if (score >= 75 and selectable_ok and mojibake_free and single_col_ok and name_ok and contact_ok)
        else "WARN"
    )
    return {
        "audit_label": "PDF Text Extraction & Layout Check",
        "status": status,
        "score": min(100, score),
        "page_count": page_count,
        "selectable_text_ok": selectable_ok,
        "extracted_char_count": char_count,
        "candidate_name_present": name_ok,
        "contact_present": contact_ok,
        "mojibake_free": mojibake_free,
        "layout_check_performed": layout_checked,
        "single_column_layout_ok": single_col_ok,
        "sections_detected": sections_detected,
        "keywords_extracted": kw_found,
        "page_density_warning": page_density_warning,
        "warnings": warnings,
    }


_STOP_WORDS_ATS = {
    "and", "the", "for", "with", "that", "this", "from", "your", "will", "have",
    "are", "you", "our", "work", "team", "role", "job", "position", "experience",
    "years", "skills", "ability", "strong", "knowledge", "working", "including",
    "required", "preferred", "responsibilities", "requirements", "about", "company",
    "looking", "candidate", "must", "good", "excellent", "using", "across", "within",
    "და", "რომ", "არის", "იყოს", "ჩვენი", "თქვენი", "გუნდი", "პოზიცია", "გამოცდილება",
    "მოთხოვნები", "მოვალეობები", "სამუშაო", "უნარები", "კომპანია", "ცოდნა",
}

_KNOWN_MULTIWORD_ATS = [
    "rest api", "graphql", "ci/cd", "test automation", "manual testing", "regression testing",
    "unit testing", "api testing", "power bi", "google analytics", "microsoft excel",
    "financial modeling", "financial reporting", "customer service", "customer support",
    "project management", "product management", "data analysis", "machine learning",
    "quality assurance", "business analysis", "human resources", "digital marketing",
    "social media", "supply chain", "risk management", "credit analysis", "internal audit",
    "conflict resolution", "time management", "client relations", "help desk", "it support",
    "active directory", "network security", "cloud computing", "spring boot", "node.js",
    "next.js", "react native", "sql server", "google sheets", "1c", "ifrs", "gaap", "erp", "crm",
]


def _flatten_cv_sections_to_text(sections: Dict[str, Any]) -> str:
    parts: List[str] = []
    if not isinstance(sections, dict):
        return ""
    for key in ("headline", "summary", "target_role"):
        if sections.get(key):
            parts.append(str(sections[key]))
    skills = sections.get("skills") or []
    if isinstance(skills, list):
        parts.append(" ".join(str(s) for s in skills if s))
    for exp in sections.get("experience") or []:
        if not isinstance(exp, dict):
            continue
        parts.append(str(exp.get("title") or exp.get("role") or ""))
        parts.append(str(exp.get("company") or ""))
        for b in exp.get("bullets") or []:
            parts.append(str(b))
    for edu in sections.get("education") or []:
        if not isinstance(edu, dict):
            continue
        parts.append(
            " ".join(
                str(edu.get(k) or "")
                for k in ("degree", "field", "faculty", "institution", "school", "coursework")
            )
        )
    for proj in sections.get("projects") or []:
        if isinstance(proj, dict):
            parts.append(
                f"{proj.get('name', '')} {proj.get('description', '')} {' '.join(proj.get('tech') or [])}"
            )
    for cert in sections.get("certifications") or []:
        if isinstance(cert, dict):
            parts.append(f"{cert.get('name', '')} {cert.get('issuer', '')}")
        elif cert:
            parts.append(str(cert))
    return "\n".join(p for p in parts if p).strip()


def _extract_jd_keywords(job_title: str, job_description: str, max_keywords: int = 24) -> List[str]:
    raw_text = f"{job_title or ''}\n{job_description or ''}"
    low = raw_text.lower()
    found: List[str] = []
    seen: set[str] = set()

    for phrase in _KNOWN_MULTIWORD_ATS:
        if phrase not in seen and re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", low):
            seen.add(phrase)
            found.append(phrase.upper() if len(phrase) <= 4 else phrase.title())

    # Capture technical tokens, acronyms, Georgian domain terms, and frequency-weighted words
    tokens = re.findall(r"[A-Za-z][A-Za-z0-9+#./-]{1,24}|[ა-ჰ]{4,28}", raw_text)
    freq: Dict[str, int] = {}
    display_case: Dict[str, str] = {}
    for tok in tokens:
        clean = tok.strip(".,;:()[]{}/-")
        low_tok = clean.lower()
        if len(low_tok) < 2 or low_tok in _STOP_WORDS_ATS:
            continue
        if len(low_tok) == 2 and low_tok not in {"qa", "bi", "hr", "it", "ui", "ux", "pr", "pm", "go", "c#", "ai", "ml"}:
            continue
        freq[low_tok] = freq.get(low_tok, 0) + 1
        if low_tok not in display_case or any(c.isupper() for c in clean):
            display_case[low_tok] = clean

    title_low = (job_title or "").lower()
    ranked = sorted(
        freq.items(),
        key=lambda kv: (
            2 if kv[0] in title_low else 0,
            kv[1],
            1 if any(c in kv[0] for c in "+#/.") else 0,
            len(kv[0]),
        ),
        reverse=True,
    )
    for low_tok, _count in ranked:
        if low_tok in seen or any(low_tok in s for s in seen):
            continue
        seen.add(low_tok)
        found.append(display_case[low_tok])
        if len(found) >= max_keywords:
            break
    return found[:max_keywords]


def score_cv_against_jd(
    sections: Dict[str, Any],
    job_title: str = "",
    job_description: str = "",
    cv_text_override: str = "",
) -> Dict[str, Any]:
    """Computes live ATS keyword match score, heatmap, and section completeness for CV Studio."""
    cv_text = (cv_text_override or _flatten_cv_sections_to_text(sections)).strip()
    cv_low = cv_text.lower()
    jd_keywords = _extract_jd_keywords(job_title, job_description)

    matched: List[str] = []
    missing: List[str] = []
    heatmap: List[Dict[str, Any]] = []

    for kw in jd_keywords:
        kw_low = kw.lower()
        count = len(re.findall(rf"(?<!\w){re.escape(kw_low)}(?!\w)", cv_low))
        is_hit = count > 0
        if is_hit:
            matched.append(kw)
        else:
            missing.append(kw)
        heatmap.append({
            "keyword": kw,
            "matched": is_hit,
            "occurrences": count,
            "priority": "high" if kw_low in (job_title or "").lower() else "medium",
        })

    keyword_ratio = (len(matched) / len(jd_keywords)) if jd_keywords else 0.75
    keyword_score = round(keyword_ratio * 70)

    has_summary = len(str(sections.get("summary") or "").strip()) >= 40
    has_skills = len(sections.get("skills") or []) >= 5
    exp_list = sections.get("experience") or []
    edu_list = sections.get("education") or []
    has_exp_or_edu = bool(exp_list) or bool(edu_list)
    metrics_hits = len(re.findall(r"\b\d+(?:\.\d+)?\s*(?:%|\+|x|k|m|gel|usd|eur|users|clients|cases|hours)\b", cv_low))
    has_metrics = metrics_hits >= 2

    completeness_score = (
        (8 if has_summary else 2)
        + (8 if has_skills else 2)
        + (8 if has_exp_or_edu else 2)
        + (6 if has_metrics else 2)
    )
    total_score = min(100, max(0, keyword_score + completeness_score))

    suggestions: List[str] = []
    if missing:
        suggestions.append(
            f"Weave verified matching keywords into your summary or bullets if accurate: {', '.join(missing[:6])}."
        )
    if not has_summary:
        suggestions.append("Add a focused 2-3 sentence Professional Summary aligned with the target role.")
    if not has_metrics:
        suggestions.append("Include at least 2 quantified achievements (%, counts, turnaround time, SLA) from real experience or coursework.")
    if not has_skills:
        suggestions.append("List at least 6-10 verified role-relevant skills in the Skills section.")

    return {
        "match_score": total_score,
        "keyword_coverage_pct": round(keyword_ratio * 100, 1),
        "matched_keywords": matched,
        "missing_keywords": missing,
        "heatmap": heatmap,
        "checks": {
            "has_summary": has_summary,
            "has_skills": has_skills,
            "has_experience_or_education": has_exp_or_edu,
            "has_quantified_metrics": has_metrics,
            "metrics_detected": metrics_hits,
        },
        "suggestions": suggestions,
    }
