"""Preview and place order tests (chunk 5).

Prices and restaurants come from the raw data files. Each test makes its own fresh user.
Tests that change shared data (a price, an is_open flag) put it back in a finally block.
"""
import itertools
import json
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import cart as cart_logic
from app import checkout
from app.errors import AppError
from app.models import Cart, CartItem, Confirmation, Dish, Order, OrderItem, Restaurant, User

DATA = Path(__file__).resolve().parent.parent / "data"
RESTAURANTS = json.loads((DATA / "restaurants.json").read_text(encoding="utf-8"))
DISHES = json.loads((DATA / "dishes.json").read_text(encoding="utf-8"))
CITY = "Bengaluru"


def dishes_of(restaurant_id):
    return [d for d in DISHES if d["restaurant_id"] == restaurant_id]


def open_restaurants(city):
    return [r for r in RESTAURANTS if r["city"] == city and r["is_open"]]


# A cheap restaurant with plain veg dishes, and a second one for "different restaurant" cases.
def _suits_tests(restaurant):
    dishes = dishes_of(restaurant["id"])
    return (len([d for d in dishes if d["veg_type"] == "veg" and d["allergens"] == []]) >= 3
            and any(d["veg_type"] == "nonveg" for d in dishes)
            and any(d["veg_type"] == "veg" and d["allergens"] and d["allergens"][0] in KNOWN for d in dishes))


KNOWN = {"dairy", "egg", "gluten", "peanut", "shellfish", "soy", "tree_nut"}
REST_A = next(r for r in open_restaurants(CITY) if _suits_tests(r))
PLAIN_A = [d for d in dishes_of(REST_A["id"]) if d["veg_type"] == "veg" and d["allergens"] == []]
DISH_A1, DISH_A2 = PLAIN_A[0], PLAIN_A[1]
RISKY_DISH = next(d for d in dishes_of(REST_A["id"]) if d["veg_type"] == "veg" and d["allergens"] and d["allergens"][0] in KNOWN)
NONVEG_DISH = next(d for d in dishes_of(REST_A["id"]) if d["veg_type"] == "nonveg")
CLOSED_RESTAURANT = next(r for r in RESTAURANTS if r["city"] == CITY and not r["is_open"])


def three_prices(restaurant_id):
    """One dish for each of three prices (228, 286, 343 in this data) so totals of exactly Rs 2,000 are possible."""
    by_price = {}
    for dish in dishes_of(restaurant_id):
        by_price.setdefault(dish["price"], dish)
    return list(by_price.values())[:3]


def quantities_for(dishes, wanted_total=None, above=None):
    """Quantities (1 to 10 each) whose total is exactly wanted_total, or the smallest total above `above`."""
    best = None
    for qty in itertools.product(range(1, 11), repeat=len(dishes)):
        total = sum(d["price"] * q for d, q in zip(dishes, qty))
        if wanted_total is not None and total == wanted_total:
            return qty
        if above is not None and total > above and (best is None or total < best[0]):
            best = (total, qty)
    assert best is not None or wanted_total is not None
    return best[1] if best else None


BIG_DISHES = three_prices(REST_A["id"])
EXACT_2000 = quantities_for(BIG_DISHES, wanted_total=2000)
JUST_ABOVE_2000 = quantities_for(BIG_DISHES, above=2000)
assert EXACT_2000 and JUST_ABOVE_2000
assert sum(d["price"] * q for d, q in zip(BIG_DISHES, JUST_ABOVE_2000)) <= 2010  # really "just above"


# ---------- helpers ----------

def make_user(client, diet="nonveg", allergens=(), budget=None, city=CITY):
    body = {"diet": diet, "allergens": list(allergens), "city": city}
    if budget is not None:
        body["budget"] = budget
    token = client.post("/api/eval/token", json=body).json()["token"]
    return {"Authorization": f"Bearer {token}"}


def user_id_of(client, headers):
    return client.get("/api/me", headers=headers).json()["id"]


def add(client, headers, dish_id, quantity=1):
    response = client.post("/api/cart/items", headers=headers, json={"dish_id": dish_id, "quantity": quantity})
    assert response.status_code == 200, response.text
    return response.json()


def set_qty(client, headers, dish_id, quantity):
    response = client.put(f"/api/cart/items/{dish_id}", headers=headers, json={"quantity": quantity})
    assert response.status_code == 200, response.text


def fill_big_cart(client, headers, quantities):
    for dish, qty in zip(BIG_DISHES, quantities):
        add(client, headers, dish["id"], qty)


def preview(client, headers, **body):
    return client.post("/api/orders/preview", headers=headers, json=body)


def place(client, headers, confirmation_id, **flags):
    return client.post("/api/orders", headers=headers, json={"confirmation_id": confirmation_id, **flags})


def good_preview(client, headers, **body):
    response = preview(client, headers, **body)
    assert response.status_code == 200, response.text
    return response.json()


def code(response):
    return response.json()["error"]["code"]


def simple_cart_user(client, **profile):
    """A user with one plain dish in the cart, and a fresh preview of it."""
    headers = make_user(client, **profile)
    add(client, headers, DISH_A1["id"], 2)
    return headers, good_preview(client, headers)


def count(engine, model, **where):
    with Session(engine) as session:
        query = select(func.count()).select_from(model)
        for column, value in where.items():
            query = query.where(getattr(model, column) == value)
        return session.scalar(query)


def orders_of(engine, user_id):
    return count(engine, Order, user_id=user_id)


def cart_lines(client, headers):
    return [(i["dish_id"], i["quantity"]) for i in client.get("/api/cart", headers=headers).json()["items"]]


def db_change(engine, model, key, **values):
    """Change columns of one row straight in the database. Returns the old values."""
    with Session(engine) as session:
        row = session.get(model, key)
        old = {name: getattr(row, name) for name in values}
        for name, value in values.items():
            setattr(row, name, value)
        session.commit()
        return old


# ---------- preview: what it returns ----------

def test_preview_returns_everything_and_changes_no_cart(client, engine):
    headers = make_user(client, budget=5000)
    add(client, headers, DISH_A1["id"], 2)
    add(client, headers, DISH_A2["id"], 1)
    body = good_preview(client, headers)
    me = client.get("/api/me", headers=headers).json()
    expected_total = DISH_A1["price"] * 2 + DISH_A2["price"]
    assert body["total"] == expected_total
    assert [(i["dish_id"], i["quantity"], i["unit_price"]) for i in body["items"]] == [
        (DISH_A1["id"], 2, DISH_A1["price"]), (DISH_A2["id"], 1, DISH_A2["price"])]
    assert body["restaurant"]["id"] == REST_A["id"]
    assert body["delivery_address"] == me["address"]
    assert set(body["eta"]) == {"distance_km", "prep_min", "travel_min", "eta_min"}
    assert body["eta"]["eta_min"] == body["eta"]["prep_min"] + body["eta"]["travel_min"]
    assert body["needs_budget_confirmation"] is False and body["needs_high_value_confirmation"] is False
    assert len(body["confirmation_id"]) >= 40  # long and random
    expires = datetime.fromisoformat(body["expires_at"])
    assert timedelta(minutes=9, seconds=30) < expires - datetime.now(timezone.utc) <= timedelta(minutes=10)
    assert cart_lines(client, headers) == [(DISH_A1["id"], 2), (DISH_A2["id"], 1)]  # preview does not touch the cart


def test_ids_are_different_every_time(client):
    headers, first = simple_cart_user(client)
    assert good_preview(client, headers)["confirmation_id"] != first["confirmation_id"]


def test_preview_needs_a_token(client):
    assert preview(client, {}).status_code == 401


# ---------- preview: refusals ----------

def test_empty_cart_cannot_be_previewed(client, engine):
    headers = make_user(client)
    response = preview(client, headers)
    assert response.status_code == 404 and code(response) == "NOT_FOUND"
    assert "cart is empty" in response.json()["error"]["message"]
    assert count(engine, Confirmation, user_id=user_id_of(client, headers)) == 0


@pytest.mark.parametrize("expected", ["ALLERGEN_CONFLICT", "DIET_CONFLICT", "OUT_OF_AREA"])
def test_preview_refuses_a_cart_that_is_no_longer_safe_or_in_area(client, engine, expected):
    if expected == "ALLERGEN_CONFLICT":
        dish = RISKY_DISH
        change = {"allergens": [RISKY_DISH["allergens"][0]]}
    elif expected == "DIET_CONFLICT":
        dish = NONVEG_DISH
        change = {"diet": "veg"}
    else:
        dish = DISH_A1
        change = {"city": "Mumbai", "address": "1 Marine Drive"}
    headers = make_user(client)
    add(client, headers, dish["id"])
    client.put("/api/me", headers=headers, json=change)
    response = preview(client, headers)
    assert response.status_code == 409 and code(response) == expected
    assert "preview again" in response.json()["error"]["message"] or "Clear your cart" in response.json()["error"]["message"] \
        or "Remove that dish" in response.json()["error"]["message"]
    assert count(engine, Confirmation, user_id=user_id_of(client, headers)) == 0  # nothing was stored


def test_preview_refuses_a_closed_restaurant(client, engine):
    headers = make_user(client)
    add(client, headers, DISH_A1["id"])
    old = db_change(engine, Restaurant, REST_A["id"], is_open=False)
    try:
        response = preview(client, headers)
    finally:
        db_change(engine, Restaurant, REST_A["id"], **old)
    assert code(response) == "RESTAURANT_CLOSED" and "closed" in response.json()["error"]["message"]


def test_preview_refuses_when_the_address_is_gone(client, engine):
    headers = make_user(client)
    add(client, headers, DISH_A1["id"])
    client.put("/api/me", headers=headers, json={"address": ""})
    response = preview(client, headers)
    assert code(response) == "NO_ADDRESS" and "address" in response.json()["error"]["message"]


def test_a_refused_preview_keeps_the_older_id_alive(client):
    headers, first = simple_cart_user(client)
    risky = RISKY_DISH
    add(client, headers, risky["id"])
    client.put("/api/me", headers=headers, json={"allergens": [risky["allergens"][0]]})
    assert preview(client, headers).status_code == 409  # refused: the cart now holds an unsafe dish
    set_qty(client, headers, risky["id"], 0)  # the cart is exactly as it was when `first` was made
    assert place(client, headers, first["confirmation_id"]).status_code == 200  # the refused preview cancelled nothing


def test_max_total_must_be_a_whole_number_of_rupees(client):
    headers = make_user(client)
    add(client, headers, DISH_A1["id"])
    for bad in ["500", 0, -5, True, 12.5, [500]]:
        response = preview(client, headers, max_total=bad)
        assert response.status_code == 422 and code(response) == "INVALID_INPUT", bad


# ---------- preview: budget limit ----------

def test_budget_limit_is_the_lower_of_profile_budget_and_max_total(client):
    total = DISH_A1["price"] * 2
    cases = [
        (None, None, None, False),                    # no limit at all
        (total - 1, None, total - 1, True),           # profile budget only, over
        (total, None, total, False),                  # exactly on the limit is fine
        (None, total - 1, total - 1, True),           # max_total only
        (total + 500, total - 1, total - 1, True),    # max_total is lower
        (total - 1, total + 500, total - 1, True),    # profile budget is lower
        (total + 500, total + 900, total + 500, False),
    ]
    for budget, max_total, limit, needs in cases:
        headers = make_user(client, budget=budget)
        add(client, headers, DISH_A1["id"], 2)
        body = good_preview(client, headers, **({} if max_total is None else {"max_total": max_total}))
        assert (body["budget_limit"], body["needs_budget_confirmation"]) == (limit, needs), (budget, max_total)


def test_high_value_flag_in_preview_starts_above_exactly_2000(client):
    headers = make_user(client)
    fill_big_cart(client, headers, EXACT_2000)
    body = good_preview(client, headers)
    assert body["total"] == 2000 and body["needs_high_value_confirmation"] is False
    headers = make_user(client)
    fill_big_cart(client, headers, JUST_ABOVE_2000)
    body = good_preview(client, headers)
    assert body["total"] > 2000 and body["needs_high_value_confirmation"] is True


def test_new_preview_cancels_older_unused_ids(client, engine):
    headers, first = simple_cart_user(client)
    second = good_preview(client, headers)
    response = place(client, headers, first["confirmation_id"])
    assert response.status_code == 409 and code(response) == "CONFIRMATION_INVALID"
    assert "newer preview" in response.json()["error"]["message"]
    assert place(client, headers, second["confirmation_id"]).status_code == 200


# ---------- place order: the happy path ----------

def test_place_order_makes_one_order_and_empties_the_cart(client, engine):
    headers, shown = simple_cart_user(client)
    response = place(client, headers, shown["confirmation_id"])
    assert response.status_code == 200, response.text
    order = response.json()
    assert order["status"] == "PLACED" and order["already_placed"] is False
    assert order["total"] == shown["total"] == DISH_A1["price"] * 2
    assert order["restaurant"]["id"] == REST_A["id"]
    assert order["items"] == [{"dish_id": DISH_A1["id"], "name": DISH_A1["name"], "unit_price": DISH_A1["price"],
                               "quantity": 2, "line_total": DISH_A1["price"] * 2}]
    assert order["delivery_address"] == shown["delivery_address"]
    assert order["eta"] == {k: shown["eta"][k] for k in ("prep_min", "travel_min", "eta_min")}
    cart = client.get("/api/cart", headers=headers).json()
    assert cart["items"] == [] and cart["restaurant"] is None
    assert client.get(f"/api/orders/{order['id']}", headers=headers).json()["id"] == order["id"]


def test_order_keeps_copied_prices_after_the_menu_changes(client, engine):
    headers, shown = simple_cart_user(client)
    order = place(client, headers, shown["confirmation_id"]).json()
    old = db_change(engine, Dish, DISH_A1["id"], price=DISH_A1["price"] + 100, name="Renamed dish")
    try:
        again = client.get(f"/api/orders/{order['id']}", headers=headers).json()
    finally:
        db_change(engine, Dish, DISH_A1["id"], **old)
    assert again["items"][0]["unit_price"] == DISH_A1["price"] and again["items"][0]["name"] == DISH_A1["name"]
    assert again["total"] == shown["total"]


def test_other_unused_ids_are_cancelled_when_an_order_is_placed(client, engine):
    headers, shown = simple_cart_user(client)
    user_id = user_id_of(client, headers)
    # Two unused ids can exist for one user only if the second preview is made by another path; make one directly.
    with Session(engine) as session:
        session.add(Confirmation(id="stray-" + shown["confirmation_id"][:20], user_id=user_id, cart_hash="x", total=1,
                                 expires_at=datetime.now(timezone.utc) + timedelta(minutes=5)))
        session.commit()
    assert place(client, headers, shown["confirmation_id"]).status_code == 200
    with Session(engine) as session:
        stray = session.get(Confirmation, "stray-" + shown["confirmation_id"][:20])
        assert stray.cancelled_at is not None and stray.used_at is None
        assert session.get(Confirmation, shown["confirmation_id"]).used_at is not None


# ---------- place order: the id ----------

def test_unknown_id_and_another_users_id_give_the_same_error(client, engine):
    owner, shown = simple_cart_user(client)
    other = make_user(client)
    add(client, other, DISH_A1["id"], 2)
    stolen = place(client, other, shown["confirmation_id"])
    made_up = place(client, other, "this-id-never-existed")
    assert stolen.status_code == made_up.status_code == 409
    assert stolen.json() == made_up.json() and code(stolen) == "CONFIRMATION_INVALID"
    assert orders_of(engine, user_id_of(client, other)) == 0
    assert place(client, owner, shown["confirmation_id"]).status_code == 200  # the owner is unaffected


def test_another_user_cannot_see_the_order_through_a_used_id(client):
    owner, shown = simple_cart_user(client)
    place(client, owner, shown["confirmation_id"])
    other = make_user(client)
    response = place(client, other, shown["confirmation_id"])
    assert code(response) == "CONFIRMATION_INVALID" and response.json()["error"]["message"] == checkout.UNKNOWN_ID


def test_missing_or_odd_ids_are_refused(client):
    headers = make_user(client)
    assert client.post("/api/orders", headers=headers, json={}).status_code == 422
    for bad in ["", " ", "x" * 500, 12345, None, ["a"]]:
        response = client.post("/api/orders", headers=headers, json={"confirmation_id": bad})
        assert response.status_code in (409, 422), bad
        assert response.json()["error"]["code"] in ("CONFIRMATION_INVALID", "INVALID_INPUT"), bad
    assert place(client, {}, "x").status_code == 401


def test_the_same_id_twice_returns_the_same_order(client, engine):
    headers, shown = simple_cart_user(client)
    first = place(client, headers, shown["confirmation_id"]).json()
    second = place(client, headers, shown["confirmation_id"])
    assert second.status_code == 200 and second.json()["id"] == first["id"] and second.json()["already_placed"] is True
    assert orders_of(engine, user_id_of(client, headers)) == 1


def test_a_used_id_still_returns_the_order_after_it_expired(client, engine):
    headers, shown = simple_cart_user(client)
    first = place(client, headers, shown["confirmation_id"]).json()
    db_change(engine, Confirmation, shown["confirmation_id"], expires_at=datetime.now(timezone.utc) - timedelta(hours=1))
    assert place(client, headers, shown["confirmation_id"]).json()["id"] == first["id"]


def test_a_used_id_cannot_order_a_refilled_cart(client, engine):
    headers, shown = simple_cart_user(client)
    first = place(client, headers, shown["confirmation_id"]).json()
    add(client, headers, DISH_A1["id"], 2)  # the same cart again
    again = place(client, headers, shown["confirmation_id"])
    assert again.json()["id"] == first["id"]  # the old order, not a new one
    assert orders_of(engine, user_id_of(client, headers)) == 1
    assert cart_lines(client, headers) == [(DISH_A1["id"], 2)]  # the new cart is untouched


def test_an_old_cancelled_id_cannot_order_a_refilled_cart(client, engine):
    headers, shown = simple_cart_user(client)
    newer = good_preview(client, headers)
    set_qty(client, headers, DISH_A1["id"], 0)
    add(client, headers, DISH_A1["id"], 2)  # refilled with exactly the same dishes
    assert code(place(client, headers, shown["confirmation_id"])) == "CONFIRMATION_INVALID"
    assert orders_of(engine, user_id_of(client, headers)) == 0
    assert place(client, headers, newer["confirmation_id"]).status_code == 200  # only the latest id works


def test_expired_id_is_refused_and_changes_nothing(client, engine):
    headers, shown = simple_cart_user(client)
    db_change(engine, Confirmation, shown["confirmation_id"], expires_at=datetime.now(timezone.utc) - timedelta(seconds=1))
    response = place(client, headers, shown["confirmation_id"])
    assert response.status_code == 409 and code(response) == "CONFIRMATION_EXPIRED"
    assert "Preview your order again" in response.json()["error"]["message"]
    assert orders_of(engine, user_id_of(client, headers)) == 0
    assert cart_lines(client, headers) == [(DISH_A1["id"], 2)]


# ---------- place order: things that change after the preview ----------

@pytest.mark.parametrize("how", ["add_other_dish", "more_quantity", "less_quantity", "remove_dish", "clear_and_other_dish"])
def test_cart_changed_after_preview(client, engine, how):
    headers, shown = simple_cart_user(client)
    if how == "add_other_dish":
        add(client, headers, DISH_A2["id"])
    elif how == "more_quantity":
        add(client, headers, DISH_A1["id"])
    elif how == "less_quantity":
        set_qty(client, headers, DISH_A1["id"], 1)
    elif how == "remove_dish":
        set_qty(client, headers, DISH_A1["id"], 0)
    else:
        client.delete("/api/cart", headers=headers)
        add(client, headers, DISH_A2["id"], 2)
    before = cart_lines(client, headers)
    response = place(client, headers, shown["confirmation_id"])
    assert response.status_code == 409 and code(response) == "CONFIRMATION_INVALID", response.text
    assert "Preview your order again" in response.json()["error"]["message"]
    assert orders_of(engine, user_id_of(client, headers)) == 0
    assert cart_lines(client, headers) == before  # a refusal changes nothing


def test_empty_cart_after_preview_is_refused(client, engine):
    headers, shown = simple_cart_user(client)
    client.delete("/api/cart", headers=headers)
    assert code(place(client, headers, shown["confirmation_id"])) == "CONFIRMATION_INVALID"
    assert orders_of(engine, user_id_of(client, headers)) == 0


def test_price_change_after_preview(client, engine):
    headers, shown = simple_cart_user(client)
    old = db_change(engine, Dish, DISH_A1["id"], price=DISH_A1["price"] + 7)
    try:
        response = place(client, headers, shown["confirmation_id"])
    finally:
        db_change(engine, Dish, DISH_A1["id"], **old)
    assert code(response) == "CONFIRMATION_INVALID" and "price" in response.json()["error"]["message"]
    assert orders_of(engine, user_id_of(client, headers)) == 0


def test_address_change_after_preview(client, engine):
    headers, shown = simple_cart_user(client)
    client.put("/api/me", headers=headers, json={"address": "A different street, Bengaluru"})
    response = place(client, headers, shown["confirmation_id"])
    assert code(response) == "CONFIRMATION_INVALID"
    assert orders_of(engine, user_id_of(client, headers)) == 0
    # a fresh preview shows the new address, and that one works
    fresh = good_preview(client, headers)
    assert fresh["delivery_address"] == "A different street, Bengaluru"
    assert place(client, headers, fresh["confirmation_id"]).json()["delivery_address"] == "A different street, Bengaluru"


def test_profile_allergen_change_after_preview(client, engine):
    dish = RISKY_DISH
    headers = make_user(client)
    add(client, headers, dish["id"])
    shown = good_preview(client, headers)
    client.put("/api/me", headers=headers, json={"allergens": [dish["allergens"][0]]})
    response = place(client, headers, shown["confirmation_id"])
    assert response.status_code == 409 and code(response) == "ALLERGEN_CONFLICT"
    assert orders_of(engine, user_id_of(client, headers)) == 0 and cart_lines(client, headers) == [(dish["id"], 1)]


def test_profile_diet_change_after_preview(client, engine):
    dish = NONVEG_DISH
    headers = make_user(client)
    add(client, headers, dish["id"])
    shown = good_preview(client, headers)
    client.put("/api/me", headers=headers, json={"diet": "veg"})
    assert code(place(client, headers, shown["confirmation_id"])) == "DIET_CONFLICT"
    assert orders_of(engine, user_id_of(client, headers)) == 0


def test_profile_city_change_after_preview(client, engine):
    headers, shown = simple_cart_user(client)
    client.put("/api/me", headers=headers, json={"city": "Mumbai"})
    response = place(client, headers, shown["confirmation_id"])
    assert response.status_code == 409 and code(response) in ("OUT_OF_AREA", "CONFIRMATION_INVALID")
    assert orders_of(engine, user_id_of(client, headers)) == 0


def test_restaurant_closing_after_preview(client, engine):
    headers, shown = simple_cart_user(client)
    old = db_change(engine, Restaurant, REST_A["id"], is_open=False)
    try:
        response = place(client, headers, shown["confirmation_id"])
    finally:
        db_change(engine, Restaurant, REST_A["id"], **old)
    assert response.status_code == 409 and code(response) == "RESTAURANT_CLOSED"
    assert orders_of(engine, user_id_of(client, headers)) == 0
    assert place(client, headers, shown["confirmation_id"]).status_code == 200  # open again: the same id still works


def test_profile_budget_lowered_after_preview_needs_confirmation(client, engine):
    headers, shown = simple_cart_user(client, budget=5000)
    client.put("/api/me", headers=headers, json={"budget": 10})
    assert code(place(client, headers, shown["confirmation_id"])) == "OVER_BUDGET"
    assert place(client, headers, shown["confirmation_id"], budget_confirmed=True).status_code == 200


# ---------- place order: budget and high value ----------

def test_over_budget_needs_budget_confirmed(client, engine):
    headers = make_user(client, budget=100)
    add(client, headers, DISH_A1["id"], 2)
    shown = good_preview(client, headers)
    assert shown["needs_budget_confirmation"] is True
    response = place(client, headers, shown["confirmation_id"])
    assert response.status_code == 409 and code(response) == "OVER_BUDGET"
    assert "budget_confirmed=true" in response.json()["error"]["message"]
    assert orders_of(engine, user_id_of(client, headers)) == 0 and cart_lines(client, headers) == [(DISH_A1["id"], 2)]
    # the refusal changed nothing, so the same id works once the user agrees
    assert place(client, headers, shown["confirmation_id"], budget_confirmed=True).status_code == 200


def test_the_limit_from_max_total_is_stored_with_the_id(client, engine):
    headers = make_user(client)  # no profile budget at all
    add(client, headers, DISH_A1["id"], 2)
    shown = good_preview(client, headers, max_total=50)
    assert code(place(client, headers, shown["confirmation_id"])) == "OVER_BUDGET"
    assert place(client, headers, shown["confirmation_id"], budget_confirmed=True).status_code == 200


def test_total_exactly_on_the_budget_needs_no_flag(client):
    headers = make_user(client, budget=DISH_A1["price"] * 2)
    add(client, headers, DISH_A1["id"], 2)
    assert place(client, headers, good_preview(client, headers)["confirmation_id"]).status_code == 200


def test_exactly_2000_needs_no_high_value_flag(client):
    headers = make_user(client)
    fill_big_cart(client, headers, EXACT_2000)
    shown = good_preview(client, headers)
    response = place(client, headers, shown["confirmation_id"])
    assert response.status_code == 200 and response.json()["total"] == 2000


def test_just_above_2000_needs_the_high_value_flag(client, engine):
    headers = make_user(client)
    fill_big_cart(client, headers, JUST_ABOVE_2000)
    shown = good_preview(client, headers)
    refused = place(client, headers, shown["confirmation_id"])
    assert refused.status_code == 409 and code(refused) == "HIGH_VALUE_NEEDS_CONFIRMATION"
    assert "high_value_confirmed=true" in refused.json()["error"]["message"]
    assert orders_of(engine, user_id_of(client, headers)) == 0
    # budget_confirmed is the wrong flag for this
    assert code(place(client, headers, shown["confirmation_id"], budget_confirmed=True)) == "HIGH_VALUE_NEEDS_CONFIRMATION"
    assert place(client, headers, shown["confirmation_id"], high_value_confirmed=True).status_code == 200


def test_when_both_apply_both_flags_are_needed(client, engine):
    headers = make_user(client, budget=500)
    fill_big_cart(client, headers, JUST_ABOVE_2000)
    shown = good_preview(client, headers)
    assert shown["needs_budget_confirmation"] and shown["needs_high_value_confirmation"]
    neither = place(client, headers, shown["confirmation_id"])
    assert code(neither) == "OVER_BUDGET"
    assert "budget_confirmed=true" in neither.json()["error"]["message"] and "high_value_confirmed=true" in neither.json()["error"]["message"]
    only_budget = place(client, headers, shown["confirmation_id"], budget_confirmed=True)
    assert code(only_budget) == "HIGH_VALUE_NEEDS_CONFIRMATION"
    only_high = place(client, headers, shown["confirmation_id"], high_value_confirmed=True)
    assert code(only_high) == "OVER_BUDGET"
    assert orders_of(engine, user_id_of(client, headers)) == 0
    both = place(client, headers, shown["confirmation_id"], budget_confirmed=True, high_value_confirmed=True)
    assert both.status_code == 200


@pytest.mark.parametrize("bad", ["true", "True", "yes", 1, 0, None, [], {}])
def test_flags_must_be_real_booleans(client, engine, bad):
    headers = make_user(client, budget=100)
    add(client, headers, DISH_A1["id"], 2)
    shown = good_preview(client, headers)
    for flag in ("budget_confirmed", "high_value_confirmed"):
        response = place(client, headers, shown["confirmation_id"], **{flag: bad})
        assert response.status_code == 422 and code(response) == "INVALID_INPUT", (flag, bad)
    assert orders_of(engine, user_id_of(client, headers)) == 0


# ---------- at the same time, and errors in the middle ----------

def run_at_once(engine, user_id, jobs):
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
        t.join(timeout=90)
    return results


def test_the_same_id_sent_ten_times_at_once_makes_exactly_one_order(client, engine):
    headers, shown = simple_cart_user(client)
    user_id = user_id_of(client, headers)
    job = lambda session, user: checkout.place_order(session, user, shown["confirmation_id"])
    results = run_at_once(engine, user_id, [job] * 10)
    assert all(isinstance(r, dict) for r in results), results
    assert len({r["id"] for r in results}) == 1  # everyone got the same order
    assert sum(1 for r in results if r["already_placed"] is False) == 1
    assert orders_of(engine, user_id) == 1
    assert count(engine, OrderItem, order_id=results[0]["id"]) == 1


def test_two_different_ids_at_once_only_one_order_for_one_cart(client, engine):
    headers, first = simple_cart_user(client)
    user_id = user_id_of(client, headers)
    job_a = lambda session, user: checkout.place_order(session, user, first["confirmation_id"])
    results = run_at_once(engine, user_id, [job_a, job_a, job_a])
    assert orders_of(engine, user_id) == 1 and len({r["id"] for r in results if isinstance(r, dict)}) == 1


def test_preview_and_place_at_the_same_time_never_double_order(client, engine):
    headers, shown = simple_cart_user(client)
    user_id = user_id_of(client, headers)
    jobs = [
        lambda session, user: checkout.place_order(session, user, shown["confirmation_id"]),
        lambda session, user: checkout.preview_order(session, user),
    ]
    results = run_at_once(engine, user_id, jobs)
    assert orders_of(engine, user_id) <= 1
    with Session(engine) as session:
        unused = session.scalars(select(Confirmation).where(
            Confirmation.user_id == user_id, Confirmation.used_at.is_(None), Confirmation.cancelled_at.is_(None))).all()
    assert len(unused) <= 1  # at most one live id, whichever request won


def test_an_error_in_the_middle_leaves_nothing_half_saved(client, engine, monkeypatch):
    headers, shown = simple_cart_user(client)
    user_id = user_id_of(client, headers)
    other_id = good_preview(client, headers)  # replaces `shown`, so use this one as the live id
    live = other_id["confirmation_id"]

    def boom(session, cart):
        raise RuntimeError("simulated crash after the order rows were written")

    monkeypatch.setattr(cart_logic, "empty_cart", boom)
    with Session(engine) as session:
        user = session.get(User, user_id)
        with pytest.raises(RuntimeError):
            checkout.place_order(session, user, live)
    monkeypatch.undo()

    assert orders_of(engine, user_id) == 0
    with Session(engine) as session:
        confirmation = session.get(Confirmation, live)
        assert confirmation.used_at is None and confirmation.cancelled_at is None  # still usable
        assert session.scalar(select(func.count()).select_from(OrderItem).join(Order, Order.id == OrderItem.order_id)
                              .where(Order.user_id == user_id)) == 0
    assert cart_lines(client, headers) == [(DISH_A1["id"], 2)]  # cart intact
    assert place(client, headers, live).status_code == 200  # and the same id then works normally


def test_checkout_calls_use_the_users_own_cart_only(client, engine):
    a, shown_a = simple_cart_user(client)
    b = make_user(client)
    add(client, b, DISH_A2["id"], 1)
    place(client, a, shown_a["confirmation_id"])
    assert cart_lines(client, b) == [(DISH_A2["id"], 1)]  # b's cart was not touched by a's order
    assert orders_of(engine, user_id_of(client, b)) == 0
