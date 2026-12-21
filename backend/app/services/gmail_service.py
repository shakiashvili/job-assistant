import base64
import email.mime.application
import email.mime.multipart
import email.mime.text
import imaplib
import logging
from hashlib import sha256
import re
import smtplib
import ssl
import time
from pathlib import Path
from typing import Optional, Dict, Any, Tuple, List
from urllib.parse import urlencode

from ..config import (
    GOOGLE_CLIENT_ID,
    GOOGLE_CLIENT_SECRET,
    GOOGLE_REDIRECT_URI,
    GENERATED_RESUMES_DIR,
    get_email_delivery_config,
    get_smtp_config,
)
from ..db.document_repository import resolve_owned_generated_document, user_generated_resumes_dir
from ..db.models import User
from .crypto_service import mask_email
from datetime import UTC

logger = logging.getLogger(__name__)

GMAIL_SCOPES = [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.compose",
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/calendar.events",
    "https://www.googleapis.com/auth/userinfo.email",
]
GOOGLE_WORKSPACE_SCOPES = GMAIL_SCOPES


def _persist_refreshed_google_token(user: Optional[User], creds: Any) -> None:
    """Persists refreshed Google OAuth access_token and expiry back into the user's DB record."""
    if not user or user.id is None or not getattr(creds, "token", None):
        return
    try:
        from sqlmodel import Session
        from ..db.database import engine

        updated_tok = dict(user.gmail_oauth_token or {})
        updated_tok["access_token"] = creds.token
        if getattr(creds, "refresh_token", None):
            updated_tok["refresh_token"] = creds.refresh_token
        if getattr(creds, "expiry", None):
            updated_tok["expiry"] = creds.expiry.isoformat()
        user.gmail_oauth_token = updated_tok
        with Session(engine) as db:
            db_user = db.get(User, user.id)
            if db_user:
                db_user.gmail_oauth_token = updated_tok
                db.add(db_user)
                db.commit()
    except Exception as exc:
        logger.debug("Could not persist refreshed Google OAuth token: %s", exc)


class GmailService:
    """
    Manages Google OAuth2 flow, RFC 2822 MIME email preparation, and Gmail API draft/send dispatch.
    """

    @staticmethod
    def _resolve_safe_attachment_path(fpath: Optional[str], user_id: Optional[int] = None) -> Optional[Path]:
        """Restricts outbound email/draft attachments strictly to files owned by user_id (or root dir when unauthenticated)."""
        if not fpath or "\x00" in str(fpath):
            return None
        raw = Path(str(fpath).strip())
        if user_id is not None:
            user_dir = user_generated_resumes_dir(user_id)
            candidate = raw.resolve() if raw.is_absolute() else (user_dir / raw.name).resolve()
            if candidate.is_relative_to(user_dir) and candidate.is_file():
                owned, _ = resolve_owned_generated_document(candidate.name, user_id=user_id, is_guest=False)
                if owned is not None or candidate.parent == user_dir:
                    return candidate
            logger.warning("Blocked or missing user-scoped email attachment %s for user_id=%s", fpath, user_id)
            return None

        gen_root = GENERATED_RESUMES_DIR.resolve()
        candidate = raw.resolve() if raw.is_absolute() else (gen_root / raw.name).resolve()
        if candidate.parent != gen_root or not candidate.is_relative_to(gen_root) or not candidate.is_file():
            logger.warning("Blocked or missing email attachment path outside generated resumes dir: %s", fpath)
            return None
        return candidate

    def is_configured(self) -> bool:
        return bool(GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET)

    def get_authorization_url(self, state: str) -> str:
        """Returns the real Google OAuth 2.0 consent URL using configured GCP credentials."""
        if not self.is_configured():
            raise ValueError(
                "Google OAuth credentials (GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET) are not configured."
            )

        params = {
            "client_id": GOOGLE_CLIENT_ID,
            "redirect_uri": GOOGLE_REDIRECT_URI,
            "response_type": "code",
            "scope": " ".join(GMAIL_SCOPES),
            "access_type": "offline",
            "prompt": "consent",
            "state": state,
        }
        return f"https://accounts.google.com/o/oauth2/v2/auth?{urlencode(params)}"

    def exchange_code_for_token(self, code: str) -> Dict[str, Any]:
        """Exchanges an authorization code for real Google OAuth tokens."""
        if not self.is_configured():
            return {"error": "Google OAuth credentials are not configured on the server."}

        try:
            import httpx

            token_url = "https://oauth2.googleapis.com/token"
            data = {
                "code": code,
                "client_id": GOOGLE_CLIENT_ID,
                "client_secret": GOOGLE_CLIENT_SECRET,
                "redirect_uri": GOOGLE_REDIRECT_URI,
                "grant_type": "authorization_code",
            }
            res = httpx.post(token_url, data=data, timeout=10.0)
            if res.is_success:
                return res.json()
            logger.error("Google token exchange failed (HTTP %s): %s", res.status_code, res.text[:300])
            return {"error": res.text}
        except Exception as e:
            logger.error("Exception during Google token exchange: %s", e)
            return {"error": str(e)}

    def build_mime_message(
        self,
        sender_email: str,
        to_email: str,
        subject: str,
        body_text: str,
        pdf_path: Optional[str] = None,
        attachment_paths: Optional[List[str]] = None,
        user_id: Optional[int] = None,
    ) -> email.mime.multipart.MIMEMultipart:
        """Constructs an RFC 2822 compliant MIME message with Word (.docx) / PDF resume attachments."""
        msg = email.mime.multipart.MIMEMultipart()
        if sender_email:
            msg["From"] = sender_email
        if to_email:
            msg["To"] = to_email
        msg["Subject"] = subject

        # Attach text body
        msg.attach(email.mime.text.MIMEText(body_text, "plain", "utf-8"))

        all_files: List[str] = []
        if pdf_path:
            all_files.append(pdf_path)
        if attachment_paths:
            for ap in attachment_paths:
                if ap and ap not in all_files:
                    all_files.append(ap)

        for fpath in all_files:
            p = self._resolve_safe_attachment_path(fpath, user_id=user_id)
            if p is not None:
                with open(p, "rb") as f:
                    ext = p.suffix.lower()
                    subtype = "pdf" if ext == ".pdf" else (
                        "vnd.openxmlformats-officedocument.wordprocessingml.document" if ext == ".docx" else "octet-stream"
                    )
                    part = email.mime.application.MIMEApplication(f.read(), _subtype=subtype)
                    part.add_header("Content-Disposition", "attachment", filename=p.name)
                    msg.attach(part)
                logger.info(f"Attached resume '{p.name}' to outgoing MIME email.")
            else:
                logger.warning(f"Resume attachment '{fpath}' rejected or not found inside generated resumes directory; skipping.")

        return msg

    def _find_gmail_drafts_mailbox(self, imap_conn: imaplib.IMAP4_SSL) -> str:
        """Detects the localized Gmail Drafts IMAP mailbox (handles [Gmail]/Drafts, [Google Mail]/Drafts, etc.)."""
        try:
            status, boxes = imap_conn.list()
            if status == "OK" and boxes:
                for raw in boxes:
                    line = raw.decode("utf-8", errors="ignore") if isinstance(raw, bytes) else str(raw)
                    if "\\Drafts" in line:
                        m = re.search(r'"([^"]+)"\s*$', line)
                        if m:
                            return f'"{m.group(1)}"' if " " in m.group(1) else m.group(1)
                        last_tok = line.strip().split()[-1]
                        if last_tok:
                            return last_tok
        except Exception as e:
            logger.debug(f"IMAP LIST fallback: {e}")
        return '"[Gmail]/Drafts"'

    def _build_gmail_api_client(self, user: Optional[User]):
        """Builds an authenticated Google Gmail API v1 client if the user has a live OAuth token."""
        if not (user and user.gmail_oauth_token and not user.gmail_oauth_token.get("simulated") and self.is_configured()):
            return None
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build

        td = user.gmail_oauth_token
        creds = Credentials(
            token=td.get("access_token"),
            refresh_token=td.get("refresh_token"),
            token_uri="https://oauth2.googleapis.com/token",
            client_id=GOOGLE_CLIENT_ID,
            client_secret=GOOGLE_CLIENT_SECRET,
            scopes=GMAIL_SCOPES,
        )
        return build("gmail", "v1", credentials=creds)

    def draft_signature(self, user_id: int | None, job_id: int, recipient: str, subject: str,
                        body: str, paths: List[str]) -> str:
        """Ignore volatile PDF timestamps and DOCX ZIP metadata when comparing regenerated CVs."""
        from zipfile import ZipFile
        from pypdf import PdfReader
        import json
        parts = [str(user_id), str(job_id), recipient, subject, body]
        for raw in paths:
            path = self._resolve_safe_attachment_path(raw, user_id=user_id)
            if path is None:
                return ""
            try:
                if path.suffix.lower() == ".pdf":
                    content = "\f".join(page.extract_text() for page in PdfReader(str(path)).pages).encode()
                    if not content.strip():
                        content = path.read_bytes()
                elif path.suffix.lower() == ".docx":
                    with ZipFile(path) as document:
                        content = b"".join(document.read(k) for k in sorted(document.namelist()) if k.startswith("word/"))
                else:
                    content = path.read_bytes()
            except Exception:
                content = path.read_bytes()
            parts.extend([path.suffix, sha256(content).hexdigest()])
        return sha256(json.dumps(parts).encode()).hexdigest()

    def create_gmail_draft(
        self,
        recipient_email: str,
        subject: str,
        body_text: str,
        attachment_paths: Optional[List[str]] = None,
        user: Optional[User] = None,
    ) -> Dict[str, Any]:
        """
        Creates a real Gmail Draft WITH the tailored .docx/.pdf resume already attached inside Gmail Drafts!
        1. Uses Gmail API drafts().create if Google OAuth token is connected.
        2. Uses Gmail IMAP (imap.gmail.com:993) with GMAIL_USER + GMAIL_APP_PASSWORD from backend/.env.
        Returns {draft_created, attached_files, drafts_url, mode_used, error}.
        """
        resolved_files: List[str] = []
        uid = user.id if user else None
        for fpath in (attachment_paths or []):
            p = self._resolve_safe_attachment_path(fpath, user_id=uid)
            if p is not None:
                resolved_files.append(str(p))

        if len(resolved_files) != len(attachment_paths or []):
            return {"draft_created": False, "attached_files": [], "mode_used": "missing_attachment",
                    "error": "An attachment is unavailable. Regenerate the CV before drafting."}

        # Path 1: Connected Google OAuth API
        if user and user.gmail_oauth_token and not user.gmail_oauth_token.get("simulated") and self.is_configured():
            try:
                service = self._build_gmail_api_client(user)
                if service is not None:
                    mime_msg = self.build_mime_message(
                        sender_email=user.email,
                        to_email=recipient_email,
                        subject=subject,
                        body_text=body_text,
                        attachment_paths=resolved_files,
                        user_id=uid,
                    )
                    raw_b64 = base64.urlsafe_b64encode(mime_msg.as_bytes()).decode("utf-8")
                    draft = service.users().drafts().create(userId="me", body={"message": {"raw": raw_b64}}).execute()
                    return {
                        "draft_created": True,
                        "draft_id": draft.get("id"),
                        "attached_files": [Path(x).name for x in resolved_files],
                        "drafts_url": "https://mail.google.com/mail/u/0/#drafts",
                        "mode_used": "gmail_oauth_api",
                        "error": None,
                    }
            except Exception:
                logger.warning("Gmail draft outcome unconfirmed")
                return {"draft_created": False, "attached_files": [], "mode_used": "uncertain",
                        "error": "Check Gmail Drafts before retrying. Creation was not confirmed."}

        # Path 2: Gmail IMAP (uses the same GMAIL_USER + GMAIL_APP_PASSWORD as SMTP)
        cfg = get_smtp_config()
        if not cfg.get("configured"):
            return {
                "draft_created": False,
                "draft_id": None,
                "attached_files": [Path(x).name for x in resolved_files],
                "drafts_url": None,
                "mode_used": "browser_compose_fallback",
                "error": "GMAIL_USER / GMAIL_APP_PASSWORD not configured in backend/.env; opened compose window with CV downloaded.",
            }

        sender_addr = cfg["user"]
        mime_msg = self.build_mime_message(
            sender_email=sender_addr,
            to_email=recipient_email,
            subject=subject,
            body_text=body_text,
            attachment_paths=resolved_files,
            user_id=uid,
        )
        try:
            ctx = ssl.create_default_context()
            with imaplib.IMAP4_SSL("imap.gmail.com", 993, ssl_context=ctx, timeout=14) as imap_conn:
                imap_conn.login(cfg["user"], cfg["password"])
                drafts_box = self._find_gmail_drafts_mailbox(imap_conn)
                res_status, res_data = imap_conn.append(
                    drafts_box,
                    "\\Draft",
                    imaplib.Time2Internaldate(time.time()),
                    mime_msg.as_bytes(),
                )
                if res_status != "OK":
                    raise RuntimeError(f"IMAP APPEND returned {res_status}: {res_data}")
            logger.info(f"Created real Gmail Draft via IMAP with attachments {[Path(x).name for x in resolved_files]} for {mask_email(sender_addr)}.")
            return {
                "draft_created": True,
                "draft_id": "imap-draft",
                "attached_files": [Path(x).name for x in resolved_files],
                "drafts_url": "https://mail.google.com/mail/u/0/#drafts",
                "mode_used": "gmail_imap_drafts",
                "error": None,
            }
        except imaplib.IMAP4.error as ie:
            err = f"Gmail IMAP rejected credentials or IMAP is disabled in Gmail settings: {ie}"
            logger.warning(err)
            return {
                "draft_created": False,
                "draft_id": None,
                "attached_files": [Path(x).name for x in resolved_files],
                "drafts_url": None,
                "mode_used": "browser_compose_fallback",
                "error": err,
            }
        except Exception as e:
            err = f"Gmail IMAP draft creation error: {e}"
            logger.warning(err)
            return {
                "draft_created": False,
                "draft_id": None,
                "attached_files": [Path(x).name for x in resolved_files],
                "drafts_url": None,
                "mode_used": "browser_compose_fallback",
                "error": err,
            }

    def dispatch_email(
        self,
        user: User,
        recipient_email: str,
        subject: str,
        body_text: str,
        pdf_path: Optional[str] = None,
        mode: str = "draft",  # "draft" or "send"
        html_body: Optional[str] = None,
        reviewed_hash: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Dispatch reviewed MIME content or return a downloadable draft.
        """
        mime_msg = self.build_mime_message(
            sender_email=user.email,
            to_email=recipient_email,
            subject=subject,
            body_text=body_text,
            pdf_path=pdf_path,
            user_id=user.id,
        )
        raw_base64 = base64.urlsafe_b64encode(mime_msg.as_bytes()).decode("utf-8")

        attached = next((part.get_filename() for part in mime_msg.walk() if part.get_content_disposition() == "attachment"), None)
        receipt = {"pdf_attached": bool(attached), "attached_filename": attached}
        if pdf_path and not attached:
            return {"status": "attachment_missing", "mode": mode, "recipient": recipient_email,
                    "action": "Selected CV unavailable. Reattach it before submitting.", **receipt}
        if reviewed_hash is not None:
            actual = next((sha256(part.get_payload(decode=True)).hexdigest() for part in mime_msg.walk()
                           if part.get_content_disposition() == "attachment"), "")
            if actual != reviewed_hash:
                return {"status": "changed", "mode": mode, "recipient": recipient_email,
                        "action": "Attachment changed. Review the application again."}
        token_data = user.gmail_oauth_token
        # If user has a live Google access token and credentials are valid, invoke Google API
        if token_data and not token_data.get("simulated") and self.is_configured():
            try:
                service = self._build_gmail_api_client(user)
                if service is None:
                    raise RuntimeError("OAuth Gmail client unavailable")

                if mode == "send":
                    sent = service.users().messages().send(userId="me", body={"raw": raw_base64}).execute()
                    if not sent.get("id"):
                        raise RuntimeError("Missing Gmail message ID")
                    return {
                        "status": "success",
                        "mode": "send",
                        "channel": "gmail_oauth",
                        "message_id": sent.get("id"),
                        "thread_id": sent.get("threadId"),
                        "recipient": recipient_email,
                        "subject": subject,
                        **receipt,
                    }
                else:
                    draft = service.users().drafts().create(userId="me", body={"message": {"raw": raw_base64}}).execute()
                    if not draft.get("id"):
                        raise RuntimeError("Missing Gmail draft ID")
                    return {
                        "status": "success",
                        "mode": "draft",
                        "draft_id": draft.get("id"),
                        "recipient": recipient_email,
                        "subject": subject,
                        **receipt,
                    }
            except Exception:
                logger.warning("Gmail operation could not be confirmed")
                if mode == "send":
                    return {"status": "unconfirmed", "mode": mode, "recipient": recipient_email,
                            "action": "Delivery unconfirmed. Check Sent before retrying.", **receipt}

        # Try live SMTP fallback when mode == "send" and SMTP credentials are configured
        smtp_cfg = get_smtp_config()
        if mode == "send" and smtp_cfg["configured"]:
            ok, detail = self.send_email_smtp(
                to_email=recipient_email,
                subject=subject,
                body_text=body_text,
                html_body=html_body,
                pdf_path=pdf_path,
                user_id=user.id,
                **({"reviewed_message": mime_msg} if reviewed_hash is not None else {}),
            )
            if ok:
                return {
                    "status": "success",
                    "mode": "send",
                    "action": "Dispatched via Gmail SMTP",
                    "recipient": recipient_email,
                    "subject": subject,
                    **receipt,
                    "gmail_account": smtp_cfg["from_email"],
                    "simulated": False,
                    "note": detail,
                }

            return {"status": "unconfirmed", "mode": mode, "recipient": recipient_email,
                    "action": "SMTP delivery unconfirmed. Check Sent before retrying.", **receipt}

        # Build downloadable RFC 2822 .eml draft file so user can open directly in any mail client with CV attached
        import uuid
        eml_filename = f"application_{uuid.uuid4().hex[:8]}.eml"
        user_dir = user_generated_resumes_dir(user.id)
        eml_path = user_dir / eml_filename
        eml_path.write_bytes(mime_msg.as_bytes())
        return {
            "status": "needs_transport",
            "mode": mode,
            "action": "Prepared Downloadable .eml Draft (Configure Gmail OAuth or SMTP App Password for 1-Click Send)",
            "recipient": recipient_email,
            "subject": subject,
            **receipt,
            "eml_filename": eml_filename,
            "eml_url": f"/api/resumes/generated/{eml_filename}",
            "gmail_account": user.email,
            "message_size_bytes": len(raw_base64),
            "simulated": False,
            "note": (
                "Download the prepared .eml file and review its attachments "
                "or connect Gmail OAuth / SMTP App Password to send directly."
            ),
        }

    @staticmethod
    def _smtp_execute(host: str, port: int, user: str, password: str, msg=None) -> None:
        ctx = ssl.create_default_context()
        if port == 465:
            with smtplib.SMTP_SSL(host, port, context=ctx, timeout=12) as server:
                server.login(user, password)
                if msg is not None:
                    server.send_message(msg)
        else:
            with smtplib.SMTP(host, port, timeout=12) as server:
                server.ehlo()
                server.starttls(context=ctx)
                server.ehlo()
                server.login(user, password)
                if msg is not None:
                    server.send_message(msg)

    def verify_smtp_credentials(
        self,
        user: str,
        password: str,
        host: str = "smtp.gmail.com",
        port: int = 465,
    ) -> Tuple[bool, str]:
        """Tests live SMTP authentication against Gmail without persisting anything if rejected."""
        clean_user = (user or "").strip()
        clean_pass = (password or "").replace(" ", "").strip()
        if not clean_user or "@" not in clean_user or len(clean_pass) < 8:
            return False, "Provide a valid Gmail address and 16-character Google App Password."
        try:
            self._smtp_execute(host, port, clean_user, clean_pass)
            return True, f"Authenticated SMTP sender {mask_email(clean_user)}."
        except smtplib.SMTPAuthenticationError:
            return False, "Gmail rejected the email or App Password. Make sure 2FA is enabled and use a 16-character Google App Password."
        except Exception as e:
            return False, f"Could not connect to {host}:{port}: {e}"

    def send_email_smtp(
        self,
        to_email: str,
        subject: str,
        body_text: str,
        html_body: Optional[str] = None,
        pdf_path: Optional[str] = None,
        user_id: Optional[int] = None,
        reviewed_message: Optional[email.mime.multipart.MIMEMultipart] = None,
    ) -> tuple[bool, str]:
        """Sends a real email via Gmail / SMTP (SSL on 465 or STARTTLS on 587)."""
        cfg = get_smtp_config()
        if not cfg["configured"]:
            return False, "SMTP not configured (missing GMAIL_USER / GMAIL_APP_PASSWORD in backend/.env)"

        msg = email.mime.multipart.MIMEMultipart("alternative" if html_body and not pdf_path else "mixed")
        msg["From"] = f"TalentFlow AI <{cfg['from_email']}>"
        msg["To"] = to_email
        msg["Subject"] = subject

        if html_body and not pdf_path:
            msg.attach(email.mime.text.MIMEText(body_text, "plain", "utf-8"))
            msg.attach(email.mime.text.MIMEText(html_body, "html", "utf-8"))
        elif html_body and pdf_path:
            alt = email.mime.multipart.MIMEMultipart("alternative")
            alt.attach(email.mime.text.MIMEText(body_text, "plain", "utf-8"))
            alt.attach(email.mime.text.MIMEText(html_body, "html", "utf-8"))
            msg.attach(alt)
        else:
            msg.attach(email.mime.text.MIMEText(body_text, "plain", "utf-8"))

        if reviewed_message is not None:
            msg = reviewed_message
            msg.replace_header("From", f"TalentFlow AI <{cfg['from_email']}>")
        elif pdf_path and (p := self._resolve_safe_attachment_path(pdf_path, user_id=user_id)):
            with open(p, "rb") as f:
                part = email.mime.application.MIMEApplication(f.read(), _subtype="pdf")
                part.add_header("Content-Disposition", "attachment", filename=p.name)
                msg.attach(part)

        try:
            self._smtp_execute(cfg["host"], cfg["port"], cfg["user"], cfg["password"], msg=msg)
            logger.info(f"SMTP email successfully sent to {mask_email(to_email)} via {cfg['host']}:{cfg['port']}")
            return True, f"Sent to {mask_email(to_email)} via {cfg['host']}"
        except smtplib.SMTPAuthenticationError as e:
            err = f"Gmail SMTP authentication rejected (check GMAIL_USER & 16-char App Password): {e}"
            logger.error(err)
            return False, err
        except Exception as e:
            err = f"SMTP delivery error: {e}"
            logger.error(err)
            return False, err

    def _send_https_email(self, provider: str, url: str, api_key: str, payload: Dict[str, Any], to_email: str) -> Tuple[bool, str]:
        try:
            import httpx

            resp = httpx.post(
                url,
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json=payload,
                timeout=12.0,
            )
            if 200 <= resp.status_code < 300:
                logger.info("HTTPS %s OTP email delivered to %s", provider, mask_email(to_email))
                return True, f"Sent via {provider} HTTPS API to {mask_email(to_email)}"
            err = f"{provider} API returned HTTP {resp.status_code}: {resp.text[:200]}"
        except Exception as exc:
            err = f"{provider} HTTPS delivery error: {exc}"
        logger.error(err)
        return False, err

    def _send_email_resend(self, *, api_key: str, from_email: str, to_email: str, subject: str, body_text: str, html_body: str) -> Tuple[bool, str]:
        return self._send_https_email(
            "Resend",
            "https://api.resend.com/emails",
            api_key,
            {"from": from_email, "to": [to_email], "subject": subject, "text": body_text, "html": html_body},
            to_email,
        )

    def _send_email_sendgrid(self, *, api_key: str, from_email: str, to_email: str, subject: str, body_text: str, html_body: str) -> Tuple[bool, str]:
        return self._send_https_email(
            "SendGrid",
            "https://api.sendgrid.com/v3/mail/send",
            api_key,
            {
                "personalizations": [{"to": [{"email": to_email}]}],
                "from": {"email": from_email},
                "subject": subject,
                "content": [{"type": "text/plain", "value": body_text}, {"type": "text/html", "value": html_body}],
            },
            to_email,
        )

    def send_otp_email(self, to_email: str, code: str) -> Dict[str, Any]:
        """
        Dispatches a 6-digit passwordless OTP verification email.
        Supports HTTPS API providers (Resend, SendGrid over port 443) for cloud hosting compatibility,
        with fallback to Gmail/SMTP where outbound SMTP ports are permitted.
        """
        delivery_cfg = get_email_delivery_config()
        if not delivery_cfg["otp_enabled"]:
            return {
                "delivered": False,
                "smtp_configured": False,
                "provider": "disabled",
                "otp_available": False,
                "error": "Passwordless Email OTP sign-in is disabled on this server. Please use email and password sign-in.",
            }
        if not delivery_cfg["configured"] and get_smtp_config().get("configured"):
            delivery_cfg = {**delivery_cfg, "configured": True, "provider": "smtp"}
        if not delivery_cfg["configured"]:
            return {
                "delivered": False,
                "smtp_configured": False,
                "provider": "none",
                "otp_available": False,
                "error": (
                    "No OTP email provider is configured (set RESEND_API_KEY or SENDGRID_API_KEY + EMAIL_FROM "
                    "for HTTPS delivery, or local GMAIL_USER & GMAIL_APP_PASSWORD)."
                ),
            }

        subject = "Your TalentFlow AI Sign-In Verification Code"
        body_text = (
            f"Hello,\n\n"
            f"Your 6-digit verification code for TalentFlow AI is:\n\n"
            f"    {code}\n\n"
            f"This code expires in 10 minutes.\n\n"
            f"If you did not request this code, you can safely ignore this message."
        )
        html_body = (
            f"<div style='font-family:Segoe UI,Arial,sans-serif;max-width:480px;margin:20px auto;padding:24px;"
            f"background:#0f172a;color:#f8fafc;border-radius:12px;border:1px solid #1e293b;'>"
            f"<h2 style='margin:0 0 8px;color:#38bdf8;'>TalentFlow AI Verification</h2>"
            f"<p style='font-size:14px;color:#cbd5e1;'>Use this 6-digit one-time code to sign in:</p>"
            f"<div style='font-size:32px;font-weight:700;letter-spacing:8px;text-align:center;padding:16px;"
            f"margin:16px 0;background:#020617;border:1px solid #38bdf8;border-radius:10px;color:#ffffff;'>{code}</div>"
            f"<p style='font-size:12px;color:#94a3b8;'>Valid for 10 minutes. Do not share this code with anyone.</p>"
            f"</div>"
        )
        provider = delivery_cfg["provider"]
        if provider == "resend":
            ok, detail = self._send_email_resend(
                api_key=delivery_cfg["resend_api_key"],
                from_email=delivery_cfg["from_email"],
                to_email=to_email,
                subject=subject,
                body_text=body_text,
                html_body=html_body,
            )
        elif provider == "sendgrid":
            ok, detail = self._send_email_sendgrid(
                api_key=delivery_cfg["sendgrid_api_key"],
                from_email=delivery_cfg["from_email"],
                to_email=to_email,
                subject=subject,
                body_text=body_text,
                html_body=html_body,
            )
        else:
            ok, detail = self.send_email_smtp(to_email=to_email, subject=subject, body_text=body_text, html_body=html_body)
        return {
            "delivered": ok,
            "smtp_configured": True,
            "provider": provider,
            "otp_available": True,
            "error": None if ok else detail,
        }

    @staticmethod
    def _parse_interview_window(
        start_iso: Optional[str],
        duration_minutes: int = 45,
        time_zone: str = "Asia/Tbilisi",
    ):
        from datetime import datetime, timedelta
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

        safe_tz = (time_zone or "Asia/Tbilisi").strip() or "Asia/Tbilisi"
        try:
            target_tz = ZoneInfo(safe_tz)
        except ZoneInfoNotFoundError:
            target_tz = None

        now = datetime.now(target_tz) if target_tz else datetime.now(UTC)
        start_dt = None
        if start_iso:
            raw = str(start_iso).strip()
            # Parse timezone-aware ISO strings first so UTC ('Z') / offset timestamps convert cleanly into target_tz
            try:
                parsed_iso = datetime.fromisoformat(raw.replace("Z", "+00:00"))
                if parsed_iso.tzinfo is not None and target_tz is not None:
                    start_dt = parsed_iso.astimezone(target_tz).replace(tzinfo=None)
                else:
                    start_dt = parsed_iso.replace(tzinfo=None)
            except ValueError:
                start_dt = None
            if start_dt is None:
                for fmt in ("%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d"):
                    try:
                        start_dt = datetime.strptime(raw[:19], fmt)
                        break
                    except ValueError:
                        continue
        if start_dt is None:
            start_dt = (now + timedelta(days=1)).replace(hour=10, minute=0, second=0, microsecond=0, tzinfo=None)
        end_dt = start_dt + timedelta(minutes=max(15, int(duration_minutes or 45)))
        return start_dt, end_dt

    def build_google_calendar_template_url(
        self,
        *,
        summary: str,
        description: str = "",
        location: str = "",
        start_iso: Optional[str] = None,
        duration_minutes: int = 45,
        time_zone: str = "Asia/Tbilisi",
    ) -> str:
        """Builds an instant one-click pre-filled Google Calendar event creation URL."""
        safe_tz = (time_zone or "Asia/Tbilisi").strip() or "Asia/Tbilisi"
        start_dt, end_dt = self._parse_interview_window(start_iso, duration_minutes, time_zone=safe_tz)
        fmt = "%Y%m%dT%H%M%S"
        start_str = start_dt.strftime(fmt)
        end_str = end_dt.strftime(fmt)
        params = {
            "action": "TEMPLATE",
            "text": summary,
            "dates": f"{start_str}/{end_str}",
            "ctz": safe_tz,
            "details": description or "Scheduled via TalentFlow AI",
        }
        if location:
            params["location"] = location
        return f"https://calendar.google.com/calendar/render?{urlencode(params)}"

    def build_ics_calendar_file(
        self,
        *,
        summary: str,
        description: str = "",
        location: str = "",
        start_iso: Optional[str] = None,
        duration_minutes: int = 45,
        uid_seed: str = "talentflow",
        time_zone: str = "Asia/Tbilisi",
    ) -> str:
        """Generates a standards-compliant RFC 5545 .ics calendar invite with TZID and 60m/15m reminders."""
        from datetime import datetime

        def _ics_escape(val: str) -> str:
            return (
                str(val or "")
                .replace("\\", "\\\\")
                .replace(";", "\\;")
                .replace(",", "\\,")
                .replace("\r\n", "\\n")
                .replace("\n", "\\n")
            )

        safe_tz = re.sub(r"[^A-Za-z0-9_/+\\-]", "", (time_zone or "Asia/Tbilisi").strip()) or "Asia/Tbilisi"
        start_dt, end_dt = self._parse_interview_window(start_iso, duration_minutes, time_zone=safe_tz)
        dtstamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        dtstart = start_dt.strftime("%Y%m%dT%H%M%S")
        dtend = end_dt.strftime("%Y%m%dT%H%M%S")
        event_uid = f"{re.sub(r'[^A-Za-z0-9_-]+', '-', uid_seed)}-{dtstart}@talentflow.local"
        lines = [
            "BEGIN:VCALENDAR",
            "VERSION:2.0",
            "PRODID:-//TalentFlow AI//Career Pipeline//EN",
            "CALSCALE:GREGORIAN",
            "METHOD:PUBLISH",
            f"X-WR-TIMEZONE:{safe_tz}",
            "BEGIN:VEVENT",
            f"UID:{event_uid}",
            f"DTSTAMP:{dtstamp}",
            f"DTSTART;TZID={safe_tz}:{dtstart}",
            f"DTEND;TZID={safe_tz}:{dtend}",
            f"SUMMARY:{_ics_escape(summary)}",
            f"DESCRIPTION:{_ics_escape(description or 'Scheduled via TalentFlow AI')}",
        ]
        if location:
            lines.append(f"LOCATION:{_ics_escape(location)}")
        lines.extend([
            "BEGIN:VALARM",
            "TRIGGER:-PT60M",
            "ACTION:DISPLAY",
            "DESCRIPTION:Reminder: 1 hour until interview/follow-up",
            "END:VALARM",
            "BEGIN:VALARM",
            "TRIGGER:-PT15M",
            "ACTION:DISPLAY",
            "DESCRIPTION:Reminder: 15 minutes until interview/follow-up",
            "END:VALARM",
            "END:VEVENT",
            "END:VCALENDAR",
            "",
        ])
        return "\r\n".join(lines)

    def create_calendar_event(
        self,
        *,
        user: Optional[User],
        summary: str,
        description: str = "",
        location: str = "",
        start_iso: Optional[str] = None,
        duration_minutes: int = 45,
        attendee_email: Optional[str] = None,
        invite_recruiter: bool = False,
        time_zone: str = "Asia/Tbilisi",
        existing_event_id: Optional[str] = None,
        create_prep_reminder: bool = False,
        existing_prep_event_id: Optional[str] = None,
        prep_topics: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """
        Creates or updates a Google Calendar interview event using the user's IANA time_zone (never hardcoded UTC Z),
        keeps recruiter invitations strictly opt-in, sets 30m & 10m popup reminders, and optionally schedules
        a T-24h 'Interview Prep & Mock Drill' 45-minute reminder block.
        """
        from datetime import timedelta

        safe_tz = (time_zone or "Asia/Tbilisi").strip() or "Asia/Tbilisi"
        start_dt, end_dt = self._parse_interview_window(start_iso, duration_minutes, time_zone=safe_tz)
        local_start_str = start_dt.strftime("%Y-%m-%dT%H:%M:%S")
        local_end_str = end_dt.strftime("%Y-%m-%dT%H:%M:%S")
        template_url = self.build_google_calendar_template_url(
            summary=summary,
            description=description,
            location=location,
            start_iso=local_start_str,
            duration_minutes=duration_minutes,
            time_zone=safe_tz,
        )

        prep_start_dt = start_dt - timedelta(hours=24)
        prep_end_dt = prep_start_dt + timedelta(minutes=45)
        topics_line = ", ".join(prep_topics[:6]) if prep_topics else "Company dossier, STAR stories, and key JD requirements"
        prep_summary = f"Interview Prep & Mock Drill: {summary.replace('Interview: ', '').strip()}"
        prep_desc = (
            f"T-24h focused prep block for {summary}.\n"
            f"Focus topics: {topics_line}\n"
            f"{description}"
        ).strip()
        prep_template_url = self.build_google_calendar_template_url(
            summary=prep_summary,
            description=prep_desc,
            location="",
            start_iso=prep_start_dt.strftime("%Y-%m-%dT%H:%M:%S"),
            duration_minutes=45,
        )

        token_dict = (user.gmail_oauth_token if user else None) or {}
        has_live_oauth = bool(
            token_dict
            and not token_dict.get("simulated")
            and token_dict.get("access_token")
            and self.is_configured()
        )
        if not has_live_oauth:
            return {
                "created_in_google_calendar": False,
                "oauth_connected": False,
                "needs_oauth": True,
                "event_id": existing_event_id,
                "prep_event_id": existing_prep_event_id,
                "html_link": template_url,
                "google_calendar_template_url": template_url,
                "prep_html_link": prep_template_url if create_prep_reminder else None,
                "start_iso": local_start_str,
                "end_iso": local_end_str,
                "time_zone": safe_tz,
                "invite_recruiter": invite_recruiter,
                "message": "Google OAuth is not connected yet — open the pre-filled Google Calendar link or connect your Google account.",
            }

        try:
            from google.oauth2.credentials import Credentials
            from google.auth.transport.requests import Request
            from googleapiclient.discovery import build

            creds = Credentials(
                token=token_dict.get("access_token"),
                refresh_token=token_dict.get("refresh_token"),
                token_uri="https://oauth2.googleapis.com/token",
                client_id=GOOGLE_CLIENT_ID,
                client_secret=GOOGLE_CLIENT_SECRET,
                scopes=GMAIL_SCOPES,
            )
            if creds.expired and creds.refresh_token:
                creds.refresh(Request())
                _persist_refreshed_google_token(user, creds)

            service = build("calendar", "v3", credentials=creds, cache_discovery=False)
            event_body: Dict[str, Any] = {
                "summary": summary,
                "description": description or "Scheduled via TalentFlow AI",
                "start": {"dateTime": local_start_str, "timeZone": safe_tz},
                "end": {"dateTime": local_end_str, "timeZone": safe_tz},
                "reminders": {
                    "useDefault": False,
                    "overrides": [
                        {"method": "popup", "minutes": 30},
                        {"method": "popup", "minutes": 10},
                    ],
                },
            }
            if location:
                event_body["location"] = location
            if invite_recruiter and attendee_email and "@" in attendee_email:
                event_body["attendees"] = [{"email": attendee_email}]

            def _upsert_event(body: Dict[str, Any], event_id: Optional[str]) -> Dict[str, Any]:
                if event_id:
                    try:
                        return service.events().update(calendarId="primary", eventId=event_id, body=body).execute()
                    except Exception as upd_err:
                        logger.debug("Calendar update fallback to insert for %s: %s", event_id, upd_err)
                return service.events().insert(calendarId="primary", body=body).execute()

            created = _upsert_event(event_body, existing_event_id)
            prep_event_id_out: Optional[str] = existing_prep_event_id
            prep_html_out: Optional[str] = None
            if create_prep_reminder:
                prep_body: Dict[str, Any] = {
                    "summary": prep_summary,
                    "description": prep_desc,
                    "start": {"dateTime": prep_start_dt.strftime("%Y-%m-%dT%H:%M:%S"), "timeZone": safe_tz},
                    "end": {"dateTime": prep_end_dt.strftime("%Y-%m-%dT%H:%M:%S"), "timeZone": safe_tz},
                    "reminders": {
                        "useDefault": False,
                        "overrides": [{"method": "popup", "minutes": 15}],
                    },
                }
                prep_created = _upsert_event(prep_body, existing_prep_event_id)
                prep_event_id_out = prep_created.get("id")
                prep_html_out = prep_created.get("htmlLink") or prep_template_url

            return {
                "created_in_google_calendar": True,
                "oauth_connected": True,
                "needs_oauth": False,
                "event_id": created.get("id"),
                "prep_event_id": prep_event_id_out,
                "html_link": created.get("htmlLink") or template_url,
                "google_calendar_template_url": template_url,
                "prep_html_link": prep_html_out,
                "start_iso": local_start_str,
                "end_iso": local_end_str,
                "time_zone": safe_tz,
                "invite_recruiter": invite_recruiter,
                "message": (
                    "Interview & T-24h prep reminder synced to your Google Calendar."
                    if create_prep_reminder
                    else "Interview synced to your Google Calendar."
                ),
            }
        except Exception as exc:
            logger.warning("Google Calendar API upsert fallback to template link: %s", exc)
            return {
                "created_in_google_calendar": False,
                "oauth_connected": True,
                "needs_oauth": "insufficient" in str(exc).lower() or "scope" in str(exc).lower(),
                "event_id": existing_event_id,
                "prep_event_id": existing_prep_event_id,
                "html_link": template_url,
                "google_calendar_template_url": template_url,
                "prep_html_link": prep_template_url if create_prep_reminder else None,
                "start_iso": local_start_str,
                "end_iso": local_end_str,
                "time_zone": safe_tz,
                "invite_recruiter": invite_recruiter,
                "error": str(exc),
                "message": "Could not write via Calendar API automatically (re-authorize Google Calendar scope or use the quick Google Calendar link).",
            }


gmail_service = GmailService()
