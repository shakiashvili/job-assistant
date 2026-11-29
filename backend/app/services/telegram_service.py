"""Telegram Bot instant vacancy push alerts & T-24h / T-30m interview reminders."""

import logging
import os
from typing import Any, Dict, List, Optional

import httpx

logger = logging.getLogger(__name__)


class TelegramService:
    """Sends opt-in Telegram instant alerts when TELEGRAM_BOT_TOKEN and user telegram_chat_id are configured."""

    @staticmethod
    def get_bot_token() -> str:
        return (os.getenv("TELEGRAM_BOT_TOKEN") or "").strip()

    def is_configured(self) -> bool:
        return bool(self.get_bot_token())

    def send_message(self, chat_id: str, text: str) -> Dict[str, Any]:
        token = self.get_bot_token()
        clean_chat = str(chat_id or "").strip()
        if not token or not clean_chat:
            return {"sent": False, "reason": "telegram_not_configured"}
        url = f"https://api.telegram.org/bot{token}/sendMessage"
        try:
            with httpx.Client(timeout=8.0) as client:
                resp = client.post(
                    url,
                    json={
                        "chat_id": clean_chat,
                        "text": text[:4000],
                        "disable_web_page_preview": True,
                    },
                )
            if resp.is_success:
                return {"sent": True, "status_code": resp.status_code}
            logger.warning("Telegram sendMessage failed (HTTP %s): %s", resp.status_code, resp.text[:200])
            return {"sent": False, "status_code": resp.status_code, "error": resp.text[:200]}
        except Exception as exc:
            logger.warning("Telegram sendMessage exception: %s", exc)
            return {"sent": False, "error": str(exc)}

    def format_vacancy_alert(
        self,
        job: Dict[str, Any],
        *,
        language: str = "en",
        frontend_url: str = "http://localhost:5173",
    ) -> str:
        title = str(job.get("title") or "Role").strip()
        company = str(job.get("company") or "Company").strip()
        score = int(round(float(job.get("suitability_score") or job.get("match_score") or 0)))
        portal = str(job.get("portal") or "portal")
        salary = str(job.get("salary_display") or "").strip()
        trust = str(job.get("trust_badge") or "").strip()
        url = str(job.get("url") or frontend_url).strip()
        if language == "ka":
            lines = [
                f"🎯 ახალი შესაბამისი ვაკანსია ({score}% match)",
                f"პოზიცია: {title}",
                f"კომპანია: {company} ({portal})",
            ]
            if salary:
                lines.append(f"ანაზღაურება: {salary}")
            if trust:
                lines.append(f"სანდოობა: {trust}")
            lines.append(f"ვაკანსია: {url}")
            lines.append(f"CV-ის მორგება: {frontend_url}")
            return "\n".join(lines)
        lines = [
            f"🎯 High-Match Vacancy Alert ({score}% match)",
            f"Role: {title}",
            f"Company: {company} ({portal})",
        ]
        if salary:
            lines.append(f"Salary: {salary}")
        if trust:
            lines.append(f"Trust: {trust}")
        lines.append(f"Posting: {url}")
        lines.append(f"Tailor CV & Apply: {frontend_url}")
        return "\n".join(lines)

    def send_instant_vacancy_alerts(
        self,
        *,
        chat_id: Optional[str],
        jobs: List[Dict[str, Any]],
        min_score: int = 80,
        language: str = "en",
        frontend_url: str = "http://localhost:5173",
        max_alerts: int = 3,
    ) -> Dict[str, Any]:
        if not chat_id or not self.is_configured():
            return {"sent_count": 0, "skipped": True}
        qualifying = [
            j for j in (jobs or [])
            if float(j.get("suitability_score") or j.get("match_score") or 0) >= float(min_score)
        ][:max_alerts]
        sent = 0
        for job in qualifying:
            msg = self.format_vacancy_alert(job, language=language, frontend_url=frontend_url)
            if self.send_message(chat_id, msg).get("sent"):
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
        if language == "ka":
            text = (
                f"⏰ ინტერვიუს შეხსენება ({lead_time_label})\n"
                f"კომპანია: {company}\nპოზიცია: {role}\nეტაპი: {stage}\nდრო: {when_label}\n"
                "გახსენით TalentFlow AI Interview Copilot მოსამზადებელი დოსიესა და STAR პასუხებისთვის."
            )
        else:
            text = (
                f"⏰ Interview Reminder ({lead_time_label})\n"
                f"Company: {company}\nRole: {role}\nStage: {stage}\nWhen: {when_label}\n"
                "Open TalentFlow AI Interview Copilot to review your Company Dossier & STAR anchors."
            )
        return self.send_message(chat_id, text)


telegram_service = TelegramService()
