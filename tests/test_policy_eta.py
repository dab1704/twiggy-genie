"""Unit tests for policy.py and eta.py. No database, no server."""
from types import SimpleNamespace

import pytest

from app.eta import eta, eta_breakdown, haversine_km
from app.policy import check_dish

ALL_ALLERGENS = ["dairy", "egg", "gluten", "peanut", "shellfish", "soy", "tree_nut"]


def user(diet="nonveg", allergens=()):
    return SimpleNamespace(diet=diet, allergens=list(allergens))


def dish(veg_type="veg", jain=False, allergens=()):
    return SimpleNamespace(veg_type=veg_type, jain_friendly=jain, allergens=None if allergens is None else list(allergens))


def code(u, d):
    result = check_dish(u, d)
    return result[0] if result else None


# ---------- diets ----------

@pytest.mark.parametrize(
    "diet, veg_type, jain, safe",
    [
        ("veg", "veg", False, True), ("veg", "egg", False, False), ("veg", "nonveg", False, False),
        ("eggetarian", "veg", False, True), ("eggetarian", "egg", False, True), ("eggetarian", "nonveg", False, False),
        ("jain", "veg", True, True), ("jain", "veg", False, False),
        ("jain", "egg", True, False), ("jain", "nonveg", True, False),
        ("nonveg", "veg", False, True), ("nonveg", "egg", False, True), ("nonveg", "nonveg", False, True),
    ],
)
def test_every_diet(diet, veg_type, jain, safe):
    result = code(user(diet), dish(veg_type, jain))
    assert (result is None) == safe
    if not safe:
        assert result == "DIET_CONFLICT"


def test_unknown_diet_is_never_safe():
    assert code(user("vegan"), dish()) == "DIET_CONFLICT"


def test_untracked_allergens_helper():
    from app.policy import untracked_allergens

    assert untracked_allergens(user(allergens=["fish", "peanut", "Sesame"])) == ["fish", "sesame"]
    assert untracked_allergens(user(allergens=["nuts"])) == []


def test_out_of_area_error_code_exists():
    from app.errors import STATUS

    assert STATUS["OUT_OF_AREA"] == 409


def test_reason_is_plain_text():
    reason = check_dish(user("veg"), dish("nonveg"))[1]
    assert reason.endswith(".") and reason[0].isupper()


# ---------- allergens ----------

@pytest.mark.parametrize("allergen", ALL_ALLERGENS)
def test_each_of_the_seven_allergens(allergen):
    u = user(allergens=[allergen])
    assert code(u, dish(allergens=[allergen])) == "ALLERGEN_CONFLICT"
    assert code(u, dish(allergens=[allergen, "soy"])) == "ALLERGEN_CONFLICT"
    assert code(u, dish(allergens=[])) is None  # [] means "no allergens"
    others = [a for a in ALL_ALLERGENS if a != allergen]
    assert code(u, dish(allergens=others)) is None


@pytest.mark.parametrize(
    "typed, blocks",
    [
        ("groundnut", ["peanut"]), ("Peanuts", ["peanut"]), ("cashew", ["tree_nut"]), ("almond", ["tree_nut"]),
        ("milk", ["dairy"]), ("paneer", ["dairy"]), ("ghee", ["dairy"]), ("maida", ["gluten"]), ("wheat", ["gluten"]),
        ("prawn", ["shellfish"]), ("shrimp", ["shellfish"]), ("crab", ["shellfish"]),
    ],
)
def test_synonyms(typed, blocks):
    u = user(allergens=[typed])
    for allergen in ALL_ALLERGENS:
        expected = "ALLERGEN_CONFLICT" if allergen in blocks else None
        assert code(u, dish(allergens=[allergen])) == expected


def test_nuts_means_both_peanut_and_tree_nut():
    u = user(allergens=["nuts"])
    assert code(u, dish(allergens=["peanut"])) == "ALLERGEN_CONFLICT"
    assert code(u, dish(allergens=["tree_nut"])) == "ALLERGEN_CONFLICT"
    assert code(u, dish(allergens=["dairy", "soy"])) is None


def test_fish_is_untracked_so_no_dish_is_safe():
    u = user(allergens=["fish"])
    for d in (dish(allergens=[]), dish(allergens=["dairy"]), dish("nonveg", allergens=[]), dish(allergens=None)):
        result = check_dish(u, d)
        assert result[0] == "ALLERGEN_CONFLICT"
        assert "fish" in result[1]


def test_fish_plus_a_known_allergen_is_still_all_unsafe():
    assert code(user(allergens=["peanut", "fish"]), dish(allergens=[])) == "ALLERGEN_CONFLICT"


def test_missing_allergen_data_is_unsafe_for_an_allergic_user_only():
    assert code(user(allergens=["peanut"]), dish(allergens=None)) == "ALLERGEN_CONFLICT"
    assert code(user(allergens=[]), dish(allergens=None)) is None


@pytest.mark.parametrize("entry", ["may contain peanut", "may_contain_peanut", "may contain traces", "sesame"])
def test_unclear_allergen_entries_are_unsafe_for_an_allergic_user(entry):
    assert code(user(allergens=["soy"]), dish(allergens=[entry])) == "ALLERGEN_CONFLICT"
    assert code(user(allergens=[]), dish(allergens=[entry])) is None


def test_diet_is_checked_before_allergens():
    assert code(user("veg", ["peanut"]), dish("nonveg", allergens=["peanut"])) == "DIET_CONFLICT"


def test_user_with_no_allergies_sees_everything_their_diet_allows():
    assert code(user("nonveg", []), dish("nonveg", allergens=ALL_ALLERGENS)) is None


# ---------- ETA ----------

def test_one_degree_of_latitude_is_about_111_km():
    assert haversine_km(0, 0, 1, 0) == pytest.approx(111.195, abs=0.01)


def test_same_point_is_zero_distance():
    assert haversine_km(12.9, 77.6, 12.9, 77.6) == 0


def test_hand_calculated_eta():
    # 0.1 degree of latitude = 6371 * 0.1 * pi / 180 = 11.1195 km
    # travel = 11.1195 km / 20 km/h * 60 = 33.358 min; prep 10; total 43.358 -> 43
    result = eta(0, 0, 0.1, 0, 10)
    assert result == {"distance_km": 11.12, "prep_min": 10, "travel_min": 33, "eta_min": 43}


def test_twenty_km_takes_sixty_minutes():
    assert eta_breakdown(20.0, 15) == {"distance_km": 20.0, "prep_min": 15, "travel_min": 60, "eta_min": 75}


def test_no_buffer_when_distance_is_zero():
    assert eta(12.9, 77.6, 12.9, 77.6, 12) == {"distance_km": 0.0, "prep_min": 12, "travel_min": 0, "eta_min": 12}


def test_rounding_happens_once_at_the_end():
    # 3.3 km -> 9.9 min travel exactly -> 10, so eta is prep + 10
    assert eta_breakdown(3.3, 7)["eta_min"] == 17
    # 0.1666 km -> 0.4998 min -> 0 (not rounded up early)
    assert eta_breakdown(0.1666, 7)["travel_min"] == 0
    # exactly half a minute rounds up
    assert eta_breakdown(0.1, 5)["travel_min"] == 0  # 0.3 min -> 0
    assert eta_breakdown(0.5, 5)["travel_min"] == 2  # 1.5 min -> 2
