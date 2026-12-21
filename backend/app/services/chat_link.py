"""Short-lived proof of control for private bot conversations."""
import hashlib
import os
import secrets
import time

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, select, update

from ..db.models import DeliveryClaim, User
from .telegram_service import telegram_service


def check_bound(user: User, requested: str | None) -> None:
    if requested and requested.strip() != user.telegram_chat_id and (
        telegram_service.is_configured() or os.getenv("TELEGRAM_WEBHOOK_SECRET")
    ):
        raise HTTPException(409, "Link this private chat with a one-time code first.")


def issue(session: Session, user: User) -> dict:
    if not user.id or not os.getenv("TELEGRAM_WEBHOOK_SECRET", "").strip():
        raise HTTPException(503, "Set TELEGRAM_WEBHOOK_SECRET and configure the bot webhook first.")
    code = secrets.token_urlsafe(24)
    expires = int(time.time()) + 600
    session.merge(DeliveryClaim(key=f"link:{user.id}", owner=hashlib.sha256(code.encode()).hexdigest(),
                                state="pending", expires=expires))
    session.commit()
    return {"command": f"/start {user.id}_{code}", "expires": expires}


def consume(session: Session, chat: str, token: str) -> bool:
    raw, _, code = token.partition("_")
    if not raw.isdigit() or len(raw) > 10 or not code or not chat.isdigit():
        return False
    uid = int(raw)
    result = session.exec(update(DeliveryClaim).where(
        col(DeliveryClaim.key) == f"link:{uid}", col(DeliveryClaim.state) == "pending",
        col(DeliveryClaim.owner) == hashlib.sha256(code.encode()).hexdigest(),
        col(DeliveryClaim.expires) > int(time.time())).values(state="used"))
    if not result.rowcount:
        session.rollback()
        return False
    user = session.get(User, uid)
    exists = session.exec(select(User.id).where(col(User.telegram_chat_id) == chat)).first()
    if not user or not user.is_active or user.telegram_chat_id or exists:
        session.rollback()
        return False
    user.telegram_chat_id = chat
    session.add(user)
    session.add(DeliveryClaim(key="bound:" + chat, owner=raw, state="linked", expires=0))
    try:
        session.commit()
        return True
    except IntegrityError:
        session.rollback()
        return False


def unlink(session: Session, user: User) -> None:
    for key in [f"link:{user.id}", f"bound:{user.telegram_chat_id}"]:
        row = session.get(DeliveryClaim, key)
        if row and (key.startswith("link:") or row.owner == str(user.id)):
            session.delete(row)
    user.telegram_chat_id = None
    session.add(user)
    session.commit()
