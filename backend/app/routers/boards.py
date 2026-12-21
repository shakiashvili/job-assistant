"""Private subscriptions to public employer boards. The provider constructs every request URL."""
import asyncio
import logging
import re
import time
import uuid
from typing import Any
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, select, update

from ..db.database import engine
from ..db.models import EmployerBoard, User
from ..db.profile_repository import ground_truth_store
from ..services.auth_service import get_current_user
from ..services.profile_service import profile_service
from ..services.scrapers.ats_board_scraper import AshbyScraper, GreenhouseScraper, LeverScraper
from ..services.scrapers.scraper_orchestrator import scraper_orchestrator

router = APIRouter(prefix="/api/boards", tags=["Employer watchlist"])
HOSTS = {"boards.greenhouse.io": "greenhouse", "job-boards.greenhouse.io": "greenhouse",
         "jobs.lever.co": "lever", "jobs.ashbyhq.com": "ashby"}
LOG = logging.getLogger(__name__)
LIMIT = asyncio.Semaphore(3)


class BoardInput(BaseModel):
    provider: str = ""
    slug: str = Field(min_length=1, max_length=500)
    label: str = Field(default="", max_length=100)


class BoardEdit(BaseModel):
    agency: bool | None = None
    paused: bool | None = None
    label: str | None = Field(default=None, min_length=1, max_length=100)


def resolve_board(entry: BoardInput) -> tuple[str, str]:
    provider, slug = entry.provider.strip().lower(), entry.slug.strip()
    if "://" in slug:
        try:
            url = urlsplit(slug)
            provider = HOSTS.get(url.netloc.lower(), "") if url.scheme == "https" else ""
            slug = url.path.strip("/").split("/")[0]
        except ValueError:
            provider = ""
    if provider not in HOSTS.values() or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}", slug):
        raise HTTPException(422, "Use a supported HTTPS careers URL or a board slug.")
    return provider, slug.lower()


def public(b: EmployerBoard) -> dict[str, Any]:
    state = b.scan_state or {}
    host = {"greenhouse": "job-boards.greenhouse.io", "lever": "jobs.lever.co", "ashby": "jobs.ashbyhq.com"}[b.provider]
    return b.model_dump(exclude={"user_id", "lease", "lease_until", "scan_state"}) | {
        "busy": b.lease_until > time.time(), "agency": state.get("agency"),
        "source_url": f"https://{host}/{b.slug}", "retry_at": state.get("retry_at", 0),
        "stale": bool(b.last_success and b.status not in ("ok", "empty", "filtered")),
    }


def owned(session: Session, key: int, uid: int | None) -> EmployerBoard:
    b = session.get(EmployerBoard, key)
    if not b or b.user_id != uid:
        raise HTTPException(404, "Board not found")
    return b


@router.get("")
def list_boards(user: User = Depends(get_current_user)):
    with Session(engine) as session:
        return [public(b) for b in session.exec(select(EmployerBoard).where(
            EmployerBoard.user_id == user.id).order_by(col(EmployerBoard.id).desc()))]


@router.post("")
def subscribe(entries: list[BoardInput], user: User = Depends(get_current_user)):
    if not user.id or not 1 <= len(entries) <= 50:
        raise HTTPException(422, "Add 1–50 boards")
    unique = {resolve_board(e): e.label.strip() for e in entries}
    with Session(engine) as session:
        current = session.exec(select(EmployerBoard).where(EmployerBoard.user_id == user.id)).all()
        for existing in current:
            unique.pop((existing.provider, existing.slug), None)
        if len(current) + len(unique) > 100:
            raise HTTPException(409, "Watchlist limit is 100 boards")
        for (provider, slug), label in unique.items():
            session.add(EmployerBoard(user_id=user.id, provider=provider, slug=slug, label=label or slug))
        try:
            session.commit()
        except IntegrityError:
            session.rollback()
            raise HTTPException(409, "Board list changed. Reload and retry.")
    return {"added": len(unique)}


@router.patch("/{key}")
def edit(key: int, changes: BoardEdit, user: User = Depends(get_current_user)):
    with Session(engine) as session:
        b = owned(session, key, user.id)
        if changes.label and changes.label.strip():
            b.label = changes.label.strip()
        if changes.agency is not None:
            b.scan_state = {**(b.scan_state or {}), "agency": changes.agency}
        if changes.paused is not None:
            b.paused = changes.paused
            if b.paused:
                b.lease, b.lease_until = "", 0
            b.next_scan = int((b.scan_state or {}).get("retry_at", 0))
        session.add(b)
        session.commit()
        session.refresh(b)
        return public(b)


@router.delete("/{key}")
def unsubscribe(key: int, user: User = Depends(get_current_user)):
    with Session(engine) as session:
        session.delete(owned(session, key, user.id))
        session.commit()
    return {"removed": True}


async def fetch_board(b: EmployerBoard, skills: dict[str, Any]) -> tuple[list[dict[str, Any]], int, int]:
    cfg = profile_service.get_search_queries_for_profile(skills)
    keys = list(dict.fromkeys([str(x).lower() for x in (
        (skills.get("target_roles") or []) + (cfg.get("domain_keywords") or [])[:12] +
        (cfg.get("adjacent_keywords") or [])[:4]) if x]))
    langs = skills.get("spoken_languages") or ["English", "Georgian"]
    adapter: Any = {"greenhouse": GreenhouseScraper, "lever": LeverScraper, "ashby": AshbyScraper}[b.provider]()
    adapter.watch = True
    adapter.offset = b.cursor
    adapter.previous_page = (b.scan_state or {}).get("previous_page", "")
    read = adapter._scrape_company if b.provider == "lever" else adapter._scrape_board
    try:
        jobs = await read(b.slug, keys, langs)
    except ValueError as exc:
        if str(exc) == "repeated_page":
            raise
        if adapter.retry_seconds:
            b.scan_state = {**(b.scan_state or {}), "retry_at": int(time.time()) + adapter.retry_seconds}
        reason = {401: "blocked", 403: "blocked", 404: "invalid_board", 429: "rate_limited",
                  200: "parser_error", 503: "unavailable"}.get(adapter.last_http_status, "network_error")
        raise ValueError(reason)
    b.scan_state = {**(b.scan_state or {}), "previous_page": adapter.previous_page if adapter.next_offset else ""}
    valid = []
    for job in jobs:
        link = urlsplit(job["url"])
        if link.scheme != "https" or not link.hostname or link.hostname in {
            "boards-api.greenhouse.io", "api.lever.co", "api.ashbyhq.com"
        }:
            continue
        if job["external_id"].endswith("-"):
            job["external_id"] += str(uuid.uuid5(uuid.NAMESPACE_URL, job["url"]))
        valid.append(job)
    return valid, adapter.fetched, adapter.next_offset


async def refresh(key: int, uid: int, scheduled: bool = False):
    now = int(time.time())
    token = uuid.uuid4().hex
    with Session(engine, expire_on_commit=False) as session:
        board = owned(session, key, uid)
        if (board.scan_state or {}).get("retry_at", 0) > now:
            raise HTTPException(429, "Provider retry window is still active")
        criteria: list[Any] = [EmployerBoard.id == key, EmployerBoard.user_id == uid,
                    col(EmployerBoard.paused).is_(False), EmployerBoard.lease_until <= now]
        if scheduled:
            criteria.append(EmployerBoard.next_scan <= now)
        claim = session.exec(update(EmployerBoard).where(*criteria).values(lease=token, lease_until=now + 300))
        session.commit()
        if claim.rowcount != 1:
            raise HTTPException(409, "Board paused or already refreshing")
        user = session.get(User, uid)
        email = user.email if user and user.is_active else ""
    status = "profile_required"
    cursor, count, accepted = board.cursor, board.found, board.matched
    try:
        profile = ground_truth_store.get_profile_record(owner_email=email, user_id=uid) if email else None
        skills = dict(profile.parsed_skills or {}) if profile else {}
        if skills.get("all_skills") or skills.get("user_uploaded") or skills.get("target_roles"):
            async with LIMIT:
                jobs, fetched, next_offset = await asyncio.wait_for(fetch_board(board, skills), 45)
            with Session(engine) as check:
                current = owned(check, key, uid)
                if current.paused or current.lease != token:
                    return public(current)
            if jobs:
                await asyncio.to_thread(scraper_orchestrator.ingest_scraped_jobs, jobs, owner_email=email, user_id=uid)
            count = fetched + (count if cursor else 0)
            accepted = len(jobs) + (accepted if cursor else 0)
            cursor = next_offset
            status = "partial" if cursor else ("ok" if accepted else ("filtered" if count else "empty"))
    except HTTPException:
        raise
    except TimeoutError:
        status = "timeout"
    except ValueError as exc:
        status = str(exc) if str(exc) in {"invalid_board", "blocked", "rate_limited", "network_error", "unavailable", "repeated_page"} else "parser_error"
    except Exception:
        LOG.warning("Board refresh failed for id=%d", key, exc_info=True)
        status = "error"
    done = int(time.time())
    success = status in {"ok", "empty", "filtered"}
    with Session(engine) as session:
        current = owned(session, key, uid)
        if current.lease != token or current.paused:
            return public(current)
        state = dict(board.scan_state or {})
        state["agency"] = (current.scan_state or {}).get("agency")
        delay = 21600 if success else 60 if status == "partial" else 1800
        retry_at = int(state.get("retry_at", 0))
        if retry_at <= done:
            state["retry_at"] = 0
        session.exec(update(EmployerBoard).where(col(EmployerBoard.id) == key, col(EmployerBoard.lease) == token).values(
            scan_state=state,
            status=status, found=count, matched=accepted, cursor=cursor, last_checked=done,
            last_success=done if success else board.last_success, lease="", lease_until=0,
            next_scan=retry_at if retry_at > done else done + delay))
        session.commit()
        return public(owned(session, key, uid))


@router.post("/{key}/refresh")
async def refresh_one(key: int, user: User = Depends(get_current_user)):
    return await refresh(key, int(user.id or 0))


async def board_worker():
    while True:
        await asyncio.sleep(60)
        try:
            now = int(time.time())
            with Session(engine) as session:
                due = session.exec(select(EmployerBoard.id, EmployerBoard.user_id).where(
                    col(EmployerBoard.paused).is_(False), EmployerBoard.next_scan <= now,
                    EmployerBoard.lease_until <= now).order_by(
                    col(EmployerBoard.next_scan), col(EmployerBoard.id)).limit(6)).all()
            await asyncio.gather(*(refresh(int(key), uid, True) for key, uid in due if key), return_exceptions=True)
        except Exception:
            LOG.exception("Board scheduler could not load due work")
