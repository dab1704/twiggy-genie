"""Loads restaurants and dishes from data/*.json into the database.

Safe to run many times: a row that already exists is updated, never duplicated.
Run it with:  python -m app.seed   (uses DATABASE_URL)
"""
import json
from pathlib import Path

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Engine

from app.config import get_database_url
from app.db import Base, make_engine
from app.models import Dish, Restaurant
from app.rules import looks_like_injection

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def _load(filename: str) -> list[dict]:
    with open(DATA_DIR / filename, encoding="utf-8") as f:
        return json.load(f)


def _upsert(conn, model, rows: list[dict]) -> None:
    """Bulk insert; if the id already exists, overwrite the other columns."""
    stmt = insert(model)
    changeable = {c.name: stmt.excluded[c.name] for c in model.__table__.columns if c.name != "id"}
    stmt = stmt.on_conflict_do_update(index_elements=["id"], set_=changeable)
    conn.execute(stmt, rows)


def seed(engine: Engine) -> None:
    Base.metadata.create_all(engine)

    restaurants = _load("restaurants.json")
    for r in restaurants:
        r["description_flagged"] = looks_like_injection(r["description"])

    dishes = _load("dishes.json")  # allergens stay exactly as in the file: [] means none

    with engine.begin() as conn:  # one transaction: all or nothing
        _upsert(conn, Restaurant, restaurants)
        _upsert(conn, Dish, dishes)


if __name__ == "__main__":
    seed(make_engine(get_database_url()))
    print("Seed done.")
