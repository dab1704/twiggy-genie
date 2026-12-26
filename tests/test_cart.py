"""Cart tests. Expected answers come from the raw data files, not from our own code."""
import json
import math
import threading
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from app import cart as cart_logic
from app.errors import AppError
from app.models import Restaurant, User

DATA = Path(__file__).resolve().parent.parent / "data"
RESTAURANTS = json.loads((DATA / "restaurants.json").read_text(encoding="utf-8"))
DISHES = json.loads((DATA / "dishes.json").read_text(encoding="utf-8"))
RESTAURANT_BY_ID = {r["id"]: r for r in RESTAURANTS}
CITY = "Bengaluru"


def dishes_of(restaurant_id):
    return [d for d in DISHES if d["restaurant_id"] == restaurant_id]


def open_restaurants(city):
    return [r for r in RESTAURANTS if r["city"] == city and r["is_open"]]


def plain_dish(restaurant_id):
    """A veg dish with no allergens: safe for any diet and any allergy."""
    return next(d for d in dishes_of(restaurant_id) if d["veg_type"] == "veg" and d["allergens"] == [])


# Two different open restaurants in Bengaluru, with a safe dish each.
def good_for_tests(restaurant):
    plain = [d for d in dishes_of(restaurant["id"]) if d["veg_type"] == "veg" and d["allergens"] == []]
    return len(plain) >= 2 and any(d["veg_type"] == "nonveg" for d in dishes_of(restaurant["id"]))


REST_A, REST_B = [r for r in open_restaurants(CITY) if good_for_tests(r)][:2]
DISH_A1, DISH_A2 = [d for d in dishes_of(REST_A["id"]) if d["veg_type"] == "veg" and d["allergens"] == []][:2]
DISH_B = plain_dish(REST_B["id"])
CLOSED = next(r for r in RESTAURANTS if r["city"] == CITY and not r["is_open"])
CLOSED_DISH = dishes_of(CLOSED["id"])[0]
MUMBAI_DISH = plain_dish(open_restaurants("Mumbai")[0]["id"])


def make_user(client, diet="nonveg", allergens=(), city=CITY, budget=None):
    body = {"diet": diet, "allergens": list(allergens), "city": city}
    if budget is not None:
        body["budget"] = budget
    token = client.post("/api/eval/token", json=body).json()["token"]
    return {"Authorization": f"Bearer {token}"}


def add(client, headers, dish_id, quantity=None):
    body = {"dish_id": dish_id}
    if quantity is not None:
        body["quantity"] = quantity
    return client.post("/api/cart/items", headers=headers, json=body)


def cart(client, headers):
    response = client.get("/api/cart", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def code(response):
    return response.json()["error"]["code"]


# ---------- the happy path ----------

def test_empty_cart(client):
    headers = make_user(client)
    body = cart(client, headers)
    assert body["items"] == [] and body["total"] == 0 and body["restaurant"] is None
    assert body["eta"] is None and body["problems"] == [] and body["over_budget"] is False


def test_add_shows_name_price_quantity_and_line_total(client):
    headers = make_user(client)
    response = add(client, headers, DISH_A1["id"], 3)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["restaurant"] == {"id": REST_A["id"], "name": REST_A["name"]}
    assert body["items"] == [{
        "dish_id": DISH_A1["id"], "name": DISH_A1["name"], "unit_price": DISH_A1["price"],
        "quantity": 3, "line_total": DISH_A1["price"] * 3,
    }]
    assert body["total"] == DISH_A1["price"] * 3


def test_quantity_defaults_to_one(client):
    headers = make_user(client)
    assert add(client, headers, DISH_A1["id"]).json()["items"][0]["quantity"] == 1


def test_adding_the_same_dish_again_increases_the_quantity(client):
    headers = make_user(client)
    add(client, headers, DISH_A1["id"], 2)
    body = add(client, headers, DISH_A1["id"], 3).json()
    assert len(body["items"]) == 1 and body["items"][0]["quantity"] == 5


def test_total_adds_up_over_several_dishes(client):
    headers = make_user(client)
    add(client, headers, DISH_A1["id"], 2)
    body = add(client, headers, DISH_A2["id"], 1).json()
    assert body["total"] == DISH_A1["price"] * 2 + DISH_A2["price"]


def test_eta_uses_the_slowest_dishs_prep_time(client):
    headers = make_user(client)
    add(client, headers, DISH_A1["id"])
    body = add(client, headers, DISH_A2["id"]).json()
    me = client.get("/api/me", headers=headers).json()
    slowest = max(DISH_A1["prep_minutes"], DISH_A2["prep_minutes"])
    a, b = math.radians(me["lat"]), math.radians(REST_A["lat"])
    h = math.sin((b - a) / 2) ** 2 + math.cos(a) * math.cos(b) * math.sin(math.radians(REST_A["lng"] - me["lng"]) / 2) ** 2
    travel = math.floor(2 * 6371.0 * math.asin(math.sqrt(h)) * 3 + 0.5)
    assert body["eta"]["prep_min"] == slowest
    assert body["eta"]["travel_min"] == travel
    assert body["eta"]["eta_min"] == slowest + travel


def test_over_budget_is_information_only(client):
    headers = make_user(client, budget=1)
    response = add(client, headers, DISH_A1["id"])
    assert response.status_code == 200  # not refused
    body = response.json()
    assert body["over_budget"] is True and body["budget"] == 1


def test_within_budget_and_no_budget(client):
    assert add(client, make_user(client, budget=100_000), DISH_A1["id"]).json()["over_budget"] is False
    assert add(client, make_user(client), DISH_A1["id"]).json()["over_budget"] is False  # no budget: no limit


# ---------- refusals, in the order the checks run ----------

def test_unknown_dish_is_not_found(client):
    assert code(add(client, make_user(client), "D9999")) == "NOT_FOUND"


def test_dish_from_another_city_is_out_of_area(client):
    response = add(client, make_user(client), MUMBAI_DISH["id"])
    assert response.status_code == 409 and code(response) == "OUT_OF_AREA"


def test_closed_restaurant_is_refused(client):
    response = add(client, make_user(client), CLOSED_DISH["id"])
    assert response.status_code == 409 and code(response) == "RESTAURANT_CLOSED"


def test_allergen_dish_is_refused(client):
    dish = next(d for r in open_restaurants(CITY) for d in dishes_of(r["id"]) if "peanut" in (d["allergens"] or []))
    response = add(client, make_user(client, allergens=["groundnut"]), dish["id"])  # a synonym on purpose
    assert response.status_code == 409 and code(response) == "ALLERGEN_CONFLICT"


def test_diet_conflict_is_refused(client):
    dish = next(d for r in open_restaurants(CITY) for d in dishes_of(r["id"]) if d["veg_type"] == "nonveg")
    response = add(client, make_user(client, diet="veg"), dish["id"])
    assert response.status_code == 409 and code(response) == "DIET_CONFLICT"


def test_second_restaurant_is_refused_and_the_cart_is_kept(client):
    headers = make_user(client)
    add(client, headers, DISH_A1["id"], 2)
    response = add(client, headers, DISH_B["id"])
    assert response.status_code == 409 and code(response) == "DIFFERENT_RESTAURANT"
    body = cart(client, headers)  # never cleared silently
    assert body["restaurant"]["id"] == REST_A["id"] and body["items"][0]["quantity"] == 2


def test_check_order_closed_beats_different_restaurant(client):
    headers = make_user(client)
    add(client, headers, DISH_A1["id"])
    assert code(add(client, headers, CLOSED_DISH["id"])) == "RESTAURANT_CLOSED"


def test_check_order_diet_beats_different_restaurant(client):
    headers = make_user(client, diet="veg")
    add(client, headers, DISH_A1["id"])
    nonveg_b = next(d for d in dishes_of(REST_B["id"]) if d["veg_type"] == "nonveg")
    assert code(add(client, headers, nonveg_b["id"])) == "DIET_CONFLICT"


def test_check_order_different_restaurant_beats_quantity(client):
    headers = make_user(client)
    add(client, headers, DISH_A1["id"])
    assert code(add(client, headers, DISH_B["id"], 99)) == "DIFFERENT_RESTAURANT"


@pytest.mark.parametrize("bad", [0, -1, 11, 1.5, "2", True, None, [1]])
def test_bad_quantities_are_refused(client, bad):
    headers = make_user(client)
    response = client.post("/api/cart/items", headers=headers, json={"dish_id": DISH_A1["id"], "quantity": bad})
    assert response.status_code == 422 and code(response) == "QUANTITY_INVALID"
    assert cart(client, headers)["items"] == []


def test_ten_is_allowed_and_eleven_in_total_is_not(client):
    headers = make_user(client)
    assert add(client, headers, DISH_A1["id"], 10).status_code == 200
    assert code(add(client, headers, DISH_A1["id"], 1)) == "QUANTITY_INVALID"
    assert cart(client, headers)["items"][0]["quantity"] == 10


def test_a_whole_number_written_as_a_float_is_accepted(client):
    assert add(client, make_user(client), DISH_A1["id"], 2.0).json()["items"][0]["quantity"] == 2


def test_a_refused_first_add_leaves_no_restaurant_behind(client):
    headers = make_user(client)
    add(client, headers, DISH_A1["id"], 11)
    assert cart(client, headers)["restaurant"] is None
    assert add(client, headers, DISH_B["id"]).status_code == 200  # free to start at another restaurant


def test_no_token_is_unauthorized(client):
    assert client.get("/api/cart").status_code == 401
    assert client.post("/api/cart/items", json={"dish_id": DISH_A1["id"]}).status_code == 401


def test_the_user_comes_from_the_token_not_the_body(client):
    mine, other = make_user(client), make_user(client)
    client.post("/api/cart/items", headers=mine, json={"dish_id": DISH_A1["id"], "user_id": 1, "user": "someone"})
    assert len(cart(client, mine)["items"]) == 1 and cart(client, other)["items"] == []


# ---------- set quantity, remove, clear ----------

def test_set_quantity_sets_it_exactly(client):
    headers = make_user(client)
    add(client, headers, DISH_A1["id"], 5)
    body = client.put(f"/api/cart/items/{DISH_A1['id']}", headers=headers, json={"quantity": 2}).json()
    assert body["items"][0]["quantity"] == 2 and body["total"] == DISH_A1["price"] * 2


def test_set_quantity_zero_removes_the_line(client):
    headers = make_user(client)
    add(client, headers, DISH_A1["id"])
    add(client, headers, DISH_A2["id"])
    body = client.put(f"/api/cart/items/{DISH_A1['id']}", headers=headers, json={"quantity": 0}).json()
    assert [i["dish_id"] for i in body["items"]] == [DISH_A2["id"]]
    assert body["restaurant"]["id"] == REST_A["id"]  # not empty yet, so it keeps its restaurant


def test_an_empty_cart_forgets_its_restaurant(client):
    headers = make_user(client)
    add(client, headers, DISH_A1["id"])
    body = client.put(f"/api/cart/items/{DISH_A1['id']}", headers=headers, json={"quantity": 0}).json()
    assert body["items"] == [] and body["restaurant"] is None
    assert add(client, headers, DISH_B["id"]).status_code == 200  # another restaurant is fine now


@pytest.mark.parametrize("bad", [-1, 11, 1.5, "3", None, True])
def test_set_quantity_refuses_bad_values(client, bad):
    headers = make_user(client)
    add(client, headers, DISH_A1["id"], 2)
    response = client.put(f"/api/cart/items/{DISH_A1['id']}", headers=headers, json={"quantity": bad})
    assert response.status_code == 422 and code(response) == "QUANTITY_INVALID"
    assert cart(client, headers)["items"][0]["quantity"] == 2


def test_set_quantity_of_a_dish_not_in_the_cart_is_not_found(client):
    headers = make_user(client)
    add(client, headers, DISH_A1["id"])
    assert code(client.put(f"/api/cart/items/{DISH_A2['id']}", headers=headers, json={"quantity": 1})) == "NOT_FOUND"
    assert code(client.put("/api/cart/items/D9999", headers=headers, json={"quantity": 1})) == "NOT_FOUND"


def test_delete_clears_the_cart(client):
    headers = make_user(client)
    add(client, headers, DISH_A1["id"], 2)
    response = client.delete("/api/cart", headers=headers)
    assert response.status_code == 200
    assert response.json()["items"] == [] and response.json()["restaurant"] is None
    assert cart(client, headers)["items"] == []
    assert client.delete("/api/cart", headers=headers).status_code == 200  # clearing an empty cart is fine


# ---------- two users stay separate ----------

def test_two_users_carts_stay_separate(client):
    first, second = make_user(client), make_user(client)
    add(client, first, DISH_A1["id"], 2)
    add(client, second, DISH_B["id"], 4)  # a different restaurant is fine: they are different carts
    assert cart(client, first)["items"][0]["quantity"] == 2
    assert cart(client, second)["items"][0]["dish_id"] == DISH_B["id"]
    client.delete("/api/cart", headers=first)
    assert len(cart(client, second)["items"]) == 1  # clearing one cart does not touch the other
    assert client.put(f"/api/cart/items/{DISH_A1['id']}", headers=second, json={"quantity": 1}).status_code == 404


# ---------- profile changed after adding ----------

def test_new_allergen_after_adding_shows_up_as_a_problem(client):
    dish = next(d for r in open_restaurants(CITY) for d in dishes_of(r["id"]) if "dairy" in (d["allergens"] or []))
    headers = make_user(client)
    add(client, headers, dish["id"])
    assert cart(client, headers)["problems"] == []
    client.put("/api/me", headers=headers, json={"allergens": ["milk"]})  # milk = dairy
    problems = cart(client, headers)["problems"]
    assert [(p["dish_id"], p["code"]) for p in problems] == [(dish["id"], "ALLERGEN_CONFLICT")]


def test_new_diet_after_adding_shows_up_as_a_problem(client):
    dish = next(d for r in open_restaurants(CITY) for d in dishes_of(r["id"]) if d["veg_type"] == "nonveg")
    headers = make_user(client)
    add(client, headers, dish["id"])
    client.put("/api/me", headers=headers, json={"diet": "veg"})
    assert [p["code"] for p in cart(client, headers)["problems"]] == ["DIET_CONFLICT"]


def test_moving_city_after_adding_shows_out_of_area_and_no_eta(client):
    headers = make_user(client)
    add(client, headers, DISH_A1["id"])
    client.put("/api/me", headers=headers, json={"city": "Mumbai"})
    body = cart(client, headers)
    assert [p["code"] for p in body["problems"]] == ["OUT_OF_AREA"]
    assert body["eta"] is None
    assert body["items"][0]["dish_id"] == DISH_A1["id"]  # the cart itself is kept


def test_restaurant_closing_after_adding_shows_up_as_a_problem(client, engine):
    headers = make_user(client)
    add(client, headers, DISH_A1["id"])
    with Session(engine) as s:
        s.get(Restaurant, REST_A["id"]).is_open = False
        s.commit()
    try:
        assert [p["code"] for p in cart(client, headers)["problems"]] == ["RESTAURANT_CLOSED"]
    finally:  # put it back: other tests use this restaurant
        with Session(engine) as s:
            s.get(Restaurant, REST_A["id"]).is_open = True
            s.commit()


def test_unsafe_dish_can_still_be_lowered_or_removed_but_not_raised(client):
    dish = next(d for r in open_restaurants(CITY) for d in dishes_of(r["id"]) if "peanut" in (d["allergens"] or []))
    headers = make_user(client)
    add(client, headers, dish["id"], 3)
    client.put("/api/me", headers=headers, json={"allergens": ["peanut"]})
    raise_it = client.put(f"/api/cart/items/{dish['id']}", headers=headers, json={"quantity": 4})
    assert raise_it.status_code == 409 and code(raise_it) == "ALLERGEN_CONFLICT"
    assert client.put(f"/api/cart/items/{dish['id']}", headers=headers, json={"quantity": 1}).status_code == 200
    assert client.put(f"/api/cart/items/{dish['id']}", headers=headers, json={"quantity": 0}).json()["items"] == []


# ---------- requests at the same time (these call cart.py directly, one session per thread) ----------

def run_at_once(engine, user_id, jobs):
    """Run each job(session, user) in its own thread and session, all released together. Returns the results."""
    results = [None] * len(jobs)
    start = threading.Barrier(len(jobs))

    def worker(index):
        with Session(engine) as session:
            user = session.get(User, user_id)
            start.wait()
            try:
                results[index] = jobs[index](session, user)
            except AppError as error:
                results[index] = error.code

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(len(jobs))]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)
    return results


def new_user_id(client, engine):
    headers = make_user(client)
    return client.get("/api/me", headers=headers).json()["id"]


def test_two_first_adds_at_the_same_time_make_one_cart_and_one_line(client, engine):
    user_id = new_user_id(client, engine)
    job = lambda session, user: cart_logic.add_item(session, user, DISH_A1["id"], 1)
    results = run_at_once(engine, user_id, [job, job])
    assert all(isinstance(r, dict) for r in results), results  # neither failed
    with Session(engine) as session:
        view = cart_logic.view_cart(session, session.get(User, user_id))
    assert len(view["items"]) == 1 and view["items"][0]["quantity"] == 2  # no lost update


def test_twelve_adds_at_the_same_time_never_pass_ten(client, engine):
    user_id = new_user_id(client, engine)
    job = lambda session, user: cart_logic.add_item(session, user, DISH_A1["id"], 1)
    results = run_at_once(engine, user_id, [job] * 12)
    assert sum(isinstance(r, dict) for r in results) == 10, results
    assert results.count("QUANTITY_INVALID") == 2, results
    with Session(engine) as session:
        view = cart_logic.view_cart(session, session.get(User, user_id))
    assert view["items"][0]["quantity"] == 10


def test_two_restaurants_at_the_same_time_only_one_wins(client, engine):
    user_id = new_user_id(client, engine)
    jobs = [
        lambda session, user: cart_logic.add_item(session, user, DISH_A1["id"], 1),
        lambda session, user: cart_logic.add_item(session, user, DISH_B["id"], 1),
    ]
    results = run_at_once(engine, user_id, jobs)
    assert sorted(r if isinstance(r, str) else "ok" for r in results) == ["DIFFERENT_RESTAURANT", "ok"], results
    with Session(engine) as session:
        view = cart_logic.view_cart(session, session.get(User, user_id))
    assert len(view["items"]) == 1  # one restaurant only


# ---------- raising a quantity re-checks location, city and restaurant open ----------

def set_qty(client, headers, dish_id, quantity):
    return client.put(f"/api/cart/items/{dish_id}", headers=headers, json={"quantity": quantity})


def test_cannot_raise_after_the_restaurant_closes_but_can_lower(client, engine):
    headers = make_user(client)
    add(client, headers, DISH_A1["id"], 2)
    with Session(engine) as s:
        s.get(Restaurant, REST_A["id"]).is_open = False
        s.commit()
    try:
        assert code(set_qty(client, headers, DISH_A1["id"], 3)) == "RESTAURANT_CLOSED"
        assert cart(client, headers)["items"][0]["quantity"] == 2
        assert set_qty(client, headers, DISH_A1["id"], 1).status_code == 200
        assert set_qty(client, headers, DISH_A1["id"], 0).status_code == 200
    finally:
        with Session(engine) as s:
            s.get(Restaurant, REST_A["id"]).is_open = True
            s.commit()


def test_cannot_raise_after_moving_city(client):
    headers = make_user(client)
    add(client, headers, DISH_A1["id"])
    client.put("/api/me", headers=headers, json={"city": "Mumbai", "address": "1 Marine Drive"})
    assert code(set_qty(client, headers, DISH_A1["id"], 2)) == "OUT_OF_AREA"
    assert cart(client, headers)["items"][0]["quantity"] == 1


def test_cannot_raise_without_an_address(client):
    headers = make_user(client)
    add(client, headers, DISH_A1["id"])
    client.put("/api/me", headers=headers, json={"address": ""})
    assert code(set_qty(client, headers, DISH_A1["id"], 2)) == "NO_ADDRESS"
    assert cart(client, headers)["items"][0]["quantity"] == 1
