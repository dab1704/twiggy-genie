"""Order read and cancel tests.

Orders cannot be placed yet (that is chunk 5), so each test inserts an order straight into the test
database, with a placed_at far enough in the past to be in the stage it wants.
"""
import secrets
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy.orm import Session

from app.models import Confirmation, Order, OrderItem

PREP, TRAVEL = 10, 15  # minutes (the real ETA). Status clock: ACCEPTED 75 s, PREPARING 150 s, OUT 210 s, DELIVERED 270 s.
ADDRESS = "Twiggy test address, Bengaluru"


def make_user(client):
    token = client.post("/api/eval/token", json={"diet": "nonveg", "allergens": [], "city": "Bengaluru"}).json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    return headers, client.get("/api/me", headers=headers).json()["id"]


def insert_order(engine, user_id, age_seconds, cancelled_after=None):
    """An order placed age_seconds ago, with two dishes. Returns its id."""
    placed_at = datetime.now(timezone.utc) - timedelta(seconds=age_seconds)
    with Session(engine) as session:
        confirmation = Confirmation(
            id=secrets.token_urlsafe(16), user_id=user_id, cart_hash="test", total=700,
            expires_at=placed_at + timedelta(minutes=10), used_at=placed_at,
        )
        session.add(confirmation)
        session.flush()
        order = Order(
            user_id=user_id, restaurant_id="R001", confirmation_id=confirmation.id, total=700, placed_at=placed_at,
            cancelled_at=None if cancelled_after is None else placed_at + timedelta(seconds=cancelled_after),
            delivery_address=ADDRESS, delivery_lat=12.9, delivery_lng=77.6,
            prep_minutes=PREP, travel_minutes=TRAVEL, eta_minutes=PREP + TRAVEL,
        )
        session.add(order)
        session.flush()
        session.add_all([
            OrderItem(order_id=order.id, dish_id="D0001", name="Mysore Masala Dosa", unit_price=200, quantity=2),
            OrderItem(order_id=order.id, dish_id="D0002", name="Filter Coffee", unit_price=300, quantity=1),
        ])
        session.commit()
        return order.id


def get_order(client, headers, order_id):
    return client.get(f"/api/orders/{order_id}", headers=headers)


def code(response):
    return response.json()["error"]["code"]


# ---------- reading ----------

def test_no_orders_yet(client):
    headers, _ = make_user(client)
    assert client.get("/api/orders", headers=headers).json() == {"orders": []}


def test_order_detail(client, engine):
    headers, user_id = make_user(client)
    order_id = insert_order(engine, user_id, age_seconds=100)
    body = get_order(client, headers, order_id).json()
    assert body["id"] == order_id and body["status"] == "ACCEPTED"
    assert body["restaurant"]["id"] == "R001" and body["total"] == 700
    assert body["eta"] == {"prep_min": PREP, "travel_min": TRAVEL, "eta_min": 25}
    assert body["delivery_address"] == ADDRESS and body["can_cancel"] is True
    assert body["status_is_simulated"] is True and body["eta_min"] == PREP + TRAVEL
    assert body["items"][0] == {"dish_id": "D0001", "name": "Mysore Masala Dosa", "unit_price": 200, "quantity": 2, "line_total": 400}
    assert [s["status"] for s in body["timeline"]] == ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
    assert [s["reached"] for s in body["timeline"]] == [True, True, False, False, False]


def test_list_shows_newest_first_with_live_status(client, engine):
    headers, user_id = make_user(client)
    older = insert_order(engine, user_id, age_seconds=5000)
    newer = insert_order(engine, user_id, age_seconds=10)
    orders = client.get("/api/orders", headers=headers).json()["orders"]
    assert [(o["id"], o["status"]) for o in orders] == [(newer, "PLACED"), (older, "DELIVERED")]


@pytest.mark.parametrize(
    "age, status",
    [(10, "PLACED"), (100, "ACCEPTED"), (180, "PREPARING"), (240, "OUT_FOR_DELIVERY"), (300, "DELIVERED")],
)
def test_each_status_through_the_api(client, engine, age, status):
    headers, user_id = make_user(client)
    assert get_order(client, headers, insert_order(engine, user_id, age)).json()["status"] == status


def test_fast_sim_speeds_up_the_lifecycle(client, engine, monkeypatch):
    headers, user_id = make_user(client)
    order_id = insert_order(engine, user_id, age_seconds=25)  # 25 s old: only delivered in FAST_SIM mode
    assert get_order(client, headers, order_id).json()["status"] == "PLACED"
    monkeypatch.setenv("FAST_SIM", "1")
    assert get_order(client, headers, order_id).json()["status"] == "DELIVERED"


def test_unknown_order_is_not_found(client):
    headers, _ = make_user(client)
    assert code(get_order(client, headers, 987654321)) == "NOT_FOUND"


def test_orders_need_a_token(client):
    assert client.get("/api/orders").status_code == 401
    assert client.get("/api/orders/1").status_code == 401
    assert client.post("/api/orders/1/cancel").status_code == 401


# ---------- another user's order ----------

def test_another_users_order_is_not_found(client, engine):
    owner, owner_id = make_user(client)
    other, _ = make_user(client)
    order_id = insert_order(engine, owner_id, age_seconds=10)
    assert get_order(client, owner, order_id).status_code == 200
    seen = get_order(client, other, order_id)
    assert seen.status_code == 404 and code(seen) == "NOT_FOUND"
    assert client.get("/api/orders", headers=other).json() == {"orders": []}


def test_another_user_cannot_cancel_it(client, engine):
    owner, owner_id = make_user(client)
    other, _ = make_user(client)
    order_id = insert_order(engine, owner_id, age_seconds=10)
    response = client.post(f"/api/orders/{order_id}/cancel", headers=other)
    assert response.status_code == 404 and code(response) == "NOT_FOUND"
    assert get_order(client, owner, order_id).json()["status"] == "PLACED"  # untouched


# ---------- cancel ----------

@pytest.mark.parametrize("age", [0, 74, 75, 149])
def test_cancel_works_while_placed_or_accepted(client, engine, age):
    headers, user_id = make_user(client)
    order_id = insert_order(engine, user_id, age_seconds=age)
    response = client.post(f"/api/orders/{order_id}/cancel", headers=headers)
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "CANCELLED" and response.json()["can_cancel"] is False
    assert get_order(client, headers, order_id).json()["status"] == "CANCELLED"
    assert client.get("/api/orders", headers=headers).json()["orders"][0]["status"] == "CANCELLED"


@pytest.mark.parametrize("age, status", [(151, "PREPARING"), (220, "OUT_FOR_DELIVERY"), (300, "DELIVERED")])
def test_cancel_is_refused_after_that(client, engine, age, status):
    headers, user_id = make_user(client)
    order_id = insert_order(engine, user_id, age_seconds=age)
    response = client.post(f"/api/orders/{order_id}/cancel", headers=headers)
    assert response.status_code == 409 and code(response) == "CANNOT_CANCEL"
    assert status in response.json()["error"]["message"]
    assert get_order(client, headers, order_id).json()["status"] == status  # not changed


def test_cancelling_twice_is_refused(client, engine):
    headers, user_id = make_user(client)
    order_id = insert_order(engine, user_id, age_seconds=10)
    assert client.post(f"/api/orders/{order_id}/cancel", headers=headers).status_code == 200
    second = client.post(f"/api/orders/{order_id}/cancel", headers=headers)
    assert second.status_code == 409 and code(second) == "CANNOT_CANCEL"


def test_a_cancelled_order_stays_cancelled_forever(client, engine):
    headers, user_id = make_user(client)
    order_id = insert_order(engine, user_id, age_seconds=5000, cancelled_after=30)  # would be DELIVERED by now
    body = get_order(client, headers, order_id).json()
    assert body["status"] == "CANCELLED" and body["can_cancel"] is False
    assert [s["status"] for s in body["timeline"]] == ["PLACED", "CANCELLED"]


def test_cancel_unknown_order_is_not_found(client):
    headers, _ = make_user(client)
    assert client.post("/api/orders/987654321/cancel", headers=headers).status_code == 404
