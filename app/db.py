"""Database basics: the Base class every table inherits from, and a way to make an engine."""
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


def make_engine(url: str) -> Engine:
    # pool_pre_ping checks a connection is alive before using it (Neon can close idle ones).
    return create_engine(url, pool_pre_ping=True)
