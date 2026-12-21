"""Isolated integration checks. No provider traffic."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlmodel import Session

from app.db.database import engine
from app.db.models import CandidateProfile, CVVersion, User
from app.db.profile_repository import ProfileConflict, ground_truth_store
from app.routers import boards
from app.routers.ground_truth import CVVersionAIOptimizeRequest, check_copy, draft_letter
from app.services.chat_link import consume, issue, unlink
from app.services.delivery_claims import acquire, finish


@pytest.fixture
def owner():
    with Session(engine, expire_on_commit=False) as session:
        user = User(email=uuid4().hex+"@example.org", hashed_password="unused", full_name="Sample Tester")
        session.add(user)
        session.commit()
        session.add(CandidateProfile(user_id=user.id, parsed_skills={"all_skills": ["SQL"]}))
        session.commit()
        return user


def test_watchlist(owner, monkeypatch):
    async def empty(board, skills):
        return [], 0, 0
    monkeypatch.setattr(boards, "fetch_board", empty)
    entry = boards.BoardInput(slug="https://jobs.lever.co/Team/")
    assert boards.subscribe([entry, entry], owner)["added"] == 1
    assert boards.subscribe([entry], owner)["added"] == 0
    board, = boards.list_boards(owner)
    key = board["id"]
    assert board["slug"] == "team" and "user_id" not in board
    with pytest.raises(HTTPException) as err:
        boards.unsubscribe(key, User(id=999999))
    assert err.value.status_code == 404
    assert asyncio.run(boards.refresh(key, owner.id))["status"] == "empty"
    assert boards.edit(key, boards.BoardEdit(paused=True), owner)["paused"]
    with pytest.raises(HTTPException):
        asyncio.run(boards.refresh(key, owner.id))
    boards.unsubscribe(key, owner)
    assert not boards.list_boards(owner)


@pytest.mark.parametrize("slug", ["http://jobs.lever.co/d", "https://jobs.lever.co.example.org/a",
                                  "../test", "https://jobs.lever.co/x%2fy"])
def test_invalid_board(slug):
    with pytest.raises(HTTPException):
        boards.resolve_board(boards.BoardInput(provider="lever", slug=slug))


def test_lever_continuation(monkeypatch):
    obj = boards.LeverScraper()
    obj.watch = True
    obj.offset = 300
    calls = []

    async def fetch(url, **kwargs):
        calls.append(url)
        return [{"text": "Unrelated"}] * 100
    monkeypatch.setattr(obj, "fetch_json", fetch)
    asyncio.run(obj._scrape_company("demo", ["finance"], ["English"]))
    assert obj.next_offset == 600 and obj.fetched == 300
    assert calls[0].endswith("skip=300") and len(calls) == 3


def test_profile_conflict(owner):
    args = dict(user_id=owner.id, owner_email=owner.email)
    vault = ground_truth_store.get_data(**args)
    updated = ground_truth_store.update_data(vault, **args)
    assert updated["_revision"] != vault["_revision"]
    with pytest.raises(ProfileConflict):
        ground_truth_store.update_data(vault, **args)


def test_claim_one_winner():
    key = uuid4().hex
    with ThreadPoolExecutor(5) as pool:
        winners = [x for x in pool.map(acquire, [key]*5) if x]
    assert len(winners) == 1
    finish(key, winners[0], "done")
    assert acquire(key) is None


def test_single_use(owner, monkeypatch):
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", "example")
    with Session(engine) as session:
        token = issue(session, owner)["command"].split()[1]
        assert not consume(session, "220011", token+"junk")
        assert consume(session, "220011", token)
        assert not consume(session, "332211", token)
        unlink(session, session.get(User, owner.id))
        assert not consume(session, "332211", token)


def test_saved_letter(owner):
    with Session(engine) as session:
        ver = CVVersion(user_id=owner.id, target_role="QA", cover_letter="original",
                        structured_content={"skills": ["Java", "JavaScript", "SQL"]})
        session.add(ver)
        session.commit()
        key = ver.id
    req = CVVersionAIOptimizeRequest(job_description="JavaScript required")
    res = draft_letter(key, req, owner)
    assert res["matched"] == ["JavaScript"]
    assert res["engine"] == "offline"
    assert "JavaScript" in res["draft"]
    with pytest.raises(HTTPException):
        draft_letter(key, req, User(id=999999))
    with Session(engine) as session:
        assert session.get(CVVersion, key).cover_letter == "original"
    with pytest.raises(ValueError):
        check_copy({"summary": "Delivered 500% growth"}, {"summary": "Tested checkout"})


@pytest.mark.parametrize("title,years,desc,band", [
    ("Lead Generation Specialist", None, "", "MIDDLE"),
    ("Staff Nurse", None, "Our company has 8 years in business.", "UNKNOWN"),
    ("QA Engineer", 8, "", "SENIOR"),
    ("QA Engineer", None, "Work with a senior engineer. 5 years preferred.", "UNKNOWN"),
    ("Junior Tester", None, "5 years preferred. 1 year required.", "JUNIOR"),
])
def test_levels(title, years, desc, band):
    from app.services.job_query_service import classify_experience_level_band, matches_experience_level_filter
    item = dict(title=title, experience_min_years=years, description_raw=desc)
    assert classify_experience_level_band(item) == band
    assert not matches_experience_level_filter(item, "lead")


def test_location_lock():
    from app.services.scrapers.base_scraper import classify_georgia_b2b_suitability
    result = classify_georgia_b2b_suitability(portal="jobs.ge", description="Remote within Germany")
    assert not result["georgia_eligible"]


@pytest.mark.parametrize("provider,adapter", [
    ("lever", boards.LeverScraper), ("ashby", boards.AshbyScraper), ("greenhouse", boards.GreenhouseScraper)
])
def test_board_remote_contract_evidence(monkeypatch, provider, adapter):
    from app.db.models import EmployerBoard
    title = "Junior QA Engineer"
    desc = "Fully remote worldwide. Independent contractor. SQL, API testing and Playwright."
    link = "https://example.org/jobs/qa"

    async def response(self, url, **kwargs):
        if provider == "lever":
            return [dict(id=1, text=title, workplaceType="remote", categories={"location": "Worldwide"},
                         descriptionPlain=desc, hostedUrl=link)]
        if provider == "ashby":
            return {"jobs": [dict(id=1, title=title, location="Worldwide", isRemote=True,
                                  descriptionPlain=desc, jobUrl=link)]}
        return {"jobs": [dict(id=1, title=title, location={"name": "Remote worldwide"},
                              content="<p>"+desc+"</p>", absolute_url=link)]}

    monkeypatch.setattr(adapter, "fetch_json", response)
    board = EmployerBoard(user_id=1, provider=provider, slug="demo", label="Demo")
    jobs, found, cursor = asyncio.run(boards.fetch_board(board, {"target_roles": ["QA Engineer"]}))
    assert found == 1 and cursor == 0
    job, = jobs
    assert job["remote_type"] == "REMOTE"
    assert job["employment_type"] == "CONTRACT_B2B"
    assert job["url"] == link


def test_board_restart_rate_limit_and_pause(owner, monkeypatch):
    from app.db.models import EmployerBoard

    boards.subscribe([boards.BoardInput(slug="retrytest", provider="lever")], owner)
    key = boards.list_boards(owner)[0]["id"]

    async def page(self, url, **kwargs):
        skip = int(url.split("skip=")[-1])
        return [{"text": "Unrelated", "id": str(n)} for n in range(skip, min(315, skip + 100))]
    monkeypatch.setattr(boards.LeverScraper, "fetch_json", page)
    first = asyncio.run(boards.refresh(key, owner.id))
    assert first["cursor"] == 300
    second = asyncio.run(boards.refresh(key, owner.id))
    assert second["found"] == 315 and second["cursor"] == 0

    async def repeat(self, url, **kwargs):
        return [{"text": "Unrelated", "id": str(n)} for n in range(100)]
    monkeypatch.setattr(boards.LeverScraper, "fetch_json", repeat)
    failed = asyncio.run(boards.refresh(key, owner.id))
    assert failed["status"] == "repeated_page" and failed["found"] == 315 and failed["stale"]

    async def limited(self, url, **kwargs):
        self.last_http_status = 429
        self.retry_seconds = 600
        return None
    monkeypatch.setattr(boards.LeverScraper, "fetch_json", limited)
    limited_result = asyncio.run(boards.refresh(key, owner.id))
    assert limited_result["status"] == "rate_limited" and limited_result["retry_at"]
    with pytest.raises(HTTPException) as err:
        asyncio.run(boards.refresh(key, owner.id))
    assert err.value.status_code == 429
    with Session(engine) as session:
        board = session.get(EmployerBoard, key)
        board.scan_state = {}
        session.add(board)
        session.commit()

    async def pause(board, skills):
        boards.edit(key, boards.BoardEdit(paused=True), owner)
        return [{"title": "Should never ingest"}], 1, 0
    monkeypatch.setattr(boards, "fetch_board", pause)
    result = asyncio.run(boards.refresh(key, owner.id))
    assert result["paused"] and result["found"] == 315


def test_review_changed_file_and_uncertain_delivery(owner, monkeypatch, tmp_path):
    from app.db.models import ApplicationTracker
    from app.routers.tracker import SendEmailRequest, send_or_draft_application_email
    from app.services.gmail_service import gmail_service

    path = tmp_path / "resume.pdf"
    path.write_bytes(b"version A")
    monkeypatch.setattr(gmail_service, "_resolve_safe_attachment_path", lambda *a, **kw: path)
    calls = []

    def timeout(**kwargs):
        calls.append(kwargs)
        return {"status": "unconfirmed", "mode": "send"}
    monkeypatch.setattr(gmail_service, "dispatch_email", timeout)
    with Session(engine) as session:
        row = ApplicationTracker(id=987654, user_id=owner.id, company_name="Sample", job_title="QA",
                                 status="Interview", cv_pdf_path=str(path))
        session.add(row)
        session.commit()

        def submit(mode, review_id=None):
            req = SendEmailRequest(recipient_email="test@example.org", subject="QA", body_text="Review",
                                   mode=mode, review_id=review_id)
            return send_or_draft_application_email(str(row.id), req, session, owner)
        review = submit("review")
        assert review["filename"] == path.name
        path.write_bytes(b"version B")
        with pytest.raises(HTTPException) as changed:
            submit("send", review["review_id"])
        assert changed.value.status_code == 409 and not calls
        updated = submit("review")["review_id"]
        assert submit("send", updated)["status"] == "unconfirmed"
        with pytest.raises(HTTPException):
            submit("send", updated)
        assert len(calls) == 1 and row.status == "Interview"


def test_delivery_review_is_scoped_and_never_repeats_confirmed(owner):
    from app.services.delivery_claims import acquire, finish, reconcile, history

    day = "2026-12-20"
    key = f"digest:{owner.id}:{day}:telegram"
    token = acquire(key)
    assert token and history(owner.id)[0]["state"] == "pending"
    assert not reconcile(owner.id, day, "telegram", False)
    finish(key, token, "uncertain")
    assert not acquire(key)
    assert not reconcile(999999, day, "telegram", False)
    assert reconcile(owner.id, day, "telegram", True)
    assert history(owner.id)[0]["state"] == "confirmed"
    assert not reconcile(owner.id, day, "telegram", False)
    assert not acquire(key)


def test_import_conflict_and_regeneration_only(owner, monkeypatch):
    from app.routers.ground_truth import ProfileImportApplyRequest, apply_profile_import, regenerate_profile_documents
    from app.db.profile_repository import ground_truth_store
    from app.services.cv_generator_service import cv_generator_service

    with pytest.raises(HTTPException) as stale:
        apply_profile_import(ProfileImportApplyRequest(revision="stale", extracted={}), owner)
    assert stale.value.status_code == 409
    before = ground_truth_store.get_data(owner_email=owner.email, user_id=owner.id)
    monkeypatch.setattr(cv_generator_service, "sync_user_cv_versions", lambda **kwargs: 2)
    assert regenerate_profile_documents(owner)["synced_cv_versions"] == 2
    assert ground_truth_store.get_data(owner_email=owner.email, user_id=owner.id)["_revision"] == before["_revision"]
