"""Database basics: the Base class every table inherits from, and a way to make an engine."""
from functools import lru_cache

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session

from app.config import get_database_url


class Base(DeclarativeBase):
    pass


def make_engine(url: str) -> Engine:
    # pool_pre_ping checks a connection is alive before using it (Neon can close idle ones).
    return create_engine(url, pool_pre_ping=True)


@lru_cache
def get_engine() -> Engine:
    """The one real engine the running app uses (made on first use, then reused)."""
    return make_engine(get_database_url())


def get_session():
    """FastAPI gives each request its own Session and closes it afterwards.

    Tests replace this function with one that uses the test database.
    """
    with Session(get_engine()) as session:
        yield session
