from pathlib import Path
from typing import Any, Callable, Dict, List, Optional
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate, Spacer

from ..cv_formatting_utils import (
    GEORGIAN_PDF_FONT_NAME,
    UNICODE_FONT_NAME,
    clean_bullets,
    clean_foreign_script_text as _clean_foreign_script_text,
    format_pdf_mixed_script as _format_pdf_mixed_script,
    normalize_contact_href,
)


def _build_pdf_styles(font_name: str, accent_hex: str) -> Dict[str, ParagraphStyle]:
    styles = getSampleStyleSheet()
    body = ParagraphStyle(
        "CVBody", parent=styles["Normal"], fontName=font_name, fontSize=9.5, leading=13.5,
        textColor=colors.HexColor("#1e293b"), spaceAfter=3.5,
    )
    return {
        "header": ParagraphStyle("CVHeaderName", parent=styles["Normal"], fontName=font_name, fontSize=19, leading=23, textColor=colors.HexColor("#0f172a"), spaceAfter=2),
        "role": ParagraphStyle("CVTargetRole", parent=styles["Normal"], fontName=font_name, fontSize=11.5, leading=15, textColor=colors.HexColor(accent_hex), spaceAfter=4),
        "contact": ParagraphStyle("CVContact", parent=styles["Normal"], fontName=font_name, fontSize=9, leading=13, textColor=colors.HexColor("#475569"), spaceAfter=5),
        "sec": ParagraphStyle("CVSectionTitle", parent=styles["Normal"], fontName=font_name, fontSize=10.5, leading=14, textColor=colors.HexColor(accent_hex), spaceBefore=7, spaceAfter=3.5, keepWithNext=True),
        "role_hdr": ParagraphStyle("CVRoleHeader", parent=styles["Normal"], fontName=font_name, fontSize=10, leading=13.5, textColor=colors.HexColor("#0f172a"), spaceBefore=3, spaceAfter=2, keepWithNext=True),
        "body": body,
        "bullet": ParagraphStyle("CVBullet", parent=body, leftIndent=11, firstLineIndent=-7, spaceAfter=2.2),
    }


def _build_pdf_contact_links(ctx: Dict[str, Any], accent_hex: str) -> List[str]:
    links: List[str] = []
    if ctx["email"]:
        safe_mailto = normalize_contact_href(ctx["email"], is_email=True)
        links.append(
            f'<link href="{escape(safe_mailto)}" color="{accent_hex}"><u>{escape(ctx["email"])}</u></link>'
            if safe_mailto else escape(ctx["email"])
        )
    if ctx["phone"]:
        links.append(escape(ctx["phone"]))
    if ctx["loc"]:
        links.append(escape(ctx["loc"]))
    for raw_url in (ctx["linkedin"], ctx["github"], ctx["portfolio"]):
        if raw_url:
            safe_href = normalize_contact_href(raw_url)
            if safe_href:
                links.append(f'<link href="{escape(safe_href)}" color="{accent_hex}"><u>{escape(raw_url)}</u></link>')
    return links


def _append_pdf_skills(story: List[Any], display_skills: List[str], label: str, st: Dict[str, ParagraphStyle], font_name: str, group_skills_fn, cv_language: str, target_domain: str, role_display: str) -> None:
    if not display_skills:
        return
    story.append(HRFlowable(width="100%", thickness=0.5, color=colors.HexColor("#cbd5e1"), spaceBefore=3, spaceAfter=3))
    story.append(Paragraph(f"<b>{label}</b>", st["sec"]))
    grouped = group_skills_fn(display_skills[:60], cv_language=cv_language, target_industry=target_domain or None, headline=role_display)
    if grouped:
        for b_title, b_items in grouped:
            items_esc = ", ".join(_format_pdf_mixed_script(x, font_name, GEORGIAN_PDF_FONT_NAME) for x in b_items)
            story.append(Paragraph(f"<b>{_format_pdf_mixed_script(b_title, font_name, GEORGIAN_PDF_FONT_NAME)}:</b> {items_esc}", st["body"]))
    else:
        skills_text = " • ".join(_format_pdf_mixed_script(s, font_name, GEORGIAN_PDF_FONT_NAME) for s in display_skills[:20])
        story.append(Paragraph(skills_text, st["body"]))


def _append_pdf_experience(story: List[Any], work_history: List[Dict[str, Any]], label: str, st: Dict[str, ParagraphStyle], font_name: str, cv_language: str) -> None:
    if not work_history:
        return
    story.append(HRFlowable(width="100%", thickness=0.5, color=colors.HexColor("#cbd5e1"), spaceBefore=3, spaceAfter=3))
    story.append(Paragraph(f"<b>{label}</b>", st["sec"]))
    for job in work_history[:5]:
        r_title = _format_pdf_mixed_script(str(job.get("role", "")), font_name, GEORGIAN_PDF_FONT_NAME)
        r_comp = _format_pdf_mixed_script(str(job.get("company", "")), font_name, GEORGIAN_PDF_FONT_NAME)
        r_dates = _format_pdf_mixed_script(f"{job.get('start_date', '')} – {job.get('end_date', '')}".strip(" –"), font_name, GEORGIAN_PDF_FONT_NAME)
        r_loc = _format_pdf_mixed_script(_clean_foreign_script_text(job.get("location") or "", cv_language), font_name, GEORGIAN_PDF_FONT_NAME)
        meta_parts = [p for p in (r_dates, r_loc) if p]
        meta_html = f' <font color="#475569">• {" | ".join(meta_parts)}</font>' if meta_parts else ""
        story.append(Paragraph(f"<b>{r_title}</b> | {r_comp}{meta_html}", st["role_hdr"]))
        for b in clean_bullets(job.get("highlights"))[:5]:
            story.append(Paragraph(f"• {_format_pdf_mixed_script(str(b), font_name, GEORGIAN_PDF_FONT_NAME)}", st["bullet"]))
        story.append(Spacer(1, 2.5))


def _append_pdf_projects(story: List[Any], projects: Optional[List[Dict[str, Any]]], label: str, st: Dict[str, ParagraphStyle], font_name: str, cv_language: str) -> None:
    if not projects:
        return
    story.append(HRFlowable(width="100%", thickness=0.5, color=colors.HexColor("#cbd5e1"), spaceBefore=3, spaceAfter=3))
    story.append(Paragraph(f"<b>{label}</b>", st["sec"]))
    for proj in projects[:3]:
        if not isinstance(proj, dict):
            continue
        p_t = _format_pdf_mixed_script(_clean_foreign_script_text(proj.get("title") or "", cv_language), font_name, GEORGIAN_PDF_FONT_NAME)
        p_org = _format_pdf_mixed_script(_clean_foreign_script_text(proj.get("organization") or "", cv_language), font_name, GEORGIAN_PDF_FONT_NAME)
        p_dt = _format_pdf_mixed_script(_clean_foreign_script_text(proj.get("dates") or "", cv_language), font_name, GEORGIAN_PDF_FONT_NAME)
        hdr = f"<b>{p_t}</b>" + (f" | {p_org}" if p_org else "") + (f' <font color="#475569">• {p_dt}</font>' if p_dt else "")
        story.append(Paragraph(hdr, st["role_hdr"]))
        for b in clean_bullets(proj.get("highlights"))[:3]:
            story.append(Paragraph(f"• {_format_pdf_mixed_script(_clean_foreign_script_text(b, cv_language), font_name, GEORGIAN_PDF_FONT_NAME)}", st["bullet"]))


def _append_pdf_education(story: List[Any], education: List[Dict[str, Any]], certifications: Optional[List[str]], label: str, st: Dict[str, ParagraphStyle], font_name: str, cv_language: str, format_education_row_fn) -> None:
    if not (education or certifications):
        return
    is_ka = cv_language == "ka"
    story.append(HRFlowable(width="100%", thickness=0.5, color=colors.HexColor("#cbd5e1"), spaceBefore=4, spaceAfter=4))
    story.append(Paragraph(f"<b>{label}</b>", st["sec"]))
    for edu in (education or []):
        row = format_education_row_fn(edu, is_ka)
        if row["title"]:
            txt = f"• <b>{_format_pdf_mixed_script(row['title'], font_name, GEORGIAN_PDF_FONT_NAME)}</b>"
            if row["detail"]:
                txt += f" — {_format_pdf_mixed_script(row['detail'], font_name, GEORGIAN_PDF_FONT_NAME)}"
            story.append(Paragraph(txt, st["body"]))
    for cert in (certifications or [])[:4]:
        cert_c = _clean_foreign_script_text(cert, cv_language)
        if cert_c:
            story.append(Paragraph(f"• {_format_pdf_mixed_script(cert_c, font_name, GEORGIAN_PDF_FONT_NAME)}", st["body"]))


def build_reportlab_single_column_pdf(
    filepath: Path,
    candidate: Dict[str, Any],
    target_role: str,
    target_company: str,
    human_summary: str,
    display_skills: List[str],
    work_history: List[Dict[str, Any]],
    education: List[Dict[str, Any]],
    *,
    prepare_context_fn: Callable[..., Dict[str, Any]],
    group_skills_fn: Callable[..., List[tuple[str, List[str]]]],
    format_education_row_fn: Callable[[Dict[str, Any], bool], Dict[str, Any]],
    format_languages_fn: Callable[[Dict[str, Any], str, bool], str],
    projects: Optional[List[Dict[str, Any]]] = None,
    certifications: Optional[List[str]] = None,
    cv_language: str = "en",
    candidate_headline: Optional[str] = None,
    cv_style: str = "tailored",
    languages_line: Optional[str] = None,
    education_first: bool = False,
    target_domain: str = "",
) -> None:
    """Generates a clean, ATS-compliant single-column PDF resume using ReportLab."""
    is_ka = cv_language == "ka"
    font_name = GEORGIAN_PDF_FONT_NAME if is_ka else UNICODE_FONT_NAME
    accent_hex = "#0f172a" if cv_style == "ats" else "#0369a1"
    st = _build_pdf_styles(font_name, accent_hex)

    doc = SimpleDocTemplate(
        str(filepath), pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm,
        topMargin=14 * mm, bottomMargin=14 * mm,
        title=f"{candidate.get('full_name', 'Candidate')} - {target_role}",
    )

    ctx = prepare_context_fn(candidate, candidate_headline, display_skills, cv_language, cv_style)
    pdf_links = _build_pdf_contact_links(ctx, accent_hex)
    lbl = ctx["labels"]
    lbl_exp = ("რელევანტური პრაქტიკული გამოცდილება" if is_ka else "RELEVANT PRACTICAL EXPERIENCE") if education_first else lbl["exp"]
    role_display = ctx["role_heading"]

    story: List[Any] = [
        Paragraph(f"<b>{_format_pdf_mixed_script(str(candidate.get('full_name', 'Candidate')), font_name, GEORGIAN_PDF_FONT_NAME)}</b>", st["header"]),
        Paragraph(f"<b>{_format_pdf_mixed_script(role_display, font_name, GEORGIAN_PDF_FONT_NAME)}</b>", st["role"]),
    ]
    if pdf_links:
        story.append(Paragraph("  |  ".join(x for x in pdf_links if x), st["contact"]))
    story.append(HRFlowable(width="100%", thickness=1.2, color=colors.HexColor(accent_hex), spaceAfter=5))

    if (clean_sum_pdf := _clean_foreign_script_text(human_summary, cv_language)):
        story.append(Paragraph(f"<b>{lbl['summary']}</b>", st["sec"]))
        story.append(Paragraph(_format_pdf_mixed_script(clean_sum_pdf, font_name, GEORGIAN_PDF_FONT_NAME), st["body"]))

    if education_first:
        _append_pdf_education(story, education, certifications, lbl["edu"], st, font_name, cv_language, format_education_row_fn)
        _append_pdf_skills(story, display_skills, lbl["skills"], st, font_name, group_skills_fn, cv_language, target_domain, role_display)
        _append_pdf_experience(story, work_history, lbl_exp, st, font_name, cv_language)
        _append_pdf_projects(story, projects, lbl["proj"], st, font_name, cv_language)
    else:
        _append_pdf_skills(story, display_skills, lbl["skills"], st, font_name, group_skills_fn, cv_language, target_domain, role_display)
        _append_pdf_experience(story, work_history, lbl_exp, st, font_name, cv_language)
        _append_pdf_projects(story, projects, lbl["proj"], st, font_name, cv_language)
        _append_pdf_education(story, education, certifications, lbl["edu"], st, font_name, cv_language, format_education_row_fn)

    if (lang_line := languages_line or format_languages_fn(candidate, "", is_ka)):
        story.append(HRFlowable(width="100%", thickness=0.5, color=colors.HexColor("#cbd5e1"), spaceBefore=4, spaceAfter=4))
        story.append(Paragraph(f"<b>{lbl['lang']}</b>", st["sec"]))
        story.append(Paragraph(_format_pdf_mixed_script(lang_line, font_name, GEORGIAN_PDF_FONT_NAME), st["body"]))

    doc.build(story)
