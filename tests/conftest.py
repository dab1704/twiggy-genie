"""Shared test setup.

Normal mode: tests run in-process and only ever touch TEST_DATABASE_URL.
Live mode (--base-url https://...): the same API tests run against a running server.
Tests that need direct database access are skipped in live mode.
"""
import os

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.config import get_database_url, get_test_database_url
from app.db import Base, get_session, make_engine
from app.main import app
from app.seed import seed
from app import models  # noqa: F401  (registers every table before create_all)


def pytest_addoption(parser):
    parser.addoption("--base-url", default=None, help="Run API tests against this live server instead of in-process.")


def _same_database(a: str, b: str) -> bool:
    a, b = make_url(a), make_url(b)
    return (a.host, a.port, a.database) == (b.host, b.port, b.database)


def pytest_sessionstart(session):
    """Stop before any test runs if the test database could be the real one."""
    if session.config.getoption("--base-url"):
        return  # live mode never touches a database directly
    if not os.environ.get("TEST_DATABASE_URL"):
        pytest.exit("TEST_DATABASE_URL is not set. Refusing to run tests.", returncode=2)
    if os.environ.get("DATABASE_URL") and _same_database(get_test_database_url(), get_database_url()):
        pytest.exit("TEST_DATABASE_URL points at the same database as DATABASE_URL. Refusing to run.", returncode=2)


@pytest.fixture(scope="session")
def live_url(request):
    return request.config.getoption("--base-url")


@pytest.fixture(scope="session")
def engine(live_url):
    if live_url:
        pytest.skip("needs direct database access (not available with --base-url)")
    engine = make_engine(get_test_database_url())
    Base.metadata.drop_all(engine)  # start from an empty test database
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.fixture(scope="session")
def client(live_url, request):
    """An HTTP client for the API: in-process with the test database, or a live server."""
    if live_url:
        with httpx.Client(base_url=live_url, timeout=30) as http:
            yield http
        return

    test_engine = request.getfixturevalue("engine")  # the one shared, freshly created test database
    seed(test_engine)  # the API needs restaurants (for cities)

    def test_session():
        with Session(test_engine) as session:
            yield session

    app.dependency_overrides[get_session] = test_session
    with TestClient(app) as http:
        yield http
    app.dependency_overrides.clear()
