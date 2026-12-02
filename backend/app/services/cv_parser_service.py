import io
import logging
import zipfile
from pathlib import Path
from typing import Dict, Any, List, Tuple

logger = logging.getLogger(__name__)

SUPPORTED_CV_EXTENSIONS = (".pdf", ".docx", ".md", ".txt")
MAX_DOCX_UNCOMPRESSED_BYTES = 25 * 1024 * 1024  # 25 MB zip-bomb safety ceiling
MAX_DOCX_ZIP_ENTRIES = 500


def validate_docx_archive_bytes(content: bytes) -> None:
    """
    Validates a .docx ZIP archive against zip-bomb attacks, excessive entry counts,
    and path-traversal member names before saving or parsing.
    """
    if not content or not content.startswith(b"PK"):
        raise ValueError("Invalid DOCX header: file is not a valid Word .docx archive.")
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as zf:
            infos = zf.infolist()
            if len(infos) == 0:
                raise ValueError("Word .docx archive is empty.")
            if len(infos) > MAX_DOCX_ZIP_ENTRIES:
                raise ValueError(f"Word .docx archive contains too many entries (max {MAX_DOCX_ZIP_ENTRIES}).")
            total_uncompressed = 0
            for info in infos:
                name_norm = info.filename.replace("\\", "/")
                if name_norm.startswith("/") or ".." in name_norm.split("/"):
                    raise ValueError("Word .docx archive contains an unsafe entry path.")
                if info.file_size < 0:
                    raise ValueError("Word .docx archive contains an invalid entry size.")
                total_uncompressed += int(info.file_size)
                if total_uncompressed > MAX_DOCX_UNCOMPRESSED_BYTES:
                    raise ValueError("Word .docx archive exceeds safe uncompressed size limit (25 MB).")
    except zipfile.BadZipFile as exc:
        raise ValueError(f"Corrupted or invalid Word .docx ZIP archive: {exc}") from exc


class CVParserService:
    """
    Universal Multi-Format CV & Skills Parser (.pdf, .docx, .md, .txt).
    Extracts plain UTF-8 text cleanly without third-party external binaries,
    rejects unreadable/corrupted/image-only files explicitly, and enriches parsed text
    into normalized candidate sections + explicit missing-field checks.
    """

    def extract_text_from_bytes(self, content: bytes, filename: str = "cv.md") -> str:
        ext = Path(filename or "cv.md").suffix.lower()
        if not content:
            raise ValueError("Uploaded file is empty.")

        if ext in (".md", ".txt", ""):
            text = content.decode("utf-8", errors="replace").strip()
            if not text:
                raise ValueError("Uploaded text/markdown file contains no readable text.")
            return text

        if ext == ".pdf":
            if not content.startswith(b"%PDF-"):
                raise ValueError("Invalid PDF header: file does not start with %PDF-.")
            try:
                from pypdf import PdfReader

                reader = PdfReader(io.BytesIO(content))
                if getattr(reader, "is_encrypted", False):
                    try:
                        reader.decrypt("")
                    except Exception as dec_err:
                        raise ValueError(f"Encrypted PDF cannot be read without password: {dec_err}")
                pages_text: List[str] = []
                for page in reader.pages:
                    extracted = (page.extract_text() or "").strip()
                    if extracted:
                        pages_text.append(extracted)
                full_text = "\n\n".join(pages_text).strip()
                if not full_text or len(full_text) < 15:
                    raise ValueError(
                        "PDF contains no selectable text (likely an image-only scan). "
                        "Export a text-based PDF, DOCX, or Markdown file."
                    )
                return self._normalize_extracted_plain_text(full_text)
            except ValueError:
                raise
            except Exception as e:
                raise ValueError(f"Failed to parse PDF file: {e}")

        if ext == ".doc":
            raise ValueError(
                "Legacy binary .doc files are not supported. Please convert your resume to .docx, .pdf, or .md."
            )

        if ext == ".docx":
            validate_docx_archive_bytes(content)
            try:
                from docx import Document

                doc = Document(io.BytesIO(content))
                lines: List[str] = []
                for para in doc.paragraphs:
                    txt = (para.text or "").strip()
                    if txt:
                        lines.append(txt)
                for table in doc.tables:
                    for row in table.rows:
                        row_cells = [c.text.strip() for c in row.cells if c.text and c.text.strip()]
                        if row_cells:
                            lines.append(" | ".join(dict.fromkeys(row_cells)))
                full_text = "\n".join(lines).strip()
                if not full_text or len(full_text) < 15:
                    raise ValueError("Word document contains no readable text.")
                return self._normalize_extracted_plain_text(full_text)
            except ValueError:
                raise
            except Exception as e:
                raise ValueError(f"Failed to parse Word document: {e}")

        raise ValueError(
            f"Unsupported CV format '{ext}'. Supported formats: .pdf, .docx, .md, .txt."
        )

    def _normalize_extracted_plain_text(self, raw_text: str) -> str:
        """
        Adds clean markdown section headings around standard PDF/DOCX CV headers when missing,
        preserving all original lines truthfully so downstream parser extracts skills/experience cleanly.
        """
        lines = [ln.rstrip() for ln in raw_text.splitlines()]
        section_aliases = {
            "skills": "## Core Skills",
            "technical skills": "## Core Skills",
            "technical skills & stack": "## Core Skills",
            "core competencies": "## Core Skills",
            "core competencies & technical skills": "## Core Skills",
            "competencies": "## Core Skills",
            "technologies": "## Core Skills",
            "soft skills": "## Soft Skills",
            "უნარები": "## Core Skills",
            "ტექნიკური უნარები": "## Core Skills",
            "ძირითადი კომპეტენციები": "## Core Skills",
            "experience": "## Work Experience",
            "work experience": "## Work Experience",
            "professional experience": "## Work Experience",
            "employment history": "## Work Experience",
            "გამოცდილება": "## Work Experience",
            "სამუშაო გამოცდილება": "## Work Experience",
            "projects": "## Technical Projects",
            "technical projects": "## Technical Projects",
            "relevant projects": "## Technical Projects",
            "relevant qa & automation project": "## Technical Projects",
            "პროექტები": "## Technical Projects",
            "education": "## Education",
            "education & certifications": "## Education",
            "education & technical training": "## Education",
            "education & specialized training": "## Education",
            "განათლება": "## Education",
            "certifications": "## Courses & Certifications",
            "courses & certifications": "## Courses & Certifications",
            "professional training & certifications": "## Courses & Certifications",
            "სერტიფიკატები": "## Courses & Certifications",
            "ტრენინგები და სერტიფიკატები": "## Courses & Certifications",
            "კურსები": "## Courses & Certifications",
            "languages": "## Languages",
            "spoken languages": "## Languages",
            "ენები": "## Languages",
            "უცხო ენები": "## Languages",
            "summary": "## Summary",
            "professional summary": "## Summary",
            "profile": "## Summary",
            "შეჯამება": "## Summary",
            "პროფილი": "## Summary",
            "პროფესიული მიმოხილვა": "## Summary",
        }
        out: List[str] = []
        for idx, ln in enumerate(lines):
            ln_clean = ln.replace("\uf0b7", "- ").replace("", "- ")
            stripped = ln_clean.strip()
            low = stripped.lower().rstrip(":")
            if idx == 0 and stripped and not stripped.startswith("#") and len(stripped.split()) <= 8:
                out.append(f"# {stripped}")
                continue
            if low in section_aliases and not stripped.startswith("#"):
                out.append(section_aliases[low])
                continue
            out.append(ln_clean)
        return "\n".join(out).strip()

    @staticmethod
    def compute_missing_fields(profile_dict: Dict[str, Any]) -> Tuple[int, List[str]]:
        cand = profile_dict.get("candidate") if "candidate" in profile_dict else profile_dict
        if not isinstance(cand, dict):
            cand = {}
        skills_core = (
            (profile_dict.get("skills") or {}).get("core")
            if "skills" in profile_dict
            else profile_dict.get("all_skills")
        ) or []
        wh = profile_dict.get("work_history") or []
        edu = profile_dict.get("education") or []
        loc = cand.get("location")
        has_loc = bool(
            (isinstance(loc, dict) and (loc.get("city") or loc.get("country")))
            or (isinstance(loc, str) and loc.strip())
        )
        raw_links = cand.get("links")
        links: Dict[str, Any] = raw_links if isinstance(raw_links, dict) else {}
        has_links = bool(
            links.get("linkedin")
            or links.get("github")
            or links.get("portfolio")
            or profile_dict.get("linkedin_url")
            or profile_dict.get("github_url")
        )
        checks = {
            "full_name": bool(str(cand.get("full_name") or "").strip() and cand.get("full_name") != "Candidate"),
            "email": bool(str(cand.get("email") or "").strip() and "example.com" not in str(cand.get("email") or "")),
            "phone": bool(str(cand.get("phone") or "").strip()),
            "location": has_loc,
            "skills": bool(skills_core),
            "work_history": bool(wh),
            "education": bool(edu),
            "links": has_links,
        }
        missing = [k for k, ok in checks.items() if not ok]
        pct = int(round((sum(1 for ok in checks.values() if ok) / len(checks)) * 100))
        return pct, missing

    @staticmethod
    def compute_detailed_missing_fields(profile_dict: Dict[str, Any]) -> List[Dict[str, str]]:
        """Returns structured missing-field items with UI tab jump targets (never fabricating values)."""
        cand = profile_dict.get("candidate") if "candidate" in profile_dict else profile_dict
        if not isinstance(cand, dict):
            cand = {}
        raw_skills = profile_dict.get("skills")
        skills_obj: Dict[str, Any] = raw_skills if isinstance(raw_skills, dict) else {}
        skills_core = skills_obj.get("core") or profile_dict.get("all_skills") or []
        wh = profile_dict.get("work_history") or []
        edu = profile_dict.get("education") or []
        langs = cand.get("languages") or []
        loc = cand.get("location")
        has_loc = bool(
            (isinstance(loc, dict) and (loc.get("city") or loc.get("country")))
            or (isinstance(loc, str) and loc.strip())
        )
        raw_links = cand.get("links")
        links: Dict[str, Any] = raw_links if isinstance(raw_links, dict) else {}
        has_linkedin = bool(str(links.get("linkedin") or profile_dict.get("linkedin_url") or "").strip())
        raw_prefs = profile_dict.get("preferences")
        prefs: Dict[str, Any] = raw_prefs if isinstance(raw_prefs, dict) else {}
        target_markets = prefs.get("target_markets") or prefs.get("work_modes") or []
        emp_types = prefs.get("employment_types") or []
        raw_comp = cand.get("compensation")
        comp: Dict[str, Any] = raw_comp if isinstance(raw_comp, dict) else {}
        has_salary = bool(
            (comp.get("expected_salary_eur") or 0) > 0
            or (comp.get("expected_salary_usd") or 0) > 0
            or (comp.get("expected_salary_gel") or 0) > 0
        )

        rules = [
            ("full_name", "personal", "Full Name", "სახელი და გვარი", "required",
             bool(str(cand.get("full_name") or "").strip() and cand.get("full_name") != "Candidate")),
            ("email", "personal", "Email Address", "ელფოსტა", "required",
             bool(str(cand.get("email") or "").strip() and "example.com" not in str(cand.get("email") or ""))),
            ("phone", "personal", "Phone Number", "ტელეფონის ნომერი", "recommended",
             bool(str(cand.get("phone") or "").strip())),
            ("location", "personal", "City / Country", "ქალაქი / ქვეყანა", "required", has_loc),
            ("summary", "personal", "Professional Summary", "პროფესიული შეჯამება", "recommended",
             bool(str(cand.get("summary") or "").strip())),
            ("linkedin", "personal", "LinkedIn URL", "LinkedIn ბმული", "recommended", has_linkedin),
            ("languages", "personal", "Spoken Languages", "ენები და დონე", "recommended", bool(langs)),
            ("target_markets", "auth", "Target Markets (Georgia / EU / US Remote)", "სამიზნე ბაზრები (საქართველო / EU / US)", "recommended", bool(target_markets)),
            ("employment_types", "auth", "Contract / Employment Types (Full-Time / Part-Time / B2B)", "კონტრაქტის ტიპები (სრული / ნახევარი / B2B)", "recommended", bool(emp_types)),
            ("target_salary", "auth", "Target Salary / Rate Range", "სასურველი ანაზღაურება", "optional", has_salary),
            ("skills", "skills", "Verified Skills", "ვერიფიცირებული უნარები", "required", bool(skills_core)),
            ("work_history", "history", "Work Experience / Projects", "სამუშაო გამოცდილება", "required", bool(wh)),
            ("education", "education", "Education / Training", "განათლება", "recommended", bool(edu)),
        ]
        return [
            {
                "field": field,
                "tab": tab,
                "label_en": label_en,
                "label_ka": label_ka,
                "severity": severity,
            }
            for field, tab, label_en, label_ka, severity, ok in rules
            if not ok
        ]


cv_parser_service = CVParserService()
