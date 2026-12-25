"""Shared test setup. Tests only ever touch TEST_DATABASE_URL."""
import os

import pytest
from sqlalchemy.engine import make_url

from app.config import get_database_url, get_test_database_url
from app.db import Base, make_engine


def _same_database(a: str, b: str) -> bool:
    a, b = make_url(a), make_url(b)
    return (a.host, a.port, a.database) == (b.host, b.port, b.database)


def pytest_sessionstart(session):
    """Stop before any test runs if the test database could be the real one."""
    if not os.environ.get("TEST_DATABASE_URL"):
        pytest.exit("TEST_DATABASE_URL is not set. Refusing to run tests.", returncode=2)
    if os.environ.get("DATABASE_URL") and _same_database(get_test_database_url(), get_database_url()):
        pytest.exit("TEST_DATABASE_URL points at the same database as DATABASE_URL. Refusing to run.", returncode=2)


@pytest.fixture(scope="session")
def engine():
    engine = make_engine(get_test_database_url())
    import app.models  # noqa: F401  (makes sure every table is registered before create_all)

    Base.metadata.drop_all(engine)  # start from an empty test database
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()
