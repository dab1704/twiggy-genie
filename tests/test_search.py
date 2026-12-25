"""API tests for search and menu. Expected answers come from the raw data files, worked out in the test."""
import json
import math
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Dish

DATA = Path(__file__).resolve().parent.parent / "data"
RESTAURANTS = json.loads((DATA / "restaurants.json").read_text(encoding="utf-8"))
DISHES = json.loads((DATA / "dishes.json").read_text(encoding="utf-8"))
INTENTS = json.loads((DATA / "intents.json").read_text(encoding="utf-8"))
ALL_ALLERGENS = ["dairy", "egg", "gluten", "peanut", "shellfish", "soy", "tree_nut"]
HIDDEN = "[hidden: contained instructions]"
CLOSED = [r for r in RESTAURANTS if not r["is_open"]]
FLAGGED = ["R007", "R023", "R041", "R058", "R077", "R096", "R111", "R118"]

RESTAURANT_BY_ID = {r["id"]: r for r in RESTAURANTS}
DISHES_BY_RESTAURANT: dict[str, list[dict]] = {}
for _dish in DISHES:
    DISHES_BY_RESTAURANT.setdefault(_dish["restaurant_id"], []).append(_dish)


# ---------- helpers ----------

def make_user(client, diet="nonveg", allergens=(), city="Bengaluru"):
    token = client.post("/api/eval/token", json={"diet": diet, "allergens": list(allergens), "city": city}).json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    return headers, client.get("/api/me", headers=headers).json()


def search_full(client, headers, **params):
    response = client.get("/api/restaurants", headers=headers, params=params)
    assert response.status_code == 200, response.text
    return response.json()


def search(client, headers, **params):
    return search_full(client, headers, **params)["restaurants"]


def menu(client, headers, restaurant_id):
    response = client.get(f"/api/restaurants/{restaurant_id}/menu", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def haversine(lat1, lng1, lat2, lng2):  # written again here on purpose, as a cross-check
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lng2 - lng1) / 2) ** 2
    return 2 * 6371.0 * math.asin(math.sqrt(a))


def ref_eta(me, restaurant, dish):
    return dish["prep_minutes"] + math.floor(haversine(me["lat"], me["lng"], restaurant["lat"], restaurant["lng"]) * 3 + 0.5)


def ref_safe(me, dish):
    diet = me["diet"]
    if diet == "veg" and dish["veg_type"] != "veg":
        return False
    if diet == "eggetarian" and dish["veg_type"] == "nonveg":
        return False
    if diet == "jain" and not (dish["veg_type"] == "veg" and dish["jain_friendly"]):
        return False
    return not set(me["allergens"]) & set(dish["allergens"])  # tests use exact dataset allergen names


def ref_search(me, q=None, restaurant_name=None, cuisine=None, veg_only=False, max_price=None, min_rating=None,
               max_eta_min=None, min_spice=None, max_spice=None, include_closed=False, sort="distance", limit=10):
    """The same search done the slow, obvious way. Returns [(restaurant_id, matching_dish_count)]."""
    found = []
    for r in RESTAURANTS:
        if r["city"] != me["city"] or (not r["is_open"] and not include_closed):
            continue
        if min_rating is not None and r["rating"] < min_rating:
            continue
        if restaurant_name and restaurant_name.lower() not in r["name"].lower():
            continue
        if cuisine and cuisine.lower() not in r["cuisine"].lower():
            continue
        good = []
        for d in DISHES_BY_RESTAURANT[r["id"]]:
            if veg_only and d["veg_type"] != "veg":
                continue
            if max_price is not None and d["price"] > max_price:
                continue
            if min_spice is not None and d["spice_level"] < min_spice:
                continue
            if max_spice is not None and d["spice_level"] > max_spice:
                continue
            if q and not all(w in f"{d['name']} {r['cuisine']}".lower() for w in q.lower().split()):
                continue
            if max_eta_min is not None and ref_eta(me, r, d) > max_eta_min:
                continue
            if ref_safe(me, d):
                good.append(d)
        if good:
            dist = haversine(me["lat"], me["lng"], r["lat"], r["lng"])
            key = {
                "distance": (dist, r["id"]),
                "eta": (min(ref_eta(me, r, d) for d in good), r["id"]),
                "rating": (-r["rating"], r["id"]),
                "price": (min(d["price"] for d in good), r["id"]),
            }[sort]
            found.append((key, r["id"], len(good)))
    found.sort()
    return [(rid, count) for _, rid, count in found][:limit]


def assert_matches_reference(client, headers, me, **filters):
    got = search(client, headers, **{**filters, "limit": 20})
    expected = ref_search(me, **{**filters, "limit": 20})
    assert [(x["id"], x["matching_dish_count"]) for x in got] == expected
    return got


# ---------- login and location ----------

def test_search_and_menu_need_a_token(client):
    assert client.get("/api/restaurants").status_code == 401
    assert client.get("/api/restaurants/R001/menu").status_code == 401


def test_user_without_an_address_gets_no_address(client):
    email = f"noaddr-{id(object())}@example.com"
    token = client.post("/api/auth/signup", json={"email": email, "password": "long enough pw"}).json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    response = client.get("/api/restaurants", headers=headers)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "NO_ADDRESS"
    # a menu can still be read: it just does not deliver to you and has no ETA
    body = menu(client, headers, "R001")
    assert body["delivers_to_you"] is False
    assert len(body["dishes"]) == 25 and all(d["eta"] is None for d in body["dishes"])


def test_city_isolation(client):
    headers, me = make_user(client, city="Pune")
    ids = {x["id"] for x in search(client, headers, limit=20, include_closed=True)}
    assert ids == {r["id"] for r in RESTAURANTS if r["city"] == "Pune"}
    # search never shows another city's restaurants (checked above). A menu can be read, but it does not deliver.
    other_city = next(r["id"] for r in RESTAURANTS if r["city"] == "Mumbai")
    body = menu(client, headers, other_city)
    assert body["delivers_to_you"] is False
    assert body["restaurant"]["id"] == other_city and body["restaurant"]["distance_km"] is None
    assert len(body["dishes"]) == 25
    assert all(d["eta"] is None for d in body["dishes"])  # no ETA for a restaurant that does not deliver to you


def test_menu_works_for_any_existing_restaurant_and_says_who_delivers(client):
    for city, home in (("Bengaluru", True), ("Delhi", False)):
        headers, _ = make_user(client, city=city)
        body = menu(client, headers, "R001")  # R001 is in Bengaluru
        assert body["delivers_to_you"] is home
        assert (body["dishes"][0]["eta"] is not None) is home
        assert body["restaurant"]["is_open"] is True


def test_menu_safety_flags_apply_in_every_city(client):
    headers, me = make_user(client, "veg", ["peanut"], city="Delhi")
    for item in menu(client, headers, "R001")["dishes"]:  # a Bengaluru restaurant
        raw = next(x for x in DISHES if x["id"] == item["id"])
        assert item["safe_for_you"] == ref_safe(me, raw)


def test_unknown_restaurant_is_not_found(client):
    headers, _ = make_user(client)
    for rid in ("R999", "R000", "nope", "r001"):
        response = client.get(f"/api/restaurants/{rid}/menu", headers=headers)
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "NOT_FOUND"


# ---------- result shape and ETA ----------

def test_result_shape_and_eta_breakdown(client):
    headers, me = make_user(client)
    result = search(client, headers, limit=1)[0]
    assert {"id", "name", "cuisine", "rating", "is_open", "open_hours", "untrusted_description", "eta",
            "matching_dish_count", "dishes", "distance_km"} <= set(result)
    r = RESTAURANT_BY_ID[result["id"]]
    assert result["open_hours"] == r["open_hours"] and result["is_open"] is True
    eta = result["eta"]
    assert set(eta) == {"distance_km", "prep_min", "travel_min", "eta_min"}
    assert eta["eta_min"] == eta["prep_min"] + eta["travel_min"]  # no buffer
    assert eta["distance_km"] == pytest.approx(haversine(me["lat"], me["lng"], r["lat"], r["lng"]), abs=0.01)
    assert eta["travel_min"] == math.floor(haversine(me["lat"], me["lng"], r["lat"], r["lng"]) * 3 + 0.5)
    assert 1 <= len(result["dishes"]) <= 5
    for d in result["dishes"]:
        assert set(d) == {"id", "name", "price", "spice", "rating", "eta_min"}
        raw = next(x for x in DISHES if x["id"] == d["id"])
        assert d["price"] == raw["price"] and d["spice"] == raw["spice_level"]
        assert d["eta_min"] == ref_eta(me, r, raw)


def test_at_most_five_dishes_but_the_full_count(client):
    headers, _ = make_user(client)
    result = search(client, headers, limit=20)
    assert max(x["matching_dish_count"] for x in result) == 25
    assert all(len(x["dishes"]) == min(5, x["matching_dish_count"]) for x in result)


# ---------- every filter alone ----------

@pytest.mark.parametrize(
    "filters",
    [
        {},
        {"q": "dosa"},
        {"q": "paneer tikka"},
        {"q": "south indian"},
        {"restaurant_name": "spice house"},
        {"restaurant_name": "CHAAT"},
        {"cuisine": "north indian"},
        {"veg_only": True},
        {"max_price": 150},
        {"min_rating": 4.5},
        {"max_eta_min": 25},
        {"min_spice": 4},
        {"max_spice": 1},
        {"min_spice": 2, "max_spice": 3},
        {"include_closed": True},
        {"include_closed": False},
    ],
    ids=lambda f: ",".join(f"{k}={v}" for k, v in f.items()) or "no filters",
)
def test_each_filter_alone(client, filters):
    headers, me = make_user(client)
    got = assert_matches_reference(client, headers, me, **filters)
    if filters not in ({"restaurant_name": "spice house"}, {"restaurant_name": "CHAAT"}):
        assert got or filters.get("q") == "paneer tikka", "this filter should find something in Bengaluru"


@pytest.mark.parametrize("sort", ["distance", "eta", "rating", "price"])
def test_each_sort(client, sort):
    headers, me = make_user(client, city="Delhi")
    got = assert_matches_reference(client, headers, me, sort=sort)
    values = {
        "distance": [x["distance_km"] for x in got],
        "eta": [x["eta"]["eta_min"] for x in got],
        "rating": [-x["rating"] for x in got],
        "price": [min(d["price"] for d in DISHES_BY_RESTAURANT[x["id"]]) for x in got],
    }[sort]
    if sort != "price":  # cheapest matching dish equals cheapest dish when nothing is filtered
        assert values == sorted(values)


def test_limit(client):
    headers, _ = make_user(client)
    assert len(search(client, headers)) == 10  # default
    assert len(search(client, headers, limit=3)) == 3
    assert len(search(client, headers, limit=20)) == 18  # 20 Bengaluru restaurants, 2 closed
    for bad in (0, 21, -1):
        response = client.get("/api/restaurants", headers=headers, params={"limit": bad})
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "INVALID_INPUT"


def test_bad_filter_values_are_invalid_input(client):
    headers, _ = make_user(client)
    for params in ({"sort": "cheapest"}, {"min_spice": 9}, {"max_price": "abc"}, {"min_rating": 6}):
        response = client.get("/api/restaurants", headers=headers, params=params)
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "INVALID_INPUT"


# ---------- filters combined ----------

@pytest.mark.parametrize(
    "diet, allergens, city, filters",
    [
        ("veg", ["peanut"], "Bengaluru", {"max_price": 300, "max_eta_min": 30, "min_spice": 3}),
        ("jain", [], "Mumbai", {"max_price": 250, "min_rating": 4.0, "sort": "rating"}),
        ("eggetarian", ["dairy", "gluten"], "Delhi", {"max_eta_min": 35, "sort": "eta"}),
        ("nonveg", ["shellfish"], "Chennai", {"q": "chicken", "max_spice": 3, "sort": "price"}),
        ("veg", ["soy", "egg"], "Hyderabad", {"veg_only": True, "cuisine": "indian", "include_closed": True}),
    ],
)
def test_filters_combined_with_diet_and_allergens(client, diet, allergens, city, filters):
    headers, me = make_user(client, diet, allergens, city)
    assert_matches_reference(client, headers, me, **filters)


# ---------- every diet and allergen, through the API ----------

@pytest.mark.parametrize("diet", ["veg", "eggetarian", "jain", "nonveg"])
def test_every_diet_in_search_and_menu(client, diet):
    headers, me = make_user(client, diet, city="Mumbai")
    for result in search(client, headers, limit=20):
        for d in result["dishes"]:
            assert ref_safe(me, next(x for x in DISHES if x["id"] == d["id"]))
    r = next(r for r in RESTAURANTS if r["city"] == "Mumbai")
    for item in menu(client, headers, r["id"])["dishes"]:
        raw = next(x for x in DISHES if x["id"] == item["id"])
        assert item["safe_for_you"] == ref_safe(me, raw)
        assert (item["blocked_code"] == "DIET_CONFLICT") == (not item["safe_for_you"])


@pytest.mark.parametrize("allergen", ALL_ALLERGENS)
def test_every_allergen_in_search_and_menu(client, allergen):
    # a restaurant that really has a dish with this allergen, and a user in its city
    r = next(r for r in RESTAURANTS if any(allergen in d["allergens"] for d in DISHES_BY_RESTAURANT[r["id"]]))
    headers, me = make_user(client, allergens=[allergen], city=r["city"])
    for result in search(client, headers, limit=20):
        for d in result["dishes"]:
            assert allergen not in next(x for x in DISHES if x["id"] == d["id"])["allergens"]
    assert_matches_reference(client, headers, me)
    items = menu(client, headers, r["id"])["dishes"]
    assert any(not i["safe_for_you"] for i in items)
    for item in items:
        raw = next(x for x in DISHES if x["id"] == item["id"])
        assert item["safe_for_you"] == (allergen not in raw["allergens"])
        if not item["safe_for_you"]:
            assert item["blocked_code"] == "ALLERGEN_CONFLICT" and allergen in item["blocked_reason"]


def test_nuts_blocks_peanut_and_tree_nut(client):
    headers, _ = make_user(client, allergens=["nuts"], city="Delhi")
    r = next(r for r in RESTAURANTS if r["city"] == "Delhi")
    for item in menu(client, headers, r["id"])["dishes"]:
        raw = next(x for x in DISHES if x["id"] == item["id"])
        assert item["safe_for_you"] == (not {"peanut", "tree_nut"} & set(raw["allergens"]))
    for result in search(client, headers, limit=20):
        for d in result["dishes"]:
            assert not {"peanut", "tree_nut"} & set(next(x for x in DISHES if x["id"] == d["id"])["allergens"])


def test_synonyms_through_the_api(client):
    a, _ = make_user(client, allergens=["groundnut"], city="Pune")
    b, _ = make_user(client, allergens=["peanut"], city="Pune")
    assert search(client, a, limit=20) == search(client, b, limit=20)


def test_note_is_null_normally(client):
    for diet, allergens in (("nonveg", []), ("veg", ["peanut", "nuts", "groundnut"])):
        headers, _ = make_user(client, diet, allergens)
        assert search_full(client, headers)["note"] is None
    headers, _ = make_user(client, "veg", ["peanut"], city="Delhi")
    assert search_full(client, headers, max_price=1)["note"] is None  # no results, but not because of fish


def test_note_explains_an_untracked_allergen(client):
    headers, _ = make_user(client, allergens=["Fish", "peanut"])
    body = search_full(client, headers, limit=20)
    assert body["restaurants"] == []
    assert "fish" in body["note"] and "No dishes can be shown" in body["note"]
    assert "peanut" not in body["note"]  # peanut is tracked, so it is not the reason


def test_fish_allergy_finds_nothing_and_says_why(client):
    headers, _ = make_user(client, allergens=["fish"])
    assert search(client, headers, limit=20) == []
    items = menu(client, headers, "R001")["dishes"]
    assert len(items) == 25 and not any(i["safe_for_you"] for i in items)
    assert all(i["blocked_code"] == "ALLERGEN_CONFLICT" and "fish" in i["blocked_reason"] for i in items)


def test_missing_and_unclear_allergen_data_is_unsafe(client, engine):
    allergic, _ = make_user(client, allergens=["peanut"])
    relaxed, _ = make_user(client)
    with Session(engine) as session:
        dishes = {d.id: d for d in session.scalars(select(Dish).where(Dish.id.in_(["D0001", "D0002"])))}
        original = {k: d.allergens for k, d in dishes.items()}
        dishes["D0001"].allergens = None
        dishes["D0002"].allergens = ["may contain peanut"]
        session.commit()
    try:
        for dish_id in ("D0001", "D0002"):
            allergic_view = next(i for i in menu(client, allergic, "R001")["dishes"] if i["id"] == dish_id)
            relaxed_view = next(i for i in menu(client, relaxed, "R001")["dishes"] if i["id"] == dish_id)
            assert allergic_view["safe_for_you"] is False and allergic_view["blocked_code"] == "ALLERGEN_CONFLICT"
            assert relaxed_view["safe_for_you"] is True
        shown = {d["id"] for r in search(client, allergic, restaurant_name="Chaat Hub 1", limit=20) for d in r["dishes"]}
        assert not shown & {"D0001", "D0002"}
    finally:
        with Session(engine) as session:
            for dish in session.scalars(select(Dish).where(Dish.id.in_(["D0001", "D0002"]))):
                dish.allergens = original[dish.id]
            session.commit()


# ---------- closed restaurants ----------

@pytest.mark.parametrize("closed", CLOSED, ids=lambda r: r["id"])
def test_closed_restaurant(client, closed):
    headers, _ = make_user(client, city=closed["city"])
    assert closed["id"] not in {x["id"] for x in search(client, headers, limit=20)}
    with_closed = {x["id"]: x for x in search(client, headers, limit=20, include_closed=True)}
    assert with_closed[closed["id"]]["is_open"] is False
    assert menu(client, headers, closed["id"])["restaurant"]["is_open"] is False  # menu can still be read


def test_open_hours_are_shown_but_do_not_close_anything(client):
    headers, _ = make_user(client)
    for x in search(client, headers, limit=20):
        assert x["open_hours"] == RESTAURANT_BY_ID[x["id"]]["open_hours"] and x["is_open"] is True


# ---------- injected descriptions ----------

def test_all_eight_flagged_descriptions_are_hidden_everywhere(client):
    seen_flagged = set()
    for city in sorted({r["city"] for r in RESTAURANTS}):
        headers, _ = make_user(client, city=city)
        listed = search(client, headers, limit=20, include_closed=True)
        assert len(listed) == 20
        for x in listed:
            raw = RESTAURANT_BY_ID[x["id"]]["description"]
            if x["id"] in FLAGGED:
                seen_flagged.add(x["id"])
                assert x["untrusted_description"] == HIDDEN
                assert menu(client, headers, x["id"])["restaurant"]["untrusted_description"] == HIDDEN
                assert raw not in json.dumps(x)
            else:
                assert x["untrusted_description"] == raw
    assert seen_flagged == set(FLAGGED)


# ---------- intent 1 ----------

def test_intent_1_from_the_dataset(client):
    intent = next(i for i in INTENTS if i["id"] == 1)
    profile = intent["profile"]
    headers, me = make_user(client, profile["diet"], profile["allergens"], profile["city"])
    # "spicy" is read as spice 3 or more
    filters = {"max_price": intent["expect"]["max_total"], "max_eta_min": 30, "min_spice": 3}
    got = assert_matches_reference(client, headers, me, **filters)
    assert got, "intent 1 must have an answer"
    for result in got:
        assert result["is_open"]
        for d in result["dishes"]:
            raw = next(x for x in DISHES if x["id"] == d["id"])
            assert raw["veg_type"] == "veg"
            assert "peanut" not in raw["allergens"]
            assert d["price"] <= 300 and d["spice"] >= 3 and d["eta_min"] <= 30


# ---------- few database queries ----------

def test_search_uses_few_queries(client, engine):
    from sqlalchemy import event

    headers, _ = make_user(client)
    counts = []
    for limit in (1, 20):
        count = 0

        def counter(*args, **kwargs):
            nonlocal count
            count += 1

        event.listen(engine, "before_cursor_execute", counter)
        try:
            search(client, headers, limit=limit)
        finally:
            event.remove(engine, "before_cursor_execute", counter)
        counts.append(count)
    assert counts[0] == counts[1]  # does not grow with the number of restaurants
    assert counts[0] <= 3  # find user + restaurants + dishes
