import logging
import os
import re
import secrets
from datetime import timedelta, UTC
from pathlib import Path
from typing import Literal, Optional
from fastapi import APIRouter, Body, Depends, HTTPException, Request, Response, status
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import update
from sqlmodel import Session, col, select

from ..config import BASE_DIR, reload_env_files, get_email_delivery_config, IS_PRODUCTION, REFRESH_TOKEN_EXPIRE_DAYS
from ..db.database import get_session
from ..db.models import User, UserOTP, CandidateProfile, utc_now
from ..services.crypto_service import blind_index, blind_index_candidates, mask_email
from ..services.auth_service import (
    MAX_IP_AUTH_ATTEMPTS,
    MAX_OTP_REQUESTS,
    MAX_PASSWORD_BYTES,
    extract_client_ip,
    hash_password,
    verify_password,
    create_access_token,
    create_refresh_token,
    decode_refresh_token,
    register_refresh_session,
    rotate_refresh_session,
    revoke_refresh_token_family,
    create_oauth_state_token,
    decode_oauth_state_token,
    get_current_user,
    get_user_by_email,
    security_bearer,
    check_rate_limit,
    consume_rate_limit,
    record_login_failure,
    reset_login_attempts,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/auth", tags=["Authentication & RBAC"])
_HTTP_422 = getattr(status, "HTTP_422_UNPROCESSABLE_CONTENT", 422)


class RegisterRequest(BaseModel):
    email: str = Field(..., min_length=5, description="Valid email address")
    password: str = Field(..., min_length=8, description="Password must be 8+ chars and <= 72 UTF-8 bytes")
    full_name: str = Field("Candidate", min_length=2)

    @field_validator("password")
    @classmethod
    def _validate_password_byte_length(cls, v: str) -> str:
        if len(v.encode("utf-8")) > MAX_PASSWORD_BYTES:
            raise ValueError(f"Password must not exceed {MAX_PASSWORD_BYTES} UTF-8 bytes.")
        return v


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=5)
    password: str = Field(..., min_length=1)


class SendOTPRequest(BaseModel):
    email: str = Field(..., min_length=5, description="Email address for 1-time passwordless code")


class VerifyOTPRequest(BaseModel):
    email: str = Field(..., min_length=5)
    otp_code: str = Field(..., min_length=6, max_length=6, description="6-digit verification code")


class ConfigureSmtpRequest(BaseModel):
    gmail_user: str = Field(..., min_length=5, description="Gmail address for outgoing OTPs")
    gmail_app_password: str = Field(..., min_length=8, description="16-character Google App Password")


class UserOut(BaseModel):
    id: int
    email: str
    full_name: str
    is_active: bool
    is_admin: bool
    has_gmail_oauth: bool = False


class RefreshTokenRequest(BaseModel):
    refresh_token: Optional[str] = Field(default=None, description="Valid refresh token for sliding session renewal")


class AuthResponse(BaseModel):
    access_token: str
    refresh_token: Optional[str] = None
    token_type: str = "bearer"
    user: UserOut


_REFRESH_COOKIE_NAME = "talentflow_refresh_token"
_REFRESH_COOKIE_MAX_AGE = 14 * 24 * 3600


def _resolve_cookie_samesite() -> Literal["lax", "strict", "none"]:
    raw = (os.getenv("COOKIE_SAMESITE") or ("none" if IS_PRODUCTION else "lax")).strip().lower()
    if raw == "strict":
        return "strict"
    if raw == "none" and IS_PRODUCTION:
        return "none"
    return "lax"


def _set_refresh_cookie(response: Response, refresh_token: Optional[str]) -> None:
    if not refresh_token:
        return
    response.set_cookie(
        key=_REFRESH_COOKIE_NAME,
        value=refresh_token,
        httponly=True,
        secure=IS_PRODUCTION,
        samesite=_resolve_cookie_samesite(),
        path="/api/auth",
        max_age=_REFRESH_COOKIE_MAX_AGE,
    )


def _clear_refresh_cookie(response: Response) -> None:
    response.delete_cookie(
        key=_REFRESH_COOKIE_NAME,
        httponly=True,
        secure=IS_PRODUCTION,
        samesite=_resolve_cookie_samesite(),
        path="/api/auth",
    )


def _build_auth_response(
    user: User,
    response: Optional[Response] = None,
    request: Optional[Request] = None,
    session: Optional[Session] = None,
    *,
    rotated_jti: Optional[str] = None,
    family_id: Optional[str] = None,
) -> AuthResponse:
    """
    Issues a fresh Access Token (60m) and HttpOnly Refresh Cookie (14d) backed by RefreshTokenSession.
    Web JSON responses NEVER include refresh_token (preventing XSS token theft);
    only the Chrome Extension client (explicit X-Client-Type: chrome-extension) receives it in JSON.
    """
    claims = {"sub": user.email, "is_admin": user.is_admin, "user_id": user.id}
    tok_jti = rotated_jti or secrets.token_urlsafe(24)
    tok_fam = family_id or secrets.token_urlsafe(16)
    if rotated_jti is None and session is not None and user.id is not None:
        register_refresh_session(
            session=session,
            user_id=user.id,
            jti=tok_jti,
            family_id=tok_fam,
            expires_at=utc_now() + timedelta(days=REFRESH_TOKEN_EXPIRE_DAYS),
        )
    refresh_tok = create_refresh_token(claims, jti=tok_jti, family_id=tok_fam)
    if response is not None:
        _set_refresh_cookie(response, refresh_tok)
    is_extension_client = bool(
        request and (request.headers.get("x-client-type") or "").strip().lower() == "chrome-extension"
    )
    return AuthResponse(
        access_token=create_access_token(claims),
        refresh_token=refresh_tok if is_extension_client else None,
        token_type="bearer",
        user=UserOut(
            id=int(user.id or 0),
            email=user.email,
            full_name=user.full_name,
            is_active=user.is_active,
            is_admin=user.is_admin,
            has_gmail_oauth=bool(user.gmail_oauth_token),
        ),
    )


_EMAIL_PATTERN = re.compile(r"^[a-zA-Z0-9._%+\-]{1,64}@[a-zA-Z0-9.\-]{1,189}\.[a-zA-Z]{2,24}$")


def sanitize_email(email: str) -> str:
    clean = (email or "").strip().lower()
    if len(clean) > 254 or not _EMAIL_PATTERN.match(clean):
        raise HTTPException(
            status_code=_HTTP_422,
            detail="Please provide a valid email address.",
        )
    return clean


def _sync_profile_owner_on_auth(
    session: Session,
    clean_email: str,
    force_reset: bool = False,
    *,
    user_id: Optional[int] = None,
) -> None:
    """Preserves each user's uploaded skills.md profile without decrypting other tenants' rows."""
    if not force_reset:
        return
    if user_id is not None:
        own_profile = session.exec(
            select(CandidateProfile).where(CandidateProfile.user_id == user_id)
        ).first()
        if own_profile and (own_profile.parsed_skills or {}).get("user_uploaded"):
            return
    orphan_profiles = session.exec(
        select(CandidateProfile).where(col(CandidateProfile.user_id).is_(None))
    ).all()
    changed = False
    for prof in orphan_profiles:
        skills_copy = dict(prof.parsed_skills or {})
        row_owner = str(skills_copy.get("owner_email") or "").strip().lower()
        if not row_owner and skills_copy.get("user_uploaded"):
            skills_copy["user_uploaded"] = False
            prof.parsed_skills = skills_copy
            session.add(prof)
            changed = True
    if changed:
        session.commit()


@router.post("/register", response_model=AuthResponse, response_model_exclude_none=True, status_code=status.HTTP_201_CREATED)
def register_user(req: RegisterRequest, request: Request, response: Response, session: Session = Depends(get_session)):
    from ..db.profile_repository import profile_repository
    clean_email = sanitize_email(req.email)
    client_ip = extract_client_ip(request)
    if client_ip not in ("unknown", "testclient"):
        consume_rate_limit(
            f"register_ip:{client_ip}",
            max_attempts=MAX_IP_AUTH_ATTEMPTS,
            error_detail="Too many registration attempts from this network. Please wait {remaining} seconds before retrying.",
        )

    existing = get_user_by_email(session, clean_email)
    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="An account with this email address already exists.",
        )

    # Secure password validation
    if len(req.password) < 8:
        raise HTTPException(
            status_code=_HTTP_422,
            detail="Password must be at least 8 characters long.",
        )
    if len(req.password.encode("utf-8")) > MAX_PASSWORD_BYTES:
        raise HTTPException(
            status_code=_HTTP_422,
            detail=f"Password must not exceed {MAX_PASSWORD_BYTES} UTF-8 bytes.",
        )

    try:
        hashed = hash_password(req.password)
    except ValueError as err:
        raise HTTPException(status_code=_HTTP_422, detail=str(err))
    user = User(
        email=clean_email,
        hashed_password=hashed,
        full_name=req.full_name.strip() or "Candidate",
        is_active=True,
        is_admin=False,
    )
    session.add(user)
    session.flush()
    profile_repository.ensure_user_draft_profile(
        session,
        user_id=int(user.id or 0),
        email=clean_email,
        full_name=user.full_name,
    )
    session.commit()
    session.refresh(user)

    _sync_profile_owner_on_auth(session, clean_email, force_reset=True, user_id=user.id)
    return _build_auth_response(user, response=response, request=request, session=session)


@router.post("/login", response_model=AuthResponse, response_model_exclude_none=True)
def login_user(
    req: LoginRequest,
    request: Request,
    response: Response,
    session: Session = Depends(get_session),
):
    clean_email = sanitize_email(req.email)
    client_ip = extract_client_ip(request)
    check_rate_limit(clean_email)
    if client_ip not in ("unknown", "testclient"):
        check_rate_limit(
            f"login_ip:{client_ip}",
            max_attempts=MAX_IP_AUTH_ATTEMPTS,
            error_detail="Too many failed login attempts from this network. Please wait {remaining} seconds before retrying.",
        )

    user = get_user_by_email(session, clean_email)
    if not user or not verify_password(req.password, user.hashed_password):
        record_login_failure(clean_email)
        if client_ip not in ("unknown", "testclient"):
            record_login_failure(f"login_ip:{client_ip}")
        # Constant-time message prevents user enumeration attacks
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account has been deactivated. Please contact an administrator.",
        )

    active_digest = blind_index(clean_email)
    if user.email_hash != active_digest:
        user.email_hash = active_digest
        session.add(user)

    reset_login_attempts(clean_email)
    _sync_profile_owner_on_auth(session, clean_email, force_reset=False)
    return _build_auth_response(user, response=response, request=request, session=session)


@router.get("/smtp-status")
@router.get("/email-status")
def get_smtp_delivery_status():
    """Returns OTP email delivery readiness & provider (Resend/SendGrid HTTPS or SMTP) without exposing secrets."""
    cfg = get_email_delivery_config()
    otp_available = bool(cfg["otp_enabled"] and cfg["configured"])
    if not cfg["otp_enabled"]:
        setup_hint = "OTP_EMAIL_ENABLED is set to false on this server. Use Email & Password sign-in."
    elif not cfg["configured"]:
        setup_hint = (
            "To activate 1-click Email OTP, add RESEND_API_KEY (recommended) or GMAIL_USER + 16-char GMAIL_APP_PASSWORD "
            "to backend/.env and restart the backend — or sign in right now with Email & Password."
        )
    else:
        setup_hint = ""
    return {
        "smtp_configured": cfg["configured"],
        "otp_enabled": bool(cfg["otp_enabled"]),
        "otp_available": otp_available,
        "provider": cfg["provider"],
        "can_configure_local_smtp": cfg["can_configure_local_smtp"],
        "setup_hint": setup_hint,
    }


def _write_env_updates(env_path: Path, updates: dict[str, str]) -> None:
    """Safely updates keys in local gitignored backend/.env while preserving existing entries."""
    existing_lines = []
    if env_path.exists():
        existing_lines = env_path.read_text(encoding="utf-8").splitlines()

    remaining = dict(updates)
    new_lines = []
    for line in existing_lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            k = stripped.split("=", 1)[0].strip()
            if k in remaining:
                val = remaining.pop(k)
                new_lines.append(f"{k}={val}")
                continue
        new_lines.append(line)

    for k, val in remaining.items():
        new_lines.append(f"{k}={val}")

    env_path.parent.mkdir(parents=True, exist_ok=True)
    env_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")


@router.post("/configure-smtp")
def configure_smtp_sender(
    req: ConfigureSmtpRequest,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security_bearer),
    session: Session = Depends(get_session),
):
    """
    Validates and saves local Gmail SMTP credentials into gitignored backend/.env
    in local development only. Strictly restricted to authenticated administrators.
    """
    if IS_PRODUCTION:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Runtime .env modification is disabled in production. Configure SMTP environment variables in your host settings.",
        )

    current_user = get_current_user(credentials=credentials, session=session)
    if not current_user.is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator privileges required to modify server SMTP configuration.",
        )

    clean_user = req.gmail_user.strip().lower()
    clean_pass = req.gmail_app_password.replace(" ", "").strip()
    if any(ch in clean_user + clean_pass for ch in ("\r", "\n", "\x00")):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid characters in SMTP credentials.")

    from ..services.gmail_service import gmail_service

    ok, msg = gmail_service.verify_smtp_credentials(clean_user, clean_pass)
    if not ok:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=msg)

    _write_env_updates(
        BASE_DIR / ".env",
        {
            "GMAIL_USER": clean_user,
            "GMAIL_APP_PASSWORD": clean_pass,
            "SMTP_USER": clean_user,
            "SMTP_PASSWORD": clean_pass,
        },
    )
    reload_env_files(override=True)

    return {
        "status": "ok",
        "smtp_configured": True,
        "sender_masked": mask_email(clean_user),
        "message": f"Verified and saved local Gmail SMTP sender ({mask_email(clean_user)}). Git ignores backend/.env.",
    }


@router.post("/request-otp")
@router.post("/send-otp")
def send_otp_code(
    req: SendOTPRequest,
    request: Request,
    session: Session = Depends(get_session),
):
    """
    Generates a secure 6-digit numeric OTP code for passwordless Gmail/email authentication.
    Valid for 10 minutes. Strictly rate-limited per email and client IP before dispatch.
    """
    clean_email = sanitize_email(req.email)
    email_cfg = get_email_delivery_config()
    if not email_cfg["otp_enabled"]:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Passwordless Email OTP sign-in is disabled on this server. Please use Sign In or Create Account with password.",
        )
    if IS_PRODUCTION and not email_cfg["configured"]:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Email OTP delivery is not configured on this server (configure RESEND_API_KEY or SENDGRID_API_KEY "
                "over HTTPS). Please use Sign In or Create Account with password."
            ),
        )
    email_digest = blind_index(clean_email)
    email_digests = blind_index_candidates(clean_email)
    client_host = extract_client_ip(request)
    consume_rate_limit(
        f"otp_request:{clean_email}",
        max_attempts=MAX_OTP_REQUESTS,
        error_detail="Too many OTP requests for this email. Please wait {remaining} seconds before retrying.",
    )
    if client_host not in ("unknown", "testclient"):
        consume_rate_limit(
            f"otp_ip:{client_host}",
            max_attempts=20,
            error_detail="Too many OTP requests from this network. Please wait {remaining} seconds before retrying.",
        )

    # Invalidate previous unused OTPs for this email
    prev_otps = session.exec(
        select(UserOTP).where((col(UserOTP.email_hash).in_(email_digests)) & (UserOTP.is_used == False))
    ).all()
    for o in prev_otps:
        o.is_used = True
        session.add(o)

    # Generate 6-digit code
    code = f"{secrets.randbelow(900000) + 100000:06d}"
    expires_at = utc_now() + timedelta(minutes=10)

    otp_record = UserOTP(
        email=clean_email,
        email_hash=email_digest,
        otp_code=code,
        expires_at=expires_at,
        is_used=False,
    )
    session.add(otp_record)
    session.commit()

    logger.info(f"Generated passwordless OTP for {mask_email(clean_email)} (expires in 10 mins)")

    # Send via real Gmail SMTP
    from ..services.gmail_service import gmail_service
    delivery = gmail_service.send_otp_email(to_email=clean_email, code=code)

    if delivery["smtp_configured"] and not delivery["delivered"]:
        logger.error(f"Failed to send OTP email to {mask_email(clean_email)}: {delivery['error']}")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=delivery["error"] or "Failed to send OTP verification email.",
        )

    if not delivery["smtp_configured"]:
        logger.warning(f"OTP generated for {mask_email(clean_email)}, but no email delivery provider is configured.")
        return {
            "status": "ok",
            "delivered": False,
            "smtp_configured": False,
            "otp_available": False,
            "provider": delivery.get("provider", "none"),
            "message": (
                "Email OTP delivery is not configured (set RESEND_API_KEY / SENDGRID_API_KEY for HTTPS delivery, "
                "or local Gmail SMTP below). Use Register / Sign In with Password instead."
            ),
        }

    return {
        "status": "ok",
        "delivered": True,
        "smtp_configured": True,
        "otp_available": True,
        "provider": delivery.get("provider", "smtp"),
        "message": f"Verification code sent to {mask_email(clean_email)}. Check your inbox (valid for 10 minutes).",
    }


@router.post("/verify-otp", response_model=AuthResponse, response_model_exclude_none=True)
def verify_otp_code(
    req: VerifyOTPRequest,
    request: Request,
    response: Response,
    session: Session = Depends(get_session),
):
    """
    Verifies the 6-digit OTP code with strict brute-force rate limiting and returns signed JWT tokens.
    Automatically creates a candidate User record if signing in for the first time.
    """
    clean_email = sanitize_email(req.email)
    client_ip = extract_client_ip(request)
    otp_key = f"otp_verify:{clean_email}"
    check_rate_limit(otp_key)
    if client_ip not in ("unknown", "testclient"):
        check_rate_limit(
            f"otp_verify_ip:{client_ip}",
            max_attempts=MAX_IP_AUTH_ATTEMPTS,
            error_detail="Too many OTP verification attempts from this network. Please wait {remaining} seconds before retrying.",
        )
    clean_code = req.otp_code.strip()
    email_digests = blind_index_candidates(clean_email)

    active_otps = session.exec(
        select(UserOTP)
        .where((col(UserOTP.email_hash).in_(email_digests)) & (UserOTP.is_used == False))
        .order_by(col(UserOTP.id).desc())
    ).all()

    otp_record = None
    for cand in active_otps:
        if cand.otp_code and secrets.compare_digest(cand.otp_code.strip(), clean_code):
            otp_record = cand
            break

    now_utc = utc_now()
    expires_at = otp_record.expires_at if otp_record else None
    if expires_at is not None and expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)

    if not otp_record or not expires_at or expires_at < now_utc:
        record_login_failure(otp_key)
        record_login_failure(clean_email)
        if client_ip not in ("unknown", "testclient"):
            record_login_failure(f"otp_verify_ip:{client_ip}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired verification code. Please request a new OTP.",
        )

    user = get_user_by_email(session, clean_email)
    if user and not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account has been deactivated. Please contact an administrator.",
        )

    consume_res = session.exec(
        update(UserOTP)
        .where(col(UserOTP.id) == otp_record.id, col(UserOTP.is_used) == False)
        .values(is_used=True)
    )
    if (consume_res.rowcount or 0) != 1:
        session.rollback()
        record_login_failure(otp_key)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired verification code. Please request a new OTP.",
        )

    if user is not None:
        active_digest = blind_index(clean_email)
        if user.email_hash != active_digest:
            user.email_hash = active_digest
            session.add(user)
            session.commit()

    reset_login_attempts(otp_key)

    if not user:
        from ..db.profile_repository import profile_repository
        candidate_name = clean_email.split("@")[0].replace(".", " ").title()
        user = User(
            email=clean_email,
            hashed_password=hash_password(secrets.token_urlsafe(24)),
            full_name=candidate_name,
            is_active=True,
            is_admin=False,
        )
        session.add(user)
        session.flush()
        profile_repository.ensure_user_draft_profile(
            session,
            user_id=int(user.id or 0),
            email=clean_email,
            full_name=user.full_name,
        )

    session.commit()
    session.refresh(user)

    reset_login_attempts(clean_email)
    _sync_profile_owner_on_auth(session, clean_email, force_reset=False)
    return _build_auth_response(user, response=response, request=request, session=session)


@router.post("/refresh", response_model=AuthResponse, response_model_exclude_none=True)
def refresh_session(
    request: Request,
    response: Response,
    req: Optional[RefreshTokenRequest] = Body(default=None),
    session: Session = Depends(get_session),
):
    """
    Exchanges a valid Refresh Token (14 days, from body or HttpOnly cookie) for a fresh
    Access Token (60 mins) and rotated sliding Refresh Token.
    """
    raw_refresh = (req.refresh_token.strip() if req and req.refresh_token else "") or (
        request.cookies.get(_REFRESH_COOKIE_NAME) or ""
    ).strip()
    if len(raw_refresh) < 10:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired refresh token. Please sign in again.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    payload = decode_refresh_token(raw_refresh)
    if not payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired refresh token. Please sign in again.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user_email = payload.get("sub")
    if not user_email:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Malformed refresh token claims.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user = get_user_by_email(session, sanitize_email(user_email))
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found or account removed.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is inactive or disabled by admin.",
        )

    jti = str(payload.get("jti") or "").strip()
    fam = str(payload.get("fam") or "").strip() or None
    if not jti or user.id is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid refresh token session identifier. Please sign in again.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    new_jti, new_fam, _ = rotate_refresh_session(session=session, jti=jti, family_id=fam, user_id=user.id)
    return _build_auth_response(
        user,
        response=response,
        request=request,
        session=session,
        rotated_jti=new_jti,
        family_id=new_fam,
    )


@router.post("/logout")
def logout_session(
    request: Request,
    response: Response,
    req: Optional[RefreshTokenRequest] = Body(default=None),
    session: Session = Depends(get_session),
):
    """Revokes the active refresh token session family in DB and clears the HttpOnly refresh cookie."""
    raw_refresh = (req.refresh_token.strip() if req and req.refresh_token else "") or (
        request.cookies.get(_REFRESH_COOKIE_NAME) or ""
    ).strip()
    if raw_refresh:
        revoke_refresh_token_family(session, raw_refresh)
    _clear_refresh_cookie(response)
    return {"status": "ok"}


@router.get("/me", response_model=UserOut)
def get_me(current_user: User = Depends(get_current_user)):
    return UserOut(
        id=int(current_user.id or 0),
        email=current_user.email,
        full_name=current_user.full_name,
        is_active=current_user.is_active,
        is_admin=current_user.is_admin,
        has_gmail_oauth=bool(current_user.gmail_oauth_token),
    )


@router.get("/google/login")
def google_login(
    state: Optional[str] = None,
    current_user: User = Depends(get_current_user),
):
    """Returns Google OAuth consent URL with cryptographic user-bound state for Gmail & Calendar permissions."""
    from ..services.gmail_service import gmail_service

    if not gmail_service.is_configured():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Google OAuth credentials (GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET) are not configured. "
                "Configure them in backend/.env or use Gmail SMTP App Password."
            ),
        )
    signed_state = create_oauth_state_token(current_user.id, current_user.email)
    url = gmail_service.get_authorization_url(state=signed_state)
    return {"authorization_url": url}


@router.get("/google/callback")
def google_callback(
    code: str,
    state: Optional[str] = None,
    session: Session = Depends(get_session),
):
    """Verifies signed OAuth state, exchanges code for Google OAuth tokens, and links to the initiating user."""
    from fastapi.responses import RedirectResponse
    from ..services.gmail_service import gmail_service
    from ..config import FRONTEND_URL

    if not state:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Missing OAuth state parameter.")
    claims = decode_oauth_state_token(state)
    if not claims:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired OAuth state parameter.")

    user: Optional[User] = None
    uid = claims.get("uid")
    sub_email = claims.get("sub")
    if uid is not None:
        user = session.get(User, int(uid))
    if not user and sub_email:
        user = get_user_by_email(session, str(sub_email))
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Target user for OAuth callback not found.")

    token_data = gmail_service.exchange_code_for_token(code)
    if not isinstance(token_data, dict) or "error" in token_data or not token_data.get("access_token"):
        logger.warning("Google OAuth token exchange returned error for user '%s'", mask_email(user.email))
        return RedirectResponse(url=f"{FRONTEND_URL}?google_auth=error")

    user.gmail_oauth_token = token_data
    session.add(user)
    session.commit()
    logger.info(f"Stored Google OAuth token for user '{mask_email(user.email)}'")

    return RedirectResponse(url=f"{FRONTEND_URL}?google_auth=success")

