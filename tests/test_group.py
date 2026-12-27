"""Order with friends: friends only suggest through a shared link. Only the host can put anything in the cart."""
from datetime import timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app import group
from app.models import Dish, GroupLink, Restaurant, now_utc
from app.policy import check_dish

HOST = {"diet": "veg", "allergens": ["peanut"], "budget": 777}
FRIEND = {"diet": "nonveg", "allergens": ["dairy"]}


@pytest.fixture(autouse=True)
def fresh_link_limit():
    group.limiter.calls.clear()


@pytest.fixture(scope="module")
def menu(client, engine):
    """One open Bengaluru restaurant with a dish each limit hides, and two dishes that are fine for both."""
    host, friend = SimpleNamespace(**HOST), SimpleNamespace(**FRIEND)
    with Session(engine) as session:
        for place in session.scalars(select(Restaurant).where(Restaurant.city == "Bengaluru", Restaurant.is_open)):
            dishes = session.scalars(select(Dish).where(Dish.restaurant_id == place.id).order_by(Dish.id)).all()
            both = [d.id for d in dishes if not check_dish(host, d) and not check_dish(friend, d)]
            not_host = [d.id for d in dishes if check_dish(host, d) and not check_dish(friend, d)]
            not_friend = [d.id for d in dishes if check_dish(friend, d) and not check_dish(host, d)]
            if len(both) > 1 and not_host and not_friend:
                return SimpleNamespace(id=place.id, name=place.name, both=both, not_host=not_host[0], not_friend=not_friend[0])
    raise AssertionError("no restaurant fits this test")


def login(client, **profile):
    body = {"city": "Bengaluru", "diet": "nonveg", "allergens": [], **profile}
    token = client.post("/api/eval/token", json=body).json()["token"]
    return {"Authorization": f"Bearer {token}"}


def start(client, menu, **profile):
    host = login(client, **{**HOST, **profile})
    made = client.post("/api/group", json={"restaurant_id": menu.id}, headers=host)
    assert made.status_code == 200, made.text
    return host, made.json()["code"]


def suggest(client, code, dish_id, name="Asha", **limits):
    return client.post(f"/api/group/{code}/suggest", json={**FRIEND, **limits, "name": name, "dish_id": dish_id})


def waiting(client, host):
    return client.get("/api/group", headers=host).json()["group"]["suggestions"]


def friend_answers(client, code, menu):
    return [
        client.get(f"/api/group/{code}"),
        client.post(f"/api/group/{code}/menu", json=FRIEND),
        suggest(client, code, menu.both[0]),
    ]


def test_the_code_is_long_and_random(client, menu):
    _, first = start(client, menu)
    _, second = start(client, menu)
    assert first != second and len(first) >= 22  # 22 URL letters hold 128 bits


def test_wrong_expired_and_closed_codes_look_the_same(client, engine, menu):
    wrong = friend_answers(client, "x" * 32, menu)

    host, expired_code = start(client, menu)
    with Session(engine) as session:
        session.execute(update(GroupLink).values(expires_at=now_utc() - timedelta(seconds=1)))
        session.commit()
    expired = friend_answers(client, expired_code, menu)

    host, closed_code = start(client, menu)
    assert client.delete("/api/group", headers=host).status_code == 200
    closed = friend_answers(client, closed_code, menu)

    answers = wrong + expired + closed
    assert {r.status_code for r in answers} == {404}
    assert len({r.text for r in answers}) == 1


def test_a_link_lasts_two_hours(client, engine, menu):
    start(client, menu)
    with Session(engine) as session:
        link = session.scalar(select(GroupLink).order_by(GroupLink.id.desc()))
    assert timedelta(hours=1, minutes=59) < link.expires_at - now_utc() <= timedelta(hours=2)


@pytest.mark.parametrize("hidden", ["not_friend", "not_host"])
def test_a_dish_must_be_safe_for_the_friend_and_the_host(client, menu, hidden):
    host, code = start(client, menu)
    dish_id = getattr(menu, hidden)
    shown = [d["id"] for d in client.post(f"/api/group/{code}/menu", json=FRIEND).json()["dishes"]]
    assert dish_id not in shown and set(menu.both) <= set(shown)

    refused = suggest(client, code, dish_id)  # asking for it directly is checked again
    assert refused.status_code == 404 and waiting(client, host) == []


def test_the_refusal_never_says_whose_limit_it_was(client, menu):
    _, code = start(client, menu)
    answers = [suggest(client, code, menu.not_host), suggest(client, code, menu.not_friend), suggest(client, code, "D9999")]
    assert len({r.text for r in answers}) == 1


def test_nothing_private_in_the_friends_answers(client, menu):
    host = login(client, **HOST)
    client.put("/api/me", json={"address": "221 Secret Lane"}, headers=host)
    client.post("/api/cart/items", json={"dish_id": menu.both[1], "quantity": 3}, headers=host)
    code = client.post("/api/group", json={"restaurant_id": menu.id}, headers=host).json()["code"]

    info, listed, sent = friend_answers(client, code, menu)
    assert set(info.json()) == {"restaurant", "cuisine", "expires_at"}
    assert set(listed.json()) == {"restaurant", "dishes"}
    assert all(set(d) == {"id", "name", "price", "veg_type", "spice"} for d in listed.json()["dishes"])
    assert set(sent.json()) == {"suggested"}
    for response in (info, listed, sent):
        for secret in ("Secret Lane", "777", "peanut", "budget", "address", "email", "quantity"):
            assert secret not in response.text


def test_a_friend_cannot_reach_the_cart_or_orders(client, menu):
    host, code = start(client, menu)
    suggest(client, code, menu.both[0])
    as_friend = {"Authorization": f"Bearer {code}"}
    number = waiting(client, host)[0]["id"]
    for method, path in [
        ("get", "/api/cart"), ("post", "/api/cart/items"), ("get", "/api/orders"), ("post", "/api/orders/preview"),
        ("get", "/api/group"), ("post", "/api/group"), ("delete", "/api/group"), ("post", f"/api/group/suggestions/{number}/add"),
    ]:
        for headers in ({}, as_friend):
            assert client.request(method.upper(), path, headers=headers).status_code == 401, path
    mcp = client.post("/mcp", headers={**as_friend, "Accept": "application/json, text/event-stream"}, json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert mcp.status_code == 401
    assert client.get("/api/cart", headers=host).json()["items"] == []  # suggesting added nothing


def test_add_goes_through_the_normal_cart_and_a_double_click_adds_once(client, menu):
    host, code = start(client, menu)
    suggest(client, code, menu.both[0])
    row = waiting(client, host)[0]
    assert row["name"] == "Asha" and row["status"] == "waiting"

    for _ in range(2):
        response = client.post(f"/api/group/suggestions/{row['id']}/add", headers=host)
        assert response.status_code == 200
    assert [(i["dish_id"], i["quantity"]) for i in response.json()["items"]] == [(menu.both[0], 1)]
    assert waiting(client, host)[0]["status"] == "added"


def test_add_keeps_every_normal_check(client, menu):
    host, code = start(client, menu)
    suggest(client, code, menu.both[0])
    row = waiting(client, host)[0]
    client.put("/api/me", json={"allergens": ["fish"]}, headers=host)  # the host's rules got stricter afterwards

    refused = client.post(f"/api/group/suggestions/{row['id']}/add", headers=host)
    assert refused.json()["error"]["code"] == "ALLERGEN_CONFLICT"
    assert waiting(client, host)[0]["status"] == "waiting"  # it can be tried again or removed


def test_remove_and_only_your_own_suggestions(client, menu):
    host, code = start(client, menu)
    suggest(client, code, menu.both[0])
    number = waiting(client, host)[0]["id"]
    other, _ = start(client, menu)
    for action in ("add", "remove"):
        assert client.post(f"/api/group/suggestions/{number}/{action}", headers=other).status_code == 404

    assert client.post(f"/api/group/suggestions/{number}/remove", headers=host).status_code == 200
    assert waiting(client, host) == []
    client.post(f"/api/group/suggestions/{number}/add", headers=host)
    assert client.get("/api/cart", headers=host).json()["items"] == []


def test_twenty_suggestions_per_link(client, menu):
    _, code = start(client, menu)
    codes = [suggest(client, code, menu.both[0], name=f"Friend {n}").status_code for n in range(21)]
    assert codes == [200] * 20 + [422]


def test_the_same_friend_suggesting_twice_is_one_line(client, menu):
    host, code = start(client, menu)
    suggest(client, code, menu.both[0])
    suggest(client, code, menu.both[0])
    assert len(waiting(client, host)) == 1


def test_names_are_cleaned(client, menu):
    host, code = start(client, menu)
    assert suggest(client, code, menu.both[0], name="  Ravi\n\u202e  K ").status_code == 200
    assert waiting(client, host)[0]["name"] == "Ravi K"
    for bad in ("   ", "x" * 31, "a\x00b"):
        assert suggest(client, code, menu.both[0], name=bad).status_code == 422


def test_the_public_routes_are_rate_limited(client, menu, monkeypatch):
    _, code = start(client, menu)
    monkeypatch.setattr(group.limiter, "limit", 3)
    assert [client.get(f"/api/group/{code}").status_code for _ in range(4)] == [200, 200, 200, 429]


def test_the_restaurant_must_be_open_and_in_your_city(client, engine, menu):
    host = login(client, city="Pune")
    assert client.post("/api/group", json={"restaurant_id": menu.id}, headers=host).json()["error"]["code"] == "OUT_OF_AREA"
    assert client.post("/api/group", json={"restaurant_id": "R999"}, headers=host).json()["error"]["code"] == "NOT_FOUND"
    with Session(engine) as session:
        shut = session.scalar(select(Restaurant).where(Restaurant.is_open.is_(False)))
    response = client.post("/api/group", json={"restaurant_id": shut.id}, headers=login(client, city=shut.city))
    assert response.json()["error"]["code"] == "RESTAURANT_CLOSED"


def test_a_new_link_closes_the_old_one(client, menu):
    host, first = start(client, menu)
    second = client.post("/api/group", json={"restaurant_id": menu.id}, headers=host).json()["code"]
    assert client.get(f"/api/group/{first}").status_code == 404
    assert client.get(f"/api/group/{second}").status_code == 200
