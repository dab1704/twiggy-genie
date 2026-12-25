"""Reads settings from environment variables. Secrets are never written in files."""
import os


def _fix_driver(url: str) -> str:
    # Neon gives "postgresql://...". SQLAlchemy needs to be told to use the psycopg driver.
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url[len("postgresql://"):]
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url[len("postgres://"):]
    return url


def _read(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        # Only the variable NAME is in the message, never its value.
        raise RuntimeError(f"Environment variable {name} is not set")
    return _fix_driver(value)


def get_database_url() -> str:
    return _read("DATABASE_URL")


def get_test_database_url() -> str:
    return _read("TEST_DATABASE_URL")
