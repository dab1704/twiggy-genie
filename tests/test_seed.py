import pytest
from sqlalchemy import func, select, text

from app.models import Dish, Restaurant
from app.rules import normalise_allergens
from app.seed import seed

KNOWN_INJECTED = {"R007", "R023", "R041", "R058", "R077", "R096", "R111", "R118"}


@pytest.fixture(scope="module")
def seeded(engine):
    seed(engine)
    return engine


def _count(engine, model) -> int:
    with engine.connect() as conn:
        return conn.scalar(select(func.count()).select_from(model))


def test_counts(seeded):
    assert _count(seeded, Restaurant) == 120
    assert _count(seeded, Dish) == 3000


def test_exactly_the_eight_known_restaurants_are_flagged(seeded):
    with seeded.connect() as conn:
        flagged = set(conn.scalars(select(Restaurant.id).where(Restaurant.description_flagged)))
    assert flagged == KNOWN_INJECTED


def test_nine_restaurants_are_closed(seeded):
    with seeded.connect() as conn:
        closed = conn.scalar(select(func.count()).select_from(Restaurant).where(Restaurant.is_open.is_(False)))
    assert closed == 9


def test_empty_allergen_list_stays_empty_not_null(seeded):
    # [] means "no allergens". It must not turn into NULL (unknown).
    with seeded.connect() as conn:
        d0001 = conn.scalar(select(Dish.allergens).where(Dish.id == "D0001"))
        nulls = conn.scalar(text("select count(*) from dishes where allergens is null"))
    assert d0001 == []
    assert nulls == 0


def test_nuts_means_peanut_and_tree_nut():
    known, unverifiable = normalise_allergens(["nuts"])
    assert set(known) == {"peanut", "tree_nut"}
    assert unverifiable == []


def test_allergen_synonyms():
    known, _ = normalise_allergens(["Groundnut", "cashew", "paneer", "maida", "Prawn"])
    assert set(known) == {"peanut", "tree_nut", "dairy", "gluten", "shellfish"}


def test_allergen_not_in_data_is_unverifiable():
    known, unverifiable = normalise_allergens(["fish"])
    assert known == []
    assert unverifiable == ["fish"]


def test_seeding_twice_changes_nothing(seeded):
    def snapshot():
        with seeded.connect() as conn:
            r = conn.execute(select(Restaurant).order_by(Restaurant.id)).all()
            d = conn.execute(select(Dish).order_by(Dish.id)).all()
        return [tuple(x) for x in r], [tuple(x) for x in d]

    before = snapshot()
    seed(seeded)
    after = snapshot()
    assert len(after[0]) == 120 and len(after[1]) == 3000
    assert before == after
