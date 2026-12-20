import logging
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from ..cv_formatting_utils import (
    clean_bullets,
    clean_foreign_script_text as _clean_foreign_script_text,
    normalize_contact_href,
)

logger = logging.getLogger(__name__)


def add_docx_bottom_border(paragraph, color_hex: str = "CBD5E1", sz: str = "6") -> None:
    """Adds a crisp subtle bottom rule under section headings in Word (.docx) without tables/textboxes."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    pPr = paragraph._p.get_or_add_pPr()
    pBdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), sz)
    bottom.set(qn("w:space"), "3")
    bottom.set(qn("w:color"), color_hex)
    pBdr.append(bottom)
    pPr.append(pBdr)


def apply_docx_run_font(run, font_name: str = "Calibri") -> None:
    """Explicitly sets OOXML ASCII/hAnsi/CS font attributes so Word renders Sylfaen/Calibri reliably."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    run.font.name = font_name
    rPr = run._element.get_or_add_rPr()
    rFonts = rPr.find(qn("w:rFonts"))
    if rFonts is None:
        rFonts = OxmlElement("w:rFonts")
        rPr.insert(0, rFonts)
    for attr in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        rFonts.set(qn(attr), font_name)


def add_docx_hyperlink(paragraph, display_text: str, url: str, font_name: str = "Calibri") -> None:
    """Inserts a genuine native clickable OOXML hyperlink into a python-docx paragraph."""
    from docx.opc.constants import RELATIONSHIP_TYPE
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt

    if not url:
        r = paragraph.add_run(display_text)
        r.font.size = Pt(9.5)
        apply_docx_run_font(r, font_name)
        return

    part = paragraph.part
    r_id = part.relate_to(url, RELATIONSHIP_TYPE.HYPERLINK, is_external=True)

    hyperlink = OxmlElement("w:hyperlink")
    hyperlink.set(qn("r:id"), r_id)

    new_run = OxmlElement("w:r")
    rPr = OxmlElement("w:rPr")
    rFonts = OxmlElement("w:rFonts")
    for attr in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        rFonts.set(qn(attr), font_name)
    rPr.append(rFonts)
    color_el = OxmlElement("w:color")
    color_el.set(qn("w:val"), "0369A1")
    rPr.append(color_el)
    underline_el = OxmlElement("w:u")
    underline_el.set(qn("w:val"), "single")
    rPr.append(underline_el)
    sz_el = OxmlElement("w:sz")
    sz_el.set(qn("w:val"), "19")
    rPr.append(sz_el)
    new_run.append(rPr)

    t_el = OxmlElement("w:t")
    t_el.text = display_text
    new_run.append(t_el)

    hyperlink.append(new_run)
    paragraph._p.append(hyperlink)


def _add_styled_run(p, text: str, font_family: str, *, size: float = 9.5, bold: bool = False, color=None) -> None:
    from docx.shared import Pt

    r = p.add_run(text)
    r.bold = bold
    r.font.size = Pt(size)
    if color is not None:
        r.font.color.rgb = color
    apply_docx_run_font(r, font_family)


def _add_section_heading(doc, title_text: str, font_family: str, accent) -> None:
    from docx.shared import Pt

    p_h = doc.add_paragraph()
    p_h.paragraph_format.space_before = Pt(9)
    p_h.paragraph_format.space_after = Pt(4)
    p_h.paragraph_format.keep_with_next = True
    add_docx_bottom_border(p_h, color_hex="CBD5E1", sz="6")
    _add_styled_run(p_h, title_text, font_family, size=10.5, bold=True, color=accent)


def _render_docx_header(doc, ctx: Dict[str, Any], font_family: str, accent, accent_hex: str, subtle) -> None:
    from docx.shared import Pt, RGBColor

    p_name = doc.add_paragraph()
    p_name.paragraph_format.space_after = Pt(1.5)
    _add_styled_run(p_name, ctx["full_name"], font_family, size=19, bold=True, color=RGBColor(0x0F, 0x17, 0x2A))

    p_role = doc.add_paragraph()
    p_role.paragraph_format.space_after = Pt(3)
    _add_styled_run(p_role, ctx["role_heading"], font_family, size=11.5, bold=True, color=accent)

    p_contact = doc.add_paragraph()
    p_contact.paragraph_format.space_after = Pt(6)
    add_docx_bottom_border(p_contact, color_hex=accent_hex, sz="12")
    contact_items = [
        (val, href)
        for val, href, is_link in (
            (ctx["loc"], "", False),
            (ctx["phone"], "", False),
            (ctx["email"], normalize_contact_href(ctx["email"], is_email=True) if ctx["email"] else "", True),
            (ctx["linkedin"], normalize_contact_href(ctx["linkedin"]) if ctx["linkedin"] else "", True),
            (ctx["github"], normalize_contact_href(ctx["github"]) if ctx["github"] else "", True),
            (ctx["portfolio"], normalize_contact_href(ctx["portfolio"]) if ctx["portfolio"] else "", True),
        )
        if val and (not is_link or href)
    ]
    for idx, (label, href) in enumerate(contact_items):
        if idx > 0:
            _add_styled_run(p_contact, "  |  ", font_family, color=subtle)
        if href:
            add_docx_hyperlink(p_contact, label, href, font_name=font_family)
        else:
            _add_styled_run(p_contact, label, font_family, color=subtle)


def _render_docx_skills(doc, display_skills: List[str], label: str, font_family: str, accent, group_skills_fn, cv_language: str, target_domain: str, role_heading: str) -> None:
    from docx.shared import Pt

    if not display_skills:
        return
    _add_section_heading(doc, label, font_family, accent)
    grouped = group_skills_fn(
        display_skills[:60],
        cv_language=cv_language,
        target_industry=target_domain or None,
        headline=role_heading,
    )
    if grouped:
        for bucket_title, bucket_items in grouped:
            p_sk = doc.add_paragraph(style="List Bullet")
            p_sk.paragraph_format.space_after = Pt(2)
            p_sk.paragraph_format.line_spacing = 1.12
            _add_styled_run(p_sk, f"{bucket_title}: ", font_family, bold=True)
            _add_styled_run(p_sk, ", ".join(bucket_items), font_family)
    else:
        p_sk = doc.add_paragraph()
        p_sk.paragraph_format.space_after = Pt(4)
        _add_styled_run(p_sk, ", ".join(display_skills[:24]), font_family, size=9.8)


def _render_docx_experience(doc, work_history: List[Dict[str, Any]], label: str, font_family: str, accent, subtle, cv_language: str) -> None:
    from docx.shared import Pt

    if not work_history:
        return
    _add_section_heading(doc, label, font_family, accent)
    for job in work_history[:5]:
        dates = f"{job.get('start_date', '')} – {job.get('end_date', '')}".strip(" –")
        loc_j = _clean_foreign_script_text(job.get("location") or "", cv_language)
        meta_tail = (f"  •  {dates}" if dates else "") + (f" ({loc_j})" if loc_j else "")
        p_j = doc.add_paragraph()
        p_j.paragraph_format.space_before = Pt(4)
        p_j.paragraph_format.space_after = Pt(2)
        p_j.paragraph_format.keep_with_next = True
        _add_styled_run(p_j, f"{job.get('role', '')} | {job.get('company', '')}", font_family, size=10.5, bold=True)
        if meta_tail:
            _add_styled_run(p_j, meta_tail, font_family, color=subtle)
        for b in clean_bullets(job.get("highlights"))[:5]:
            p_b = doc.add_paragraph(style="List Bullet")
            p_b.paragraph_format.space_after = Pt(2)
            p_b.paragraph_format.line_spacing = 1.12
            _add_styled_run(p_b, str(b), font_family)


def _render_docx_projects(doc, projects: Optional[List[Dict[str, Any]]], label: str, font_family: str, accent, subtle, cv_language: str) -> None:
    from docx.shared import Pt

    if not projects:
        return
    _add_section_heading(doc, label, font_family, accent)
    for proj in projects[:3]:
        if not isinstance(proj, dict):
            continue
        p_t = _clean_foreign_script_text(proj.get("title") or "", cv_language)
        p_org = _clean_foreign_script_text(proj.get("organization") or "", cv_language)
        p_dt = _clean_foreign_script_text(proj.get("dates") or "", cv_language)
        p_hdr = doc.add_paragraph()
        p_hdr.paragraph_format.space_before = Pt(3)
        p_hdr.paragraph_format.space_after = Pt(1.5)
        p_hdr.paragraph_format.keep_with_next = True
        _add_styled_run(p_hdr, f"{p_t} | {p_org}" if p_org else p_t, font_family, size=10, bold=True)
        if p_dt:
            _add_styled_run(p_hdr, f"  •  {p_dt}", font_family, size=9, color=subtle)
        for b in clean_bullets(proj.get("highlights"))[:3]:
            p_pb = doc.add_paragraph(style="List Bullet")
            p_pb.paragraph_format.space_after = Pt(1.5)
            p_pb.paragraph_format.line_spacing = 1.12
            _add_styled_run(p_pb, _clean_foreign_script_text(b, cv_language), font_family)


def _render_docx_education(doc, education: List[Dict[str, Any]], certifications: Optional[List[str]], label: str, font_family: str, accent, cv_language: str, format_education_row_fn) -> None:
    from docx.shared import Pt

    if not (education or certifications):
        return
    is_ka = cv_language == "ka"
    _add_section_heading(doc, label, font_family, accent)
    for edu in (education or []):
        row = format_education_row_fn(edu, is_ka)
        if row["title"]:
            p_e = doc.add_paragraph(style="List Bullet")
            p_e.paragraph_format.space_after = Pt(2)
            _add_styled_run(p_e, row["title"], font_family, bold=True)
            if row["detail"]:
                _add_styled_run(p_e, f" — {row['detail']}", font_family)
    for cert in (certifications or [])[:4]:
        if (cert_c := _clean_foreign_script_text(cert, cv_language)):
            p_c = doc.add_paragraph(style="List Bullet")
            p_c.paragraph_format.space_after = Pt(2)
            _add_styled_run(p_c, cert_c, font_family)


def build_docx_cv(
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
    cv_style: str = "tailored",
    candidate_headline: Optional[str] = None,
    languages_line: Optional[str] = None,
    education_first: bool = False,
    target_domain: str = "",
) -> None:
    """Builds a clean, editable Microsoft Word (.docx) CV in ATS, Recruiter, or Job-Tailored edition."""
    from docx import Document
    from docx.shared import Inches, Pt, RGBColor

    is_ka = cv_language == "ka"
    font_family = "Sylfaen" if is_ka else "Calibri"
    doc = Document()
    for style_name in ("Normal", "List Bullet"):
        try:
            doc.styles[style_name].font.name = font_family
        except KeyError:
            logger.debug("DOCX style '%s' absent in template; skipping font override", style_name)
    for sec in doc.sections:
        sec.top_margin = sec.bottom_margin = Inches(0.50)
        sec.left_margin = sec.right_margin = Inches(0.60)

    accent = RGBColor(0x0F, 0x17, 0x2A) if cv_style == "ats" else RGBColor(0x03, 0x69, 0xA1)
    accent_hex = "0F172A" if cv_style == "ats" else "0369A1"
    subtle = RGBColor(0x47, 0x55, 0x69)

    ctx = prepare_context_fn(candidate, candidate_headline, display_skills, cv_language, cv_style)
    _render_docx_header(doc, ctx, font_family, accent, accent_hex, subtle)

    lbl = ctx["labels"]
    lbl_exp = ("რელევანტური პრაქტიკული გამოცდილება" if is_ka else "RELEVANT PRACTICAL EXPERIENCE") if education_first else lbl["exp"]

    if (clean_sum := _clean_foreign_script_text(human_summary, cv_language)):
        _add_section_heading(doc, lbl["summary"], font_family, accent)
        p_sum = doc.add_paragraph()
        p_sum.paragraph_format.space_after = Pt(4)
        p_sum.paragraph_format.line_spacing = 1.15
        _add_styled_run(p_sum, clean_sum, font_family, size=9.8)

    if education_first:
        _render_docx_education(doc, education, certifications, lbl["edu"], font_family, accent, cv_language, format_education_row_fn)
        _render_docx_skills(doc, display_skills, lbl["skills"], font_family, accent, group_skills_fn, cv_language, target_domain, ctx["role_heading"])
        _render_docx_experience(doc, work_history, lbl_exp, font_family, accent, subtle, cv_language)
        _render_docx_projects(doc, projects, lbl["proj"], font_family, accent, subtle, cv_language)
    else:
        _render_docx_skills(doc, display_skills, lbl["skills"], font_family, accent, group_skills_fn, cv_language, target_domain, ctx["role_heading"])
        _render_docx_experience(doc, work_history, lbl_exp, font_family, accent, subtle, cv_language)
        _render_docx_projects(doc, projects, lbl["proj"], font_family, accent, subtle, cv_language)
        _render_docx_education(doc, education, certifications, lbl["edu"], font_family, accent, cv_language, format_education_row_fn)

    if (langs_line := languages_line or format_languages_fn(candidate, "", is_ka)):
        _add_section_heading(doc, lbl["lang"], font_family, accent)
        p_lang = doc.add_paragraph()
        p_lang.paragraph_format.space_after = Pt(2)
        _add_styled_run(p_lang, langs_line, font_family)

    doc.save(str(filepath))
