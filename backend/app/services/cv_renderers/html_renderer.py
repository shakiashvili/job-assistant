import html as html_lib
from typing import Any, Callable, Dict, List, Optional

from ..cv_formatting_utils import (
    clean_bullets,
    clean_foreign_script_text as _clean_foreign_script_text,
    normalize_contact_href,
)


def _esc(v: Any) -> str:
    return html_lib.escape(str(v or ""), quote=True)


def _render_html_contacts(ctx: Dict[str, Any]) -> str:
    parts: List[str] = []
    if ctx["email"]:
        safe_mailto = normalize_contact_href(ctx["email"], is_email=True)
        parts.append(f'<a href="{_esc(safe_mailto)}" style="color:#0369a1;">{_esc(ctx["email"])}</a>' if safe_mailto else _esc(ctx["email"]))
    if ctx["phone"]:
        parts.append(_esc(ctx["phone"]))
    if ctx["loc"]:
        parts.append(_esc(ctx["loc"]))
    for raw_url in (ctx["linkedin"], ctx["github"], ctx["portfolio"]):
        if raw_url:
            safe_href = normalize_contact_href(raw_url)
            if safe_href:
                parts.append(
                    f'<a href="{_esc(safe_href)}" target="_blank" rel="noopener noreferrer" style="color:#0369a1;">{_esc(raw_url)}</a>'
                )
    return " &nbsp;•&nbsp; ".join(x for x in parts if x)


def _render_html_experience(work_history: List[Dict[str, Any]], label: str, cv_language: str) -> str:
    blocks = []
    for job in work_history[:5]:
        bullets = "".join(f"<li style='margin-bottom:3.5px;'>{_esc(b)}</li>" for b in clean_bullets(job.get("highlights"))[:5])
        dates = f"{job.get('start_date', '')} – {job.get('end_date', '')}".strip(" –")
        loc_j = _clean_foreign_script_text(job.get("location") or "", cv_language)
        meta_right = " | ".join(p for p in (dates, loc_j) if p)
        blocks.append(
            f'<div class="exp-item" style="margin-bottom:13px;">'
            f'<div class="role-hdr" style="display:flex; justify-content:space-between; align-items:baseline; gap:12px;">'
            f'<strong style="font-size:13px; color:#0f172a;">{_esc(job.get("role", ""))} | <span style="color:#0284c7;">{_esc(job.get("company", ""))}</span></strong>'
            f'<span style="font-size:11px; color:#64748b; white-space:nowrap;">{_esc(meta_right)}</span>'
            f'</div><ul style="margin:5px 0 0 18px; padding:0; font-size:12px; color:#334155; line-height:1.5;">{bullets}</ul></div>'
        )
    return f'<div class="section-title">{label}</div>\n{"".join(blocks)}' if blocks else ""


def _render_html_projects(projects: Optional[List[Dict[str, Any]]], label: str, cv_language: str) -> str:
    if not projects:
        return ""
    items = []
    for proj in projects[:3]:
        if not isinstance(proj, dict):
            continue
        p_t = _clean_foreign_script_text(proj.get("title") or "", cv_language)
        p_org = _clean_foreign_script_text(proj.get("organization") or "", cv_language)
        p_dt = _clean_foreign_script_text(proj.get("dates") or "", cv_language)
        p_bullets = "".join(
            f"<li style='margin-bottom:3px;'>{_esc(_clean_foreign_script_text(b, cv_language))}</li>"
            for b in clean_bullets(proj.get("highlights"))[:3]
        )
        org_html = f' | <span style="color:#0284c7;">{_esc(p_org)}</span>' if p_org else ""
        items.append(
            f'<div style="margin-bottom:10px;">'
            f'<div style="display:flex; justify-content:space-between; align-items:baseline;">'
            f'<strong style="font-size:12.5px; color:#0f172a;">{_esc(p_t)}{org_html}</strong>'
            f'<span style="font-size:11px; color:#64748b;">{_esc(p_dt)}</span>'
            f'</div><ul style="margin:4px 0 0 18px; padding:0; font-size:12px; color:#334155; line-height:1.5;">{p_bullets}</ul></div>'
        )
    return f'<div class="section-title">{label}</div>\n{"".join(items)}' if items else ""


def _render_html_education(education: List[Dict[str, Any]], certifications: Optional[List[str]], label: str, cv_language: str, format_education_row_fn) -> str:
    is_ka = cv_language == "ka"
    blocks = []
    for edu in (education or []):
        row = format_education_row_fn(edu, is_ka)
        if row["title"]:
            detail_html = f" — {_esc(row['detail'])}" if row["detail"] else ""
            blocks.append(f"<div style='font-size:12px; color:#334155; margin-bottom:4px;'>• <strong>{_esc(row['title'])}</strong>{detail_html}</div>")
    for cert in (certifications or [])[:4]:
        if (cert_c := _clean_foreign_script_text(cert, cv_language)):
            blocks.append(f"<div style='font-size:12px; color:#334155; margin-bottom:3px;'>• {_esc(cert_c)}</div>")
    return f'<div class="section-title">{label}</div>\n{"".join(blocks)}' if blocks else ""


def build_cv_html(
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
) -> str:
    """Renders a clean, print-ready, XSS-escaped single-column HTML CV document."""
    is_ka = cv_language == "ka"
    ctx = prepare_context_fn(candidate, candidate_headline, display_skills, cv_language, cv_style)
    lbl = ctx["labels"]

    grouped = group_skills_fn(display_skills[:60], cv_language=cv_language, target_industry=target_domain or None, headline=ctx["role_heading"])
    if grouped:
        skills_badges = "".join(
            f'<div style="font-size:11.5px; margin-bottom:4px;"><strong>{_esc(b_t)}:</strong> {", ".join(_esc(s) for s in b_vals)}</div>'
            for b_t, b_vals in grouped
        )
    else:
        skills_badges = "".join(
            f'<span style="display:inline-block; background:#f1f5f9; color:#0f172a; border:1px solid #cbd5e1; padding:4px 10px; border-radius:6px; font-size:11px; font-weight:600; margin:0 6px 6px 0;">{_esc(s)}</span>'
            for s in display_skills[:20]
        )

    exp_label = ("რელევანტური პრაქტიკული გამოცდილება" if is_ka else "RELEVANT PRACTICAL EXPERIENCE") if education_first else lbl["exp"]
    exp_section = _render_html_experience(work_history, exp_label, cv_language)
    proj_section = _render_html_projects(projects, lbl["proj"], cv_language)
    edu_section = _render_html_education(education, certifications, lbl["edu"], cv_language, format_education_row_fn)
    skills_section = f'<div class="section-title">{lbl["skills"]}</div>\n<div>{skills_badges}</div>'

    body_sections = (
        f"{edu_section}\n\n    {skills_section}\n\n    {exp_section}\n\n    {proj_section}"
        if education_first
        else f"{skills_section}\n\n    {exp_section}\n\n    {proj_section}\n\n    {edu_section}"
    )

    role_display = _clean_foreign_script_text(candidate_headline or str(candidate.get("headline") or "Specialist"), cv_language) or "Specialist"
    lang_line = languages_line or format_languages_fn(candidate, "", is_ka)
    lang_section = f'<div class="section-title">{lbl["lang"]}</div><div style="font-size:12px; color:#334155;">{_esc(lang_line)}</div>' if lang_line else ""
    font_css = '"Sylfaen", "Segoe UI", sans-serif' if is_ka else '"Calibri", "Segoe UI", -apple-system, BlinkMacSystemFont, Roboto, sans-serif'

    return f"""<!DOCTYPE html>
<html lang="{_esc(cv_language)}">
<head>
  <meta charset="UTF-8" />
  <title>{_esc(ctx["full_name"])} — {_esc(target_role)} CV</title>
  <style>
    body {{ font-family: {font_css}; color: #1e293b; margin: 0; padding: 24px; line-height: 1.5; background: #ffffff; }}
    .cv-container {{ max-width: 760px; margin: 0 auto; }}
    .header {{ border-bottom: 2px solid #0284c7; padding-bottom: 14px; margin-bottom: 16px; }}
    .name {{ font-size: 24px; font-weight: 700; color: #0f172a; margin: 0; }}
    .role {{ font-size: 15px; font-weight: 600; color: #0284c7; margin: 4px 0 8px 0; }}
    .contact {{ font-size: 11.5px; color: #475569; }}
    .section-title {{ font-size: 12px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.6px; color: #0369a1; border-bottom: 1px solid #e2e8f0; padding-bottom: 4px; margin: 16px 0 10px 0; }}
    .summary {{ font-size: 12.5px; color: #1e293b; margin: 0; }}
    @media print {{ @page {{ size: A4; margin: 12mm; }} body {{ padding: 0; }} .section-title, .role-hdr {{ break-after: avoid; page-break-after: avoid; }} .exp-item {{ break-inside: avoid; page-break-inside: avoid; }} }}
  </style>
</head>
<body>
  <div class="cv-container">
    <div class="header">
      <h1 class="name">{_esc(ctx["full_name"])}</h1>
      <div class="role">{_esc(role_display)}</div>
      <div class="contact">{_render_html_contacts(ctx)}</div>
    </div>
    <div class="section-title">{lbl["summary"]}</div>
    <p class="summary">{_esc(_clean_foreign_script_text(human_summary, cv_language))}</p>
    {body_sections}
    {lang_section}
  </div>
</body>
</html>"""
