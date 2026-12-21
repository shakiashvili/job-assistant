"""Atomic, independent daily dispatch ownership across API workers."""
import time
from sqlmodel import select
from uuid import uuid4

from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, update

from ..db.database import engine
from ..db.models import DeliveryClaim


def acquire(key: str) -> str | None:
    token = uuid4().hex
    now = int(time.time())
    fields = dict(owner=token, state="sending", expires=now + 600)
    with Session(engine) as session:
        session.add(DeliveryClaim(key=key, owner=token, state="sending", expires=now + 600))
        try:
            session.commit()
        except IntegrityError:
            session.rollback()
            # Expired sends have unknown outcomes. Never repeat without reconciliation.
            result = session.exec(update(DeliveryClaim).where(
                col(DeliveryClaim.key) == key, col(DeliveryClaim.state) == "retry",
                col(DeliveryClaim.expires) <= now).values(**fields))
            session.commit()
            if not result.rowcount:
                return None
    return token


def finish(key: str, token: str, state: str) -> None:
    with Session(engine) as session:
        session.exec(update(DeliveryClaim).where(
            col(DeliveryClaim.key) == key, col(DeliveryClaim.owner) == token,
            col(DeliveryClaim.state) == "sending").values(state=state, expires=int(time.time()) + 300))
        session.commit()

def history(user_id: int) -> list[dict[str, str]]:
    prefix = f"digest:{user_id}:"
    with Session(engine) as session:
        claims = session.exec(select(DeliveryClaim).where(
            col(DeliveryClaim.key).startswith(prefix)
        ).order_by(col(DeliveryClaim.key).desc()).limit(30)).all()
        return [{"date": row.key.split(":")[2], "channel": row.key.split(":")[3],
                 "state": "pending" if row.state == "sending" and row.expires > time.time() else
                 {"done": "confirmed", "retry": "rejected"}.get(row.state, "uncertain")}
                for row in claims]


def reconcile(user_id: int, day: str, channel: str, received: bool) -> bool:
    """Explicit review only. Active workers and confirmed receipts cannot be overridden."""
    now = int(time.time())
    with Session(engine) as session:
        result = session.exec(update(DeliveryClaim).where(
            col(DeliveryClaim.key) == f"digest:{user_id}:{day}:{channel}",
            (col(DeliveryClaim.state) == "uncertain") |
            ((col(DeliveryClaim.state) == "sending") & (col(DeliveryClaim.expires) <= now)),
        ).values(state="done" if received else "retry", expires=now))
        session.commit()
        return bool(result.rowcount)
