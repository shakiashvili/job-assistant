"""Unified Telegram Bot API service: HTML alerts, chunking, instant push & bot commands (/start, /today, /interviews, /help)."""

import html as _html
import logging
import os
from typing import Any, Callable, Dict, List, Optional

import httpx
from sqlmodel import Session, col, select

logger = logging.getLogger(__name__)


def escape_telegram_html(value: Any) -> str:
    """Safely HTML-escapes dynamic text for Telegram parse_mode='HTML'."""
    return _html.escape(str(value or ""), quote=True)


def split_telegram_chunks(text: str, max_len: int = 3900) -> List[str]:
    """Splits long Telegram messages on line boundaries while staying safely under Telegram's 4096-char limit."""
    if len(text) <= max_len:
        return [text]
    chunks: List[str] = []
    cur: List[str] = []
    cur_len = 0
    for line in text.splitlines(keepends=True):
        if cur_len + len(line) > max_len and cur:
            chunks.append("".join(cur).strip())
            cur = [line]
            cur_len = len(line)
        else:
            cur.append(line)
            cur_len += len(line)
    if cur:
        chunks.append("".join(cur).strip())
    return chunks


class TelegramService:
    """Unified Telegram Bot transport for daily digests, instant alerts, interview reminders, and bot commands."""

    @staticmethod
    def get_bot_token() -> str:
        return (os.getenv("TELEGRAM_BOT_TOKEN") or "").strip()

    def is_configured(self) -> bool:
        return bool(self.get_bot_token())

    def send_message(
        self,
        chat_id: str,
        text: str,
        *,
        parse_mode: Optional[str] = "HTML",
        bot_token: Optional[str] = None,
        http_post: Optional[Callable[..., Any]] = None,
        disable_web_page_preview: bool = True,
    ) -> Dict[str, Any]:
        token = (bot_token if bot_token is not None else self.get_bot_token()).strip()
        clean_chat = str(chat_id or "").strip()
        if not token or not clean_chat:
            return {"sent": False, "reason": "telegram_not_configured", "chunks_sent": 0}
        url = f"https://api.telegram.org/bot{token}/sendMessage"
        chunks = split_telegram_chunks(text, max_len=3900)
        last_code = 0
        try:
            for chunk in chunks:
                payload: Dict[str, Any] = {
                    "chat_id": clean_chat,
                    "text": chunk,
                    "disable_web_page_preview": disable_web_page_preview,
                }
                if parse_mode:
                    payload["parse_mode"] = parse_mode
                if http_post is not None:
                    resp = http_post(url, json=payload, timeout=12.0)
                else:
                    with httpx.Client(timeout=12.0) as client:
                        resp = client.post(url, json=payload)
                last_code = int(getattr(resp, "status_code", 0) or 0)
                if last_code < 200 or last_code >= 300:
                    err_txt = str(getattr(resp, "text", "") or "")[:200]
                    logger.warning("Telegram sendMessage failed (HTTP %s): %s", last_code, err_txt)
                    return {"sent": False, "status_code": last_code, "error": err_txt, "chunks_sent": 0}
            return {"sent": True, "status_code": last_code, "chunks_sent": len(chunks), "parse_mode": parse_mode or "plain"}
        except Exception as exc:
            logger.warning("Telegram sendMessage exception: %s", exc)
            return {"sent": False, "error": str(exc)[:180], "chunks_sent": 0}

    def format_vacancy_alert(
        self,
        job: Dict[str, Any],
        *,
        language: str = "en",
        frontend_url: str = "http://localhost:5173",
    ) -> str:
        title = escape_telegram_html(job.get("title") or "Role")
        company = escape_telegram_html(job.get("company") or "Company")
        score = int(round(float(job.get("suitability_score") or job.get("match_score") or 0)))
        gap = max(0, 100 - score)
        portal = escape_telegram_html(job.get("portal") or "portal")
        salary = escape_telegram_html(job.get("salary_display") or "")
        trust = escape_telegram_html(job.get("trust_badge") or "")
        raw_url = str(job.get("url") or frontend_url).strip()
        safe_url = escape_telegram_html(raw_url)
        job_id = job.get("id") or job.get("job_id")
        tailor_href = escape_telegram_html(
            f"{frontend_url.rstrip('/')}/?tab=cv&job_id={job_id}" if job_id else frontend_url
        )
        matched = [escape_telegram_html(s) for s in (job.get("matched_skills") or [])[:5] if str(s).strip()]
        missing = [escape_telegram_html(s) for s in (job.get("missing_skills") or [])[:5] if str(s).strip()]
        gap_sum = escape_telegram_html(job.get("mismatch_gap_summary") or "")
        inferred_remote = bool(
            job.get("is_remote")
            or "remote" in str(job.get("location") or "").lower()
            or "REMOTE" in str(job.get("geo_eligibility") or "").upper()
        )
        rem_raw = str(
            job.get("remote_type") or job.get("work_mode") or ("REMOTE" if inferred_remote else "UNKNOWN")
        ).upper()
        emp_raw = str(job.get("employment_type") or ("CONTRACT_B2B" if job.get("b2b_ready") else "UNKNOWN")).upper()
        geo_raw = str(job.get("geo_eligibility") or "").strip()
        if language == "ka":
            mode_ka = {"REMOTE": "დისტანციური", "HYBRID": "ჰიბრიდული", "ONSITE": "ოფისი", "UNKNOWN": "უცნობი"}.get(rem_raw, rem_raw)
            emp_ka = {
                "CONTRACT_B2B": "კონტრაქტორი / B2B",
                "PART_TIME": "ნახევარი განაკვეთი",
                "FREELANCE": "ფრილანსი",
                "INTERNSHIP": "სტაჟირება",
                "FULL_TIME": "სრული განაკვეთი",
                "UNKNOWN": "უცნობი",
            }.get(emp_raw, emp_raw)
            work_badge = escape_telegram_html(" · ".join(p for p in (mode_ka, emp_ka, geo_raw) if p))
        else:
            mode_en = {"REMOTE": "Remote", "HYBRID": "Hybrid", "ONSITE": "Onsite"}.get(rem_raw, rem_raw.title())
            emp_en = {
                "CONTRACT_B2B": "Contractor / B2B",
                "PART_TIME": "Part-Time",
                "FREELANCE": "Freelance",
                "INTERNSHIP": "Internship",
                "FULL_TIME": "Full-Time",
            }.get(emp_raw, emp_raw.title())
            work_badge = escape_telegram_html(" · ".join(p for p in (mode_en, emp_en, geo_raw) if p))

        if language == "ka":
            lines = [
                f"🎯 <b>ახალი შესაბამისი ვაკანსია</b> — <b>{score}%</b> (ხარვეზი: {gap}%)",
                f"<b>{title}</b> @ <b>{company}</b> ({portal})",
            ]
            if work_badge:
                lines.append(f"🌍 <b>ფორმატი / კონტრაქტი:</b> {work_badge}")
            if matched:
                lines.append(f"✅ <b>თანხვედრილი უნარები:</b> {', '.join(matched)}")
            if missing:
                lines.append(f"⚠️ <b>აკლია / მოთხოვნილი:</b> {', '.join(missing)}")
            if gap_sum:
                lines.append(f"📌 <b>ანალიზი:</b> {gap_sum}")
            if salary:
                lines.append(f"💰 ანაზღაურება: {salary}")
            if trust:
                lines.append(f"🛡 სანდოობა: {trust}")
            lines.append(f"🔗 <a href=\"{safe_url}\">ვაკანსიის ნახვა</a> · <a href=\"{tailor_href}\">CV-ს მორგება</a>")
            return "\n".join(lines)
        lines = [
            f"🎯 <b>High-Match Vacancy Alert</b> — <b>{score}%</b> (Gap: {gap}%)",
            f"<b>{title}</b> @ <b>{company}</b> ({portal})",
        ]
        if work_badge:
            lines.append(f"🌍 <b>Mode / Contract:</b> {work_badge}")
        if matched:
            lines.append(f"✅ <b>Matched Skills:</b> {', '.join(matched)}")
        if missing:
            lines.append(f"⚠️ <b>Missing Skills:</b> {', '.join(missing)}")
        if gap_sum:
            lines.append(f"📌 <b>Gap Summary:</b> {gap_sum}")
        if salary:
            lines.append(f"💰 Salary: {salary}")
        if trust:
            lines.append(f"🛡 Trust: {trust}")
        lines.append(f"🔗 <a href=\"{safe_url}\">Apply</a> · <a href=\"{tailor_href}\">Tailor CV</a>")
        return "\n".join(lines)

    def send_instant_vacancy_alerts(
        self,
        chat_id: Optional[str] = None,
        jobs: Optional[List[Dict[str, Any]]] = None,
        *,
        min_score: int = 80,
        language: str = "en",
        frontend_url: str = "http://localhost:5173",
        max_alerts: int = 3,
        **kwargs: Any,
    ) -> Dict[str, Any]:
        cid = chat_id or kwargs.get("chat_id")
        j_list = jobs if jobs is not None else kwargs.get("jobs", [])
        if not cid or not self.is_configured():
            return {"sent_count": 0, "skipped": True}
        qualifying = [
            j for j in (j_list or [])
            if float(j.get("suitability_score") or j.get("match_score") or 0) >= float(min_score)
        ][:max_alerts]
        sent = 0
        for job in qualifying:
            msg = self.format_vacancy_alert(job, language=language, frontend_url=frontend_url)
            if self.send_message(cid, msg, parse_mode="HTML").get("sent"):
                sent += 1
        return {"sent_count": sent, "evaluated": len(qualifying), "skipped": False}

    def send_interview_reminder(
        self,
        *,
        chat_id: Optional[str],
        company: str,
        role: str,
        stage: str,
        when_label: str,
        lead_time_label: str = "T-24h",
        language: str = "en",
    ) -> Dict[str, Any]:
        if not chat_id or not self.is_configured():
            return {"sent": False, "skipped": True}
        c_esc = escape_telegram_html(company)
        r_esc = escape_telegram_html(role)
        s_esc = escape_telegram_html(stage)
        w_esc = escape_telegram_html(when_label)
        lt_esc = escape_telegram_html(lead_time_label)
        if language == "ka":
            text = (
                f"⏰ <b>ინტერვიუს შეხსენება ({lt_esc})</b>\n"
                f"🏢 კომპანია: <b>{c_esc}</b>\n💼 პოზიცია: <b>{r_esc}</b>\n"
                f"📌 ეტაპი: {s_esc}\n🗓 დრო: {w_esc}\n"
                "გახსენით TalentFlow AI Interview Copilot დოსიესა და STAR პასუხების გადასამოწმებლად."
            )
        else:
            text = (
                f"⏰ <b>Interview Reminder ({lt_esc})</b>\n"
                f"🏢 Company: <b>{c_esc}</b>\n💼 Role: <b>{r_esc}</b>\n"
                f"📌 Stage: {s_esc}\n🗓 When: {w_esc}\n"
                "Open TalentFlow AI Interview Copilot to review your Company Dossier &amp; STAR anchors."
            )
        return self.send_message(chat_id, text, parse_mode="HTML")

    def handle_bot_command(self, chat_id: str, command_text: str, session: Session) -> Dict[str, Any]:
        """Handles lightweight Telegram bot commands: /start, /today, /interviews, /help."""
        from ..db.models import ApplicationRecord, JobPosting, User
        from .digest_service import collect_saved_search_digest, format_digest_telegram_html

        clean_chat = str(chat_id or "").strip()
        cmd = (command_text or "").strip().split()[0].lower() if (command_text or "").strip() else "/help"
        cmd = cmd.split("@")[0]

        user = session.exec(select(User).where(col(User.telegram_chat_id) == clean_chat)).first()
        lang = (user.digest_language or user.preferred_language or "en") if user else "en"

        if cmd == "/start":
            reply = (
                f"👋 <b>TalentFlow AI Bot</b>\n"
                f"თქვენი Chat ID: <code>{escape_telegram_html(clean_chat)}</code>\n"
                "ჩასვით ეს Chat ID პროფილში ან ვაკანსიების Alerts პანელში, რათა მიიღოთ ყოველდღიური ვაკანსიები და ინტერვიუს შეხსენებები.\n"
                "ბრძანებები: /today · /interviews · /help"
                if lang == "ka"
                else f"👋 <b>Welcome to TalentFlow AI Bot!</b>\n"
                f"Your Chat ID: <code>{escape_telegram_html(clean_chat)}</code>\n"
                "Paste this Chat ID in Profile → Telegram Alerts or Discovery → Daily Alerts to link your account.\n"
                "Commands: /today · /interviews · /help"
            )
        elif cmd == "/today":
            if not user or user.id is None:
                reply = (
                    f"🔗 ეს Telegram ჩატი ჯერ არ არის მიბმული ანგარიშზე. ჩასვით Chat ID <code>{escape_telegram_html(clean_chat)}</code> TalentFlow AI-ში."
                    if lang == "ka"
                    else f"🔗 This Telegram chat is not linked yet. Paste Chat ID <code>{escape_telegram_html(clean_chat)}</code> in TalentFlow AI."
                )
            else:
                digest = collect_saved_search_digest(
                    user.id,
                    min_score_override=float(user.digest_min_score or 55.0),
                    include_all_vacancies=True,
                )
                reply = format_digest_telegram_html(digest, lang=lang)
        elif cmd == "/interviews":
            if not user or user.id is None:
                reply = f"🔗 Link Chat ID <code>{escape_telegram_html(clean_chat)}</code> in TalentFlow AI first."
            else:
                rec_rows = session.exec(
                    select(ApplicationRecord, JobPosting)
                    .join(JobPosting, col(JobPosting.id) == col(ApplicationRecord.job_posting_id), isouter=True)
                    .where(
                        col(ApplicationRecord.user_id) == user.id,
                        col(ApplicationRecord.interview_date).is_not(None),
                    )
                    .limit(8)
                ).all()
                if not rec_rows:
                    reply = (
                        "📅 დაგეგმილი ინტერვიუები ჯერ არ არის."
                        if lang == "ka"
                        else "📅 No upcoming scheduled interviews on your Kanban board yet."
                    )
                else:
                    hdr = "📅 <b>დაგეგმილი ინტერვიუები:</b>" if lang == "ka" else "📅 <b>Upcoming Scheduled Interviews:</b>"
                    rows = [
                        f"• <b>{escape_telegram_html(jp.title if jp else 'Role')}</b> @ {escape_telegram_html(jp.company if jp else 'Company')} — {escape_telegram_html(rec.interview_date.isoformat() if rec.interview_date else '')}"
                        for rec, jp in rec_rows
                    ]
                    reply = "\n".join([hdr, *rows])
        else:
            reply = (
                "🤖 <b>TalentFlow AI ბრძანებები:</b>\n/start — Chat ID-ის ნახვა\n/today — დღევანდელი ახალი ვაკანსიები\n/interviews — დაგეგმილი ინტერვიუები\n/help — დახმარება"
                if lang == "ka"
                else "🤖 <b>TalentFlow AI Bot Commands:</b>\n/start — Show your Chat ID\n/today — Today's fresh matched vacancies\n/interviews — Upcoming scheduled interviews\n/help — Show commands"
            )

        sent_res = self.send_message(clean_chat, reply, parse_mode="HTML") if self.is_configured() else {"sent": False, "skipped": True}
        return {"command": cmd, "reply_html": reply, "delivery": sent_res}


telegram_service = TelegramService()
