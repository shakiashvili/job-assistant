"""Modular CV document renderers (DOCX, ReportLab PDF, and HTML preview)."""

from .docx_renderer import (
    add_docx_bottom_border,
    add_docx_hyperlink,
    apply_docx_run_font,
    build_docx_cv,
)
from .html_renderer import build_cv_html
from .pdf_renderer import build_reportlab_single_column_pdf

__all__ = [
    "add_docx_bottom_border",
    "add_docx_hyperlink",
    "apply_docx_run_font",
    "build_cv_html",
    "build_docx_cv",
    "build_reportlab_single_column_pdf",
]
