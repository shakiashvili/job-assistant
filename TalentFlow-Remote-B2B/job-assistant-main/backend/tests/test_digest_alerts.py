import uuid
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.db.database import engine, init_db
from app.db.models import DigestDeliveryLog, JobPosting, User, UserJobMatch
from app.main import app
from app.services.auth_service import create_access_token, hash_password
from app.services.digest_service import (
    collect_saved_search_digest,
    dispatch_saved_search_digest,
    format_digest_email_html,
    format_digest_telegram_html,
)
from app.services.interview_service import _normalize_str_list
from app.services.scrapers.base_scraper import parse_portal_published_at
from app.services.telegram_service import escape_telegram_html, telegram_service

client = TestClient(app)


def _make_user(prefix: str = "digest") -> tuple[User, dict[str, str]]:
    init_db()
    email = f"{prefix}-{uuid.uuid4().hex[:8]}@example.com"
    with Session(engine) as session:
        user = User(
            email=email,
            hashed_password=hash_password("TestDigestPass123!"),
            full_name=f"User {prefix}",
            is_active=True,
            is_admin=False,
        )
        session.add(user)
        session.commit()
        session.refresh(user)
        tok = create_access_token({"sub": user.email, "user_id": user.id, "is_admin": False})
        return user, {"Authorization": f"Bearer {tok}"}


def test_digest_yesterday_only_dedupe_and_failed_delivery_not_logged(monkeypatch):
    """
    Verifies:
    1. Yesterday reminders ONLY include exact (today - 1 day) entries — never 2+ day old logs.
    2. Triple dedupe skips jobs matching already-sent ID, normalized URL, OR normalized (company, title).
    3. Failed channel delivery NEVER writes DigestDeliveryLog rows.
    4. Rich EN + KA Telegram HTML and Email HTML format cleanly and escape unsafe chars.
    """
    user, _headers = _make_user("dig_core")
    now = datetime.now(UTC)
    today_str = now.date().isoformat()
    yesterday_str = (now.date() - timedelta(days=1)).isoformat()
    three_days_ago_str = (now.date() - timedelta(days=3)).isoformat()
    uid_tag = uuid.uuid4().hex[:6]

    with Session(engine) as session:
        job_yday = JobPosting(
            portal="jobs.ge",
            external_id=f"yd-{uid_tag}",
            title=f"QA Engineer <Lead> & API {uid_tag}",
            company=f"BankGeo {uid_tag}",
            url=f"https://jobs.ge/ge/?view=jobs&id=900{uid_tag}",
            market="GE",
            is_remote=False,
            remote_type="HYBRID",
            city="Tbilisi",
            country="Georgia",
            salary_min=3500,
            salary_max=4500,
            salary_currency="GEL",
            description_raw="QA Engineer Python SQL Playwright",
            published_at=now - timedelta(days=1),
            deadline_text="2026-12-30",
            suitability_score=88.0,
            match_score=88.0,
            status="STAGED",
        )
        job_old = JobPosting(
            portal="hr.ge",
            external_id=f"old-{uid_tag}",
            title=f"Ancient Role {uid_tag}",
            company=f"OldCorp {uid_tag}",
            url=f"https://hr.ge/announcement/old-{uid_tag}",
            market="GE",
            is_remote=False,
            description_raw="Old vacancy",
            published_at=now - timedelta(days=4),
            suitability_score=82.0,
            match_score=82.0,
            status="STAGED",
        )
        job_dupe_ct = JobPosting(
            portal="hr.ge",
            external_id=f"dup-{uid_tag}",
            title=f"QA Engineer <Lead> & API {uid_tag}",
            company=f"BankGeo {uid_tag}",
            url=f"https://hr.ge/announcement/dupe-{uid_tag}",
            market="GE",
            is_remote=False,
            description_raw="Cross-portal duplicate of yesterday job",
            published_at=now,
            suitability_score=88.0,
            match_score=88.0,
            status="STAGED",
        )
        job_fresh = JobPosting(
            portal="remotive.com",
            external_id=f"fr-{uid_tag}",
            title=f"Automation & Analytics Specialist {uid_tag}",
            company=f"CloudOps <EU> {uid_tag}",
            url=f"https://remotive.com/remote-jobs/qa/{uid_tag}",
            market="EU_REMOTE",
            is_remote=True,
            remote_type="REMOTE",
            salary_min=4000,
            salary_max=5000,
            salary_currency="EUR",
            description_raw="Playwright Python SQL Docker English",
            published_at=now - timedelta(hours=3),
            suitability_score=91.0,
            match_score=91.0,
            status="STAGED",
        )
        session.add_all([job_yday, job_old, job_dupe_ct, job_fresh])
        session.commit()
        for jp in (job_yday, job_old, job_dupe_ct, job_fresh):
            session.refresh(jp)
            session.add(
                UserJobMatch(
                    user_id=user.id,
                    job_posting_id=jp.id,
                    suitability_score=jp.suitability_score,
                    match_score=jp.match_score,
                    match_tier="DIRECT",
                    matched_skills=["Python", "SQL"],
                    missing_skills=["Docker"],
                    status="STAGED",
                )
            )
        # Log job_yday yesterday and job_old 3 days ago
        session.add(
            DigestDeliveryLog(
                user_id=user.id,
                job_posting_id=job_yday.id,
                digest_date=yesterday_str,
                channels="telegram",
            )
        )
        session.add(
            DigestDeliveryLog(
                user_id=user.id,
                job_posting_id=job_old.id,
                digest_date=three_days_ago_str,
                channels="telegram",
            )
        )
        session.commit()
        fresh_id, yday_id, dupe_id, old_id = job_fresh.id, job_yday.id, job_dupe_ct.id, job_old.id

    digest = collect_saved_search_digest(
        user.id,
        min_score_override=55.0,
        include_all_vacancies=True,
        digest_date=today_str,
        language="ka",
        fresh_only=True,
    )
    all_matches = [m for g in digest["groups"] for m in g["matches"]]
    new_ids = {m["job_id"] for m in all_matches}
    assert fresh_id in new_ids
    assert yday_id not in new_ids
    assert dupe_id not in new_ids  # deduped by (company, title)
    assert old_id not in new_ids

    # Yesterday reminders MUST ONLY contain yesterday's job (NOT 3-days-ago job!)
    rem_ids = {r["job_id"] for r in digest["yesterday_reminders"]}
    assert yday_id in rem_ids
    assert old_id not in rem_ids

    # Verify rich analytics + HTML escaping in Telegram & Email formatters (EN + KA)
    fresh_job_payload = next(m for m in all_matches if m["job_id"] == fresh_id)
    assert fresh_job_payload["match_pct"] == 91
    assert fresh_job_payload["gap_pct"] == 9
    assert fresh_job_payload["skills_ratio"].startswith("2/3")
    assert fresh_job_payload["tailor_url"].startswith("http")

    tg_ka = format_digest_telegram_html(digest, lang="ka")
    assert "&lt;EU&gt;" in tg_ka  # HTML escaped
    assert "91" in tg_ka
    email_en = format_digest_email_html(digest, lang="en")
    assert "<table" in email_en and "&lt;EU&gt;" in email_en and "Tailor CV" in email_en

    # Failed Telegram delivery ONLY (no in_app / email) -> MUST NOT write DigestDeliveryLog
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "")
    failed_res = dispatch_saved_search_digest(
        user,
        channels=["telegram"],
        telegram_chat_id="999999",
        min_score=55.0,
        include_all_vacancies=True,
        dry_run=False,
        digest_date=today_str,
        language="en",
        allow_global_telegram_fallback=False,
    )
    assert failed_res["delivery"]["telegram"]["sent"] is False
    with Session(engine) as session:
        today_logs = session.exec(
            select(DigestDeliveryLog).where(
                DigestDeliveryLog.user_id == user.id,
                DigestDeliveryLog.digest_date == today_str,
            )
        ).all()
        assert len(today_logs) == 0


def test_digest_settings_endpoints_and_telegram_commands():
    _user, headers = _make_user("dig_cfg")
    r_get = client.get("/api/saved-searches/digest-settings", headers=headers)
    assert r_get.status_code == 200
    assert r_get.json()["min_score"] == 55.0

    r_put = client.put(
        "/api/saved-searches/digest-settings",
        headers=headers,
        json={
            "channels": ["in_app", "telegram"],
            "min_score": 70,
            "language": "ka",
            "telegram_chat_id": "777888999",
        },
    )
    assert r_put.status_code == 200
    body = r_put.json()
    assert body["channels"] == ["in_app", "telegram"]
    assert body["min_score"] == 70.0
    assert body["language"] == "ka"
    assert body["telegram_chat_id"] == "777888999"

    with Session(engine) as session:
        help_res = telegram_service.handle_bot_command("777888999", "/help", session)
        assert "/today" in help_res["reply_html"] and "/interviews" in help_res["reply_html"]
        start_res = telegram_service.handle_bot_command("777888999", "/start", session)
        assert "777888999" in start_res["reply_html"]
    assert escape_telegram_html("<script>&") == "&lt;script&gt;&amp;"


def test_linkedin_skills_extraction_blank_cv_ai_optimize_and_georgian_dates(monkeypatch):
    from app.services.gemini_service import gemini_service

    monkeypatch.setattr(gemini_service, "api_key", "")
    user, headers = _make_user("cv_li")

    # Save profile with dict skills structure {"core": [...], "secondary": [...]}
    gt_put = client.put(
        "/api/ground-truth",
        headers=headers,
        json={
            "candidate": {"full_name": "Nino Beridze", "email": user.email, "headline": "Financial Analyst"},
            "skills": {"core": ["Excel", "IFRS", "SQL"], "secondary": ["Power BI"]},
            "work_history": [],
            "education": [{"degree": "B.Sc. Economics", "institution": "TSU", "dates": "2020-2024"}],
        },
    )
    assert gt_put.status_code == 200

    li = client.post(
        "/api/profile/optimize-linkedin",
        headers=headers,
        json={"target_role": "Junior Financial Analyst", "language": "ka"},
    )
    assert li.status_code == 200
    li_data = li.json()
    assert "core" not in li_data["top_15_skills"]
    assert "secondary" not in li_data["top_15_skills"]
    assert "Excel" in li_data["top_15_skills"] and "IFRS" in li_data["top_15_skills"]

    # Create blank Georgian CV & run AI Optimize
    created = client.post(
        "/api/cv-versions",
        headers=headers,
        json={"title": "ცარიელი CV (ქარ)", "language": "ka", "edition": "minimalist", "blank": True},
    )
    assert created.status_code == 200
    ver = created.json()
    assert ver["structured_json"]["target_role"] == "უსათაურო პოზიცია"

    opt = client.post(
        f"/api/cv-versions/{ver['id']}/ai-optimize",
        headers=headers,
        json={
            "target_role": "ფინანსური ანალიტიკოსი",
            "language": "ka",
            "structured_json": {
                **ver["structured_json"],
                "skills": ["Excel", "SQL", "excel", "IFRS"],
                "summary": "",
            },
        },
    )
    assert opt.status_code == 200
    opt_data = opt.json()
    assert opt_data["version"]["version_number"] == 2
    assert len(opt_data["version"]["structured_json"]["skills"]) == 3  # deduplicated
    assert len(opt_data["version"]["structured_json"]["summary"]) > 20
    assert opt_data["changes_summary"]

    # Georgian & relative published date parsing
    dt_today, s_today = parse_portal_published_at("დღეს")
    assert dt_today is not None and s_today == datetime.now(UTC).date().isoformat()
    dt_yday, _ = parse_portal_published_at("გუშინ")
    assert dt_yday is not None and dt_yday.date() == (datetime.now(UTC) - timedelta(days=1)).date()
    dt_hr, _ = parse_portal_published_at("3 საათის წინ")
    assert dt_hr is not None
    dt_ka_mo, _ = parse_portal_published_at("24 ნოემბერი")
    assert dt_ka_mo is not None and dt_ka_mo.month == 11 and dt_ka_mo.day == 24

    # Interview prep object normalization (prevents React child object crash)
    normalized = _normalize_str_list([{"question": "What are your 90-day goals?"}, "Plain string"])
    assert normalized == ["What are your 90-day goals?", "Plain string"]

    # deadline_soon sort returns 200 cleanly
    jobs_res = client.get("/api/jobs", params={"sort_by": "deadline_soon", "min_score": 0, "limit": 5}, headers=headers)
    assert jobs_res.status_code == 200
