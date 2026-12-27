"""Genie's memory, all in the database, so a restart loses nothing.

Each function opens its own short session, so no connection is held while we wait for a model.
The database calls are slow and blocking, so each one runs in a worker thread (@in_worker_thread).
That way one chat never pauses the whole server. Callers must "await" them.
"""
from datetime import timedelta
from functools import wraps

from sqlalchemy import delete, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.db import Base, get_engine
from app.models import ChatMessage, ChatSession, LLMCall, now_utc

# A chat lock ends by itself after this. Locks left by a stopped server are also freed when the app starts.
BUSY_FOR = timedelta(minutes=3)


def open_session() -> Session:
    """Tests replace this function so the chat uses the test database."""
    return Session(get_engine())


def in_worker_thread(function):
    @wraps(function)
    async def wrapper(*args, **kwargs):
        return await run_in_threadpool(function, *args, **kwargs)

    return wrapper


@in_worker_thread
def claim(user_id: int) -> bool:
    """Mark this user's chat as busy. False if a message is already being handled."""
    with open_session() as session:
        if session.get(ChatSession, user_id) is None:
            session.add(ChatSession(user_id=user_id, state="BROWSING", data={}))
            try:
                session.commit()
            except IntegrityError:  # another request made it first
                session.rollback()
        # One UPDATE that checks and sets together, so two requests cannot both win.
        result = session.execute(
            update(ChatSession)
            .where(ChatSession.user_id == user_id,
                   or_(ChatSession.busy_until.is_(None), ChatSession.busy_until < now_utc()))
            .values(busy_until=now_utc() + BUSY_FOR)
        )
        session.commit()
        return result.rowcount == 1


@in_worker_thread
def release(user_id: int) -> None:
    with open_session() as session:
        session.execute(update(ChatSession).where(ChatSession.user_id == user_id).values(busy_until=None))
        session.commit()


@in_worker_thread
def make_new_tables() -> None:
    """Called when the app starts. Makes tables that do not exist yet. It never changes or empties one that does."""
    with open_session() as session:
        Base.metadata.create_all(session.get_bind())


@in_worker_thread
def free_old_locks() -> None:
    """Called when the app starts: a message that was running in the old process will never finish."""
    with open_session() as session:
        session.execute(update(ChatSession).where(ChatSession.busy_until.is_not(None)).values(busy_until=None))
        session.commit()


@in_worker_thread
def load(user_id: int) -> tuple[str, dict]:
    """(state, data)."""
    with open_session() as session:
        chat = session.get(ChatSession, user_id)
        return (chat.state, dict(chat.data)) if chat else ("BROWSING", {})


@in_worker_thread
def save(user_id: int, state: str, data: dict) -> None:
    with open_session() as session:
        session.execute(update(ChatSession).where(ChatSession.user_id == user_id).values(state=state, data=data))
        session.commit()


@in_worker_thread
def add_message(user_id: int, role: str, content: str) -> None:
    with open_session() as session:
        session.add(ChatMessage(user_id=user_id, role=role, content=content))
        session.commit()


@in_worker_thread
def messages(user_id: int, last: int = 100) -> list[dict]:
    with open_session() as session:
        rows = session.scalars(
            select(ChatMessage).where(ChatMessage.user_id == user_id).order_by(ChatMessage.id.desc()).limit(last)
        ).all()
        return [{"role": m.role, "content": m.content, "created_at": m.created_at.isoformat()} for m in reversed(rows)]


@in_worker_thread
def reset(user_id: int) -> None:
    """Forget the chat and any pending confirmation. The cart and orders are not touched."""
    with open_session() as session:
        session.execute(delete(ChatMessage).where(ChatMessage.user_id == user_id))
        session.execute(update(ChatSession).where(ChatSession.user_id == user_id).values(state="BROWSING", data={}))
        session.commit()


@in_worker_thread
def record_llm_calls(user_id: int, records: list[dict]) -> None:
    if not records:
        return
    with open_session() as session:
        session.add_all([LLMCall(user_id=user_id, **record) for record in records])
        session.commit()
