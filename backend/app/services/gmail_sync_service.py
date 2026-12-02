"""Human-approved Gmail status detection and follow-up email draft service."""

import logging
import re
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote
import httpx

from ..db.models import ApplicationItem, User

logger = logging.getLogger(__name__)

_STAGE_RULES: List[Tuple[str, float, Tuple[str, ...]]] = [
    (
        "Offer",
        0.93,
        (
            "job offer", "pleased to offer", "formal offer", "offer letter", "offer of employment",
            "welcome to the team", "სამუშაო შეთავაზება", "გილოცავთ",
        ),
    ),
    (
        "Rejected",
        0.91,
        (
            "unfortunately", "not moving forward", "decided not to proceed", "other candidates",
            "regret to inform", "position has been filled", "not selected",
            "სამწუხაროდ", "ვერ გადახვედით", "სხვა კანდიდატ",
        ),
    ),
    (
        "Technical Interview",
        0.88,
        (
            "technical interview", "coding interview", "live coding", "system design",
            "engineering interview", "tech round", "ტექნიკური გასაუბრება",
        ),
    ),
    (
        "Assessment",
        0.86,
        (
            "home assignment", "take-home", "coding test", "technical assignment",
            "online assessment", "hackerrank", "codility", "ტექნიკური დავალება",
        ),
    ),
    (
        "HR Screening",
        0.85,
        (
            "interview invitation", "invite you to an interview", "schedule a call",
            "introductory call", "hr call", "screening call", "meet with our recruiter",
            "გასაუბრებაზე", "გასაუბრების დანიშვნა", "შეხვედრა",
        ),
    ),
]


_MEETING_LINK_RE = re.compile(
    r"https?://(?:meet\.google\.com/[a-z0-9\-]+|(?:[a-z0-9\-]+\.)?zoom\.us/j/[0-9A-Za-z?=&_\-]+|teams\.microsoft\.com/l/meetup-join/[^\s\"'<>]+)",
    re.IGNORECASE,
)
_INTERVIEW_DT_PATTERNS = (
    re.compile(r"\b(20\d{2}-\d{2}-\d{2})[ T](\d{1,2}:\d{2})\b"),
    re.compile(r"\b(\d{1,2}[./]\d{1,2}[./]20\d{2})\s+(?:at\s+)?(\d{1,2}:\d{2})\b", re.IGNORECASE),
    re.compile(
        r"\b((?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{1,2}(?:,?\s*20\d{2})?)\s+(?:at\s+)?(\d{1,2}:\d{2}(?:\s*[AP]M)?)\b",
        re.IGNORECASE,
    ),
)

_STAGE_TO_ROUND_TYPE = {
    "HR Screening": "HR_SCREEN",
    "Assessment": "ASSESSMENT_CASE",
    "Assessment / Case": "ASSESSMENT_CASE",
    "Technical Interview": "TECH_INTERVIEW",
    "Technical / Role Interview": "TECH_INTERVIEW",
    "Final Interview": "FINAL_ROUND",
    "Cultural Fit / Final Round": "FINAL_ROUND",
}


def extract_interview_signals(subject: str, snippet: str = "", body: str = "") -> Dict[str, Optional[str]]:
    """Extracts detected interview date/time, meeting link (Meet/Zoom/Teams), and round type from employer email text."""
    raw = f"{subject}\n{snippet}\n{body}"
    low = raw.lower()
    link_m = _MEETING_LINK_RE.search(raw)
    meeting_link = link_m.group(0).rstrip(".,);") if link_m else None

    detected_dt: Optional[str] = None
    for pat in _INTERVIEW_DT_PATTERNS:
        m = pat.search(raw)
        if m:
            detected_dt = f"{m.group(1)} {m.group(2)}".strip()
            break

    round_type: Optional[str] = None
    if any(k in low for k in ("final round", "cultural fit", "culture fit", "executive", "ფინალური")):
        round_type = "FINAL_ROUND"
    elif any(k in low for k in ("technical", "coding", "system design", "ტექნიკური")):
        round_type = "TECH_INTERVIEW"
    elif any(k in low for k in ("assessment", "case study", "take-home", "assignment", "დავალება")):
        round_type = "ASSESSMENT_CASE"
    elif any(k in low for k in ("hr", "screening", "introductory", "recruiter", "გასაუბრებ")):
        round_type = "HR_SCREEN"

    return {
        "detected_interview_datetime": detected_dt,
        "detected_meeting_link": meeting_link,
        "detected_round_type": round_type,
    }


def classify_employer_email(subject: str, snippet: str = "", body: str = "") -> Dict[str, Any]:
    """Deterministically classifies an employer reply into a Kanban stage suggestion + interview signals."""
    haystack = f"{subject}\n{snippet}\n{body}".lower()
    signals = extract_interview_signals(subject, snippet, body)
    if any(k in haystack for k in ("final round", "cultural fit", "culture interview", "ფინალური გასაუბრება")):
        return {
            "suggested_status": "Cultural Fit / Final Round",
            "confidence": 0.89,
            "matched_signal": "final_round",
            **signals,
        }
    for stage, confidence, markers in _STAGE_RULES:
        for marker in markers:
            if marker in haystack:
                return {
                    "suggested_status": stage,
                    "confidence": confidence,
                    "matched_signal": marker,
                    "detected_round_type": signals["detected_round_type"] or _STAGE_TO_ROUND_TYPE.get(stage),
                    "detected_interview_datetime": signals["detected_interview_datetime"],
                    "detected_meeting_link": signals["detected_meeting_link"],
                }
    return {"suggested_status": None, "confidence": 0.0, "matched_signal": "", **signals}


def _normalize_company_tokens(name: str) -> List[str]:
    clean = re.sub(r"[^a-z0-9\u10A0-\u10FF]+", " ", (name or "").lower()).strip()
    stop = {"ltd", "llc", "inc", "corp", "bank", "group", "georgia", "company", "hiring", "technologies", "tech"}
    return [t for t in clean.split() if len(t) >= 3 and t not in stop]


def _message_matches_application(msg: Dict[str, Any], app: ApplicationItem) -> bool:
    sender = str(msg.get("from") or "").lower()
    subject = str(msg.get("subject") or "").lower()
    snippet = str(msg.get("snippet") or "").lower()
    combined = f"{sender} {subject} {snippet}"

    rec_email = str(getattr(app, "recruiter_email", None) or "").strip().lower()
    if rec_email and rec_email in sender:
        return True

    comp_clean = (app.company or "").strip().lower()
    if len(comp_clean) >= 4 and comp_clean in combined:
        return True

    tokens = _normalize_company_tokens(app.company or "")
    return any(tok in sender or tok in subject for tok in tokens)


def _refresh_google_access_token(
    oauth_token: Dict[str, Any],
    user: Optional[User] = None,
) -> Optional[str]:
    """Refreshes an expired Google OAuth access token via refresh_token and persists it to DB."""
    from ..config import GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET

    refresh_tok = str(oauth_token.get("refresh_token") or "").strip()
    if not refresh_tok or not GOOGLE_CLIENT_ID or not GOOGLE_CLIENT_SECRET:
        return None
    try:
        with httpx.Client(timeout=10.0) as client:
            resp = client.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "client_id": GOOGLE_CLIENT_ID,
                    "client_secret": GOOGLE_CLIENT_SECRET,
                    "refresh_token": refresh_tok,
                    "grant_type": "refresh_token",
                },
            )
            if resp.status_code != 200:
                return None
            refreshed = resp.json()
            new_access = str(refreshed.get("access_token") or "").strip()
            if not new_access:
                return None
            oauth_token["access_token"] = new_access
            if user is not None and user.id is not None:
                from sqlmodel import Session
                from ..db.database import engine

                updated = dict(user.gmail_oauth_token or {})
                updated["access_token"] = new_access
                user.gmail_oauth_token = updated
                with Session(engine) as db:
                    db_u = db.get(User, user.id)
                    if db_u:
                        db_u.gmail_oauth_token = updated
                        db.add(db_u)
                        db.commit()
            return new_access
    except Exception as exc:
        logger.debug("Google OAuth access token refresh skipped: %s", exc)
        return None


def fetch_recent_gmail_messages(
    oauth_token: Optional[Dict[str, Any]],
    max_results: int = 20,
    *,
    user: Optional[User] = None,
) -> List[Dict[str, Any]]:
    """Fetches recent Gmail inbox message headers & snippets, automatically refreshing expired OAuth tokens."""
    if not isinstance(oauth_token, dict) or not oauth_token.get("access_token"):
        return []
    tok_copy = dict(oauth_token)
    access_token = str(tok_copy["access_token"]).strip()
    headers = {"Authorization": f"Bearer {access_token}"}
    out: List[Dict[str, Any]] = []
    try:
        with httpx.Client(timeout=12.0) as client:
            list_resp = client.get(
                "https://gmail.googleapis.com/gmail/v1/users/me/messages",
                params={"maxResults": min(max_results, 30), "q": "newer_than:30d"},
                headers=headers,
            )
            if list_resp.status_code == 401:
                new_tok = _refresh_google_access_token(tok_copy, user=user)
                if new_tok:
                    headers = {"Authorization": f"Bearer {new_tok}"}
                    list_resp = client.get(
                        "https://gmail.googleapis.com/gmail/v1/users/me/messages",
                        params={"maxResults": min(max_results, 30), "q": "newer_than:30d"},
                        headers=headers,
                    )
            if list_resp.status_code != 200:
                return []
            ids = [m.get("id") for m in (list_resp.json().get("messages") or []) if m.get("id")]
            for msg_id in ids[:max_results]:
                detail = client.get(
                    f"https://gmail.googleapis.com/gmail/v1/users/me/messages/{msg_id}",
                    params={"format": "metadata", "metadataHeaders": ["From", "Subject", "Date"]},
                    headers=headers,
                )
                if detail.status_code != 200:
                    continue
                payload = detail.json()
                hdrs = {
                    h.get("name", "").lower(): h.get("value", "")
                    for h in ((payload.get("payload") or {}).get("headers") or [])
                }
                out.append({
                    "id": msg_id,
                    "from": hdrs.get("from", ""),
                    "subject": hdrs.get("subject", ""),
                    "date": hdrs.get("date", ""),
                    "snippet": payload.get("snippet", ""),
                })
    except Exception as exc:
        logger.warning("Gmail inbox metadata sync skipped: %s", exc)
    return out


def build_status_suggestions(
    applications: List[ApplicationItem],
    messages: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Matches employer email messages to tracked applications and emits human-reviewable stage suggestions."""
    suggestions: List[Dict[str, Any]] = []
    seen_app_ids: set[str] = set()
    for msg in messages:
        cls = classify_employer_email(
            subject=str(msg.get("subject") or ""),
            snippet=str(msg.get("snippet") or ""),
            body=str(msg.get("body") or ""),
        )
        suggested = cls["suggested_status"]
        if not suggested:
            continue
        for app in applications:
            if app.id in seen_app_ids or app.status == suggested:
                continue
            if _message_matches_application(msg, app):
                seen_app_ids.add(app.id)
                suggestions.append({
                    "application_id": app.id,
                    "company": app.company,
                    "role": app.role,
                    "current_status": app.status,
                    "suggested_status": suggested,
                    "confidence": cls["confidence"],
                    "matched_signal": cls["matched_signal"],
                    "detected_interview_datetime": cls.get("detected_interview_datetime"),
                    "detected_round_type": cls.get("detected_round_type"),
                    "detected_meeting_link": cls.get("detected_meeting_link"),
                    "email_subject": str(msg.get("subject") or "")[:180],
                    "email_from": str(msg.get("from") or "")[:120],
                    "email_snippet": str(msg.get("snippet") or "")[:240],
                })
                break
    return suggestions


def build_followup_email_draft(
    app: ApplicationItem,
    user: User,
    *,
    days_since_applied: int = 5,
    language: str = "en",
) -> Dict[str, Any]:
    """Generates a polite, concise follow-up email draft and pre-filled Gmail compose URL."""
    cand_name = (user.full_name or "Candidate").strip()
    recipient = (app.recruiter_email or "").strip()
    if language == "ka":
        subject = f"განაცხადის სტატუსის დაზუსტება: {app.role} — {cand_name}"
        body = (
            f"მოგესალმებით, {app.company}-ის გუნდს,\n\n"
            f"დაახლოებით {days_since_applied} დღის წინ გამოვაგზავნე განაცხადი „{app.role}“ პოზიციაზე. "
            f"კვლავ ძალიან დაინტერესებული ვარ თქვენს გუნდში ჩართვით და სიამოვნებით მოგაწვდით დამატებით ინფორმაციას საჭიროების შემთხვევაში.\n\n"
            f"მადლობა დროისთვის!\n\nპატივისცემით,\n{cand_name}"
        )
    else:
        subject = f"Following up: {app.role} Application — {cand_name}"
        body = (
            f"Dear {app.company} Hiring Team,\n\n"
            f"I hope you are having a good week. I applied for the {app.role} position about {days_since_applied} days ago "
            f"and wanted to briefly reaffirm my interest in contributing to your team.\n\n"
            f"Please let me know if I can share any additional details or work samples to support your review.\n\n"
            f"Best regards,\n{cand_name}"
        )
    compose_url = (
        "https://mail.google.com/mail/?view=cm&fs=1"
        f"&to={quote(recipient)}"
        f"&su={quote(subject)}"
        f"&body={quote(body)}"
    )
    return {
        "application_id": app.id,
        "recipient_email": recipient,
        "subject": subject,
        "body_text": body,
        "gmail_compose_url": compose_url,
        "recommended_cadence_days": days_since_applied,
    }


def build_rejection_feedback_draft(
    app: ApplicationItem,
    user: User,
    *,
    stage: str = "Interview",
    language: str = "en",
) -> Dict[str, Any]:
    """Generates a polite post-rejection feedback request email in EN or KA."""
    cand_name = (user.full_name or "Candidate").strip()
    recipient = (app.recruiter_email or "").strip()
    if language == "ka":
        subject = f"მადლობა და უკუკავშირის თხოვნა: {app.role} — {cand_name}"
        body = (
            f"მოგესალმებით, {app.company}-ის გუნდს,\n\n"
            f"მადლობა დროისა და „{app.role}“ პოზიციაზე განხილვისთვის ({stage} ეტაპი). "
            f"მიუხედავად იმისა, რომ ამ ეტაპზე თანამშრომლობა ვერ შედგა, ძალიან დავაფასებდი 1–2 მოკლე რჩევას, "
            f"რომელი უნარების ან გამოცდილების გაძლიერება დამეხმარება მომავალში მსგავს როლებზე.\n\n"
            f"წარმატებებს გისურვებთ!\n\nპატივისცემით,\n{cand_name}"
        )
    else:
        subject = f"Thank you & brief feedback request — {app.role} ({cand_name})"
        body = (
            f"Dear {app.company} Hiring Team,\n\n"
            f"Thank you for taking the time to review my candidacy for the {app.role} role ({stage}). "
            f"While I am disappointed we will not be moving forward right now, I remain very impressed by your team. "
            f"If you have a brief moment, I would greatly appreciate 1–2 lines of feedback on any skills or areas I could strengthen for future roles.\n\n"
            f"Wishing you a smooth hiring process,\n{cand_name}"
        )
    compose_url = (
        f"https://mail.google.com/mail/?view=cm&fs=1&to={quote(recipient)}&su={quote(subject)}&body={quote(body)}"
    )
    return {
        "application_id": app.id,
        "recipient_email": recipient,
        "subject": subject,
        "body_text": body,
        "gmail_compose_url": compose_url,
    }


def build_offer_counter_draft(
    app: ApplicationItem,
    user: User,
    *,
    offered_salary: str = "",
    target_salary: str = "",
    rationale: str = "",
    language: str = "en",
) -> Dict[str, Any]:
    """Generates a polite, grounded salary counter-offer / negotiation email draft in EN or KA."""
    cand_name = (user.full_name or "Candidate").strip()
    recipient = (app.recruiter_email or "").strip()
    offer_str = offered_salary or app.salary_offered or "the proposed package"
    target_str = target_salary or app.salary_expected or "a revised compensation level"
    extra_reason = rationale.strip()
    if language == "ka":
        subject = f"შეთავაზების განხილვა: {app.role} — {cand_name}"
        reason_line = f" {extra_reason}" if extra_reason else ""
        body = (
            f"მოგესალმებით, {app.company}-ის გუნდს,\n\n"
            f"დიდი მადლობა „{app.role}“ პოზიციაზე შეთავაზებისთვის ({offer_str})! ძალიან მოხარული ვარ თქვენს გუნდში ჩართვის შესაძლებლობით.\n\n"
            f"ბაზრის დიაპაზონისა და როლის პასუხისმგებლობების გათვალისწინებით,{reason_line} "
            f"მაინტერესებს, თუ არსებობს მოქნილობა ანაზღაურების {target_str}-მდე გადახედვის მიმართულებით. "
            f"სიამოვნებით განვიხილავ დეტალებს მოკლე ზარზე.\n\nპატივისცემით,\n{cand_name}"
        )
    else:
        subject = f"Offer Discussion — {app.role} ({cand_name})"
        reason_line = f" {extra_reason}" if extra_reason else ""
        body = (
            f"Dear {app.company} Hiring Team,\n\n"
            f"Thank you very much for extending the offer for the {app.role} position ({offer_str}) — I am genuinely excited about joining the team.\n\n"
            f"After reviewing the full scope of the role and current market benchmarks,{reason_line} "
            f"I wanted to ask if there is flexibility to adjust the base compensation closer to {target_str}. "
            f"I would be happy to jump on a brief call to align on the final details.\n\n"
            f"Warm regards,\n{cand_name}"
        )
    compose_url = (
        f"https://mail.google.com/mail/?view=cm&fs=1&to={quote(recipient)}&su={quote(subject)}&body={quote(body)}"
    )
    return {
        "application_id": app.id,
        "recipient_email": recipient,
        "subject": subject,
        "body_text": body,
        "gmail_compose_url": compose_url,
    }
