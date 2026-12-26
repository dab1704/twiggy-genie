"""Crash fixes from the chunk 4 review: odd ids must give a clean error, never a 500.

The fixes live in the shared logic (orders.py, cart.py, catalog.py, checkout.py),
so the last tests call those functions directly, the way the MCP tools will.
"""
import pytest
from sqlalchemy.orm import Session

from app import cart as cart_logic
from app import catalog, checkout, orders
from app.errors import AppError
from app.models import Cart, Restaurant, User
from test_cart import DISH_A1, REST_A, add, cart, code, make_user

NUL_FORMS = ["%00", "abc%00def", "R001%00"]  # as they appear in a URL
BIG_ORDER_IDS = [99999999999, 2**31, 2**63, 0, -1]


def user_id_of(client, headers):
    return client.get("/api/me", headers=headers).json()["id"]


# ---------- 1. order ids too big for the database column ----------

@pytest.mark.parametrize("order_id", BIG_ORDER_IDS)
def test_huge_order_id_is_not_found_over_http(client, order_id):
    headers = make_user(client)
    read = client.get(f"/api/orders/{order_id}", headers=headers)
    cancel = client.post(f"/api/orders/{order_id}/cancel", headers=headers)
    for response in (read, cancel):
        assert response.status_code == 404 and code(response) == "NOT_FOUND"


@pytest.mark.parametrize("order_id", BIG_ORDER_IDS + [True, "5", None, 1.5])
def test_huge_or_odd_order_id_is_not_found_in_the_logic(client, engine, order_id):
    user_id = user_id_of(client, make_user(client))
    with Session(engine) as session:
        user = session.get(User, user_id)
        for function in (orders.get_order, orders.cancel_order):
            with pytest.raises(AppError) as error:
                function(session, user, order_id)
            assert error.value.code == "NOT_FOUND"


# ---------- 2. null characters in ids ----------

@pytest.mark.parametrize("bad", NUL_FORMS)
def test_null_character_in_a_menu_url_is_not_found(client, bad):
    headers = make_user(client)
    response = client.get(f"/api/restaurants/{bad}/menu", headers=headers)
    assert response.status_code == 404 and code(response) == "NOT_FOUND"


@pytest.mark.parametrize("bad", NUL_FORMS)
def test_null_character_in_a_cart_line_url_is_not_found(client, bad):
    headers = make_user(client)
    add(client, headers, DISH_A1["id"])
    response = client.put(f"/api/cart/items/{bad}", headers=headers, json={"quantity": 1})
    assert response.status_code == 404 and code(response) == "NOT_FOUND"


def test_null_character_in_a_dish_id_in_the_body_is_not_found(client):
    headers = make_user(client)
    for bad in ["\u0000", "D0001\u0000", "\u0000D0001"]:
        response = client.post("/api/cart/items", headers=headers, json={"dish_id": bad})
        assert response.status_code == 404 and code(response) == "NOT_FOUND", bad


def test_null_character_in_a_confirmation_id_is_confirmation_invalid(client):
    headers = make_user(client)
    for bad in ["\u0000", "abc\u0000def"]:
        response = client.post("/api/orders", headers=headers, json={"confirmation_id": bad})
        assert response.status_code == 409 and code(response) == "CONFIRMATION_INVALID", bad


def test_null_character_ids_in_the_shared_logic(client, engine):
    headers = make_user(client)
    add(client, headers, DISH_A1["id"])
    with Session(engine) as session:
        user = session.get(User, user_id_of(client, headers))
        calls = [
            (lambda: catalog.get_menu(session, user, "R001\u0000"), "NOT_FOUND"),
            (lambda: cart_logic.add_item(session, user, "D0001\u0000", 1), "NOT_FOUND"),
            (lambda: cart_logic.set_quantity(session, user, "D0001\u0000", 1), "NOT_FOUND"),
            (lambda: checkout.place_order(session, user, "x\u0000y"), "CONFIRMATION_INVALID"),
        ]
        for call, expected in calls:
            with pytest.raises(AppError) as error:
                call()
            assert error.value.code == expected


# ---------- 3. a cart cleared between view_cart's two queries ----------

def test_view_cart_treats_a_cart_with_no_lines_but_a_restaurant_as_empty(client, engine):
    """This is the state the race leaves behind: the cart row still names a restaurant but its lines are gone."""
    headers = make_user(client)
    user_id = user_id_of(client, headers)
    with Session(engine) as session:
        session.add(Cart(user_id=user_id, restaurant_id=REST_A["id"]))
        session.commit()
    with Session(engine) as session:
        view = cart_logic.view_cart(session, session.get(User, user_id))
    assert view["items"] == [] and view["total"] == 0
    assert view["restaurant"] is None and view["eta"] is None and view["problems"] == []
    assert cart(client, headers)["items"] == []  # and over HTTP
