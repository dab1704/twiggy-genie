"""Replies sent word by word, and order tracking pushed by the server."""
import json
from datetime import timedelta

import pytest
from sqlalchemy import update
from sqlalchemy.orm import Session

from app import live
from app.models import Order, now_utc
from test_genie import DISH_A1, calls, chat, model, new_user, text, use  # noqa: F401  (model is a fixture)


def place(client, user) -> int:
    client.post("/api/cart/items", headers=user, json={"dish_id": DISH_A1["id"], "quantity": 1})
    shown = client.post("/api/orders/preview", headers=user, json={}).json()
    body = {"confirmation_id": shown["confirmation_id"], "budget_confirmed": True, "high_value_confirmed": True}
    placed = client.post("/api/orders", headers=user, json=body)
    assert placed.status_code == 200, placed.text
    return placed.json()["id"]


def started(engine, order_id: int, seconds_ago: float) -> None:
    with Session(engine) as session:
        session.execute(update(Order).where(Order.id == order_id).values(placed_at=now_utc() - timedelta(seconds=seconds_ago)))
        session.commit()


def events(response) -> list[tuple[str, dict]]:
    assert response.status_code == 200, response.text
    blocks = [b for b in response.text.split("\n\n") if b.startswith("event: ")]
    return [(b.split("\n")[0][7:], json.loads(b.split("\n")[1][6:])) for b in blocks]


# ---------- word by word ----------

def test_a_reply_comes_word_by_word_and_then_whole(client, model):
    model.script = [text("Hello there, what would you like to eat?")]
    reply = chat(client, new_user(client), "hi")
    pieces = [d["text"] for d in reply.all("text_delta")]
    assert len(pieces) == 8 and "".join(pieces) == reply.text
    names = [name for name, _ in reply.events]
    assert names.index("text") > max(i for i, n in enumerate(names) if n == "text_delta")


def test_a_question_comes_word_by_word_too(client, model):
    model.script = [use("ask_user", question="Spicy or sweet?", options=["Spicy", "Sweet"])]
    reply = chat(client, new_user(client), "i am hungry")
    assert "".join(d["text"] for d in reply.all("text_delta")) == reply.all("question")[0]["question"]


def test_a_wrong_claim_is_never_sent_not_even_one_word(client, model):
    model.script = [text("Your order has been placed! Enjoy.")]
    reply = chat(client, new_user(client), "hi")
    assert "placed! Enjoy" not in reply.raw and "Enjoy" not in "".join(d["text"] for d in reply.all("text_delta"))


def test_the_preview_is_not_cut_into_words(client, model):
    model.script = [calls(("add_to_cart", {"dish_id": DISH_A1["id"], "quantity": 1})), text("Done.")]
    reply = chat(client, new_user(client), "add it")
    assert "Here is your order" in reply.text
    assert "Here is your order" not in "".join(d["text"] for d in reply.all("text_delta"))


# ---------- live orders ----------

def test_every_status_is_pushed_once_and_then_the_line_closes(client, engine, monkeypatch):
    user = new_user(client)
    order_id = place(client, user)
    clock = iter([80, 160, 215, 215, 300])

    async def time_passes(seconds):
        assert 0 < seconds <= live.LOOK_AGAIN_SECONDS
        started(engine, order_id, next(clock))

    monkeypatch.setattr(live, "wait", time_passes)
    got = events(client.get("/api/orders/live", headers=user))
    assert [d["status"] for n, d in got if n == "order"] == ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
    assert got[-1] == ("done", {"moving": False}) and not live._open_lines


def test_a_cancel_from_another_place_is_pushed(client, engine, monkeypatch):
    user = new_user(client)
    order_id = place(client, user)

    async def cancelled_meanwhile(seconds):
        with Session(engine) as session:
            session.execute(update(Order).where(Order.id == order_id).values(cancelled_at=now_utc()))
            session.commit()

    monkeypatch.setattr(live, "wait", cancelled_meanwhile)
    got = events(client.get("/api/orders/live", headers=user))
    assert [d["status"] for n, d in got if n == "order"] == ["PLACED", "CANCELLED"]


def test_it_wakes_up_for_the_next_stage(client, engine, monkeypatch):
    user = new_user(client)
    order_id = place(client, user)
    started(engine, order_id, 72)  # ACCEPTED starts at 75
    pauses = []

    async def note(seconds):
        pauses.append(seconds)
        started(engine, order_id, 300)

    monkeypatch.setattr(live, "wait", note)
    client.get("/api/orders/live", headers=user)
    assert 1 < pauses[0] <= 3.1


def test_only_my_orders_and_only_with_a_login(client, engine):
    owner, stranger = new_user(client), new_user(client)
    started(engine, place(client, owner), 300)
    assert events(client.get("/api/orders/live", headers=stranger)) == [("done", {"moving": False})]
    assert client.get("/api/orders/live").status_code == 401
    key = client.post("/api/agent-tokens", headers=owner).json()["token"]
    assert client.get("/api/orders/live", headers={"Authorization": f"Bearer {key}"}).status_code == 401


def test_too_many_open_lines_are_refused(client, monkeypatch):
    user = new_user(client)
    monkeypatch.setattr(live, "MAX_LINES", 0)
    assert client.get("/api/orders/live", headers=user).status_code == 429


def test_the_minutes_count_down_with_the_order(client, engine, monkeypatch):
    user = new_user(client)
    order_id = place(client, user)
    clock = iter([10, 20, 100, 200, 260, 300])

    async def time_passes(seconds):
        started(engine, order_id, next(clock))

    monkeypatch.setattr(live, "wait", time_passes)
    shown = [d for n, d in events(client.get("/api/orders/live", headers=user)) if n == "order"]
    left = [d["minutes_left"] for d in shown]
    assert left[0] == shown[0]["eta_min"] and left[-1] == 0 and left == sorted(left, reverse=True) and len(set(left)) >= 5
    assert all((d["minutes_left"] == 0) == (d["status"] == "DELIVERED") for d in shown)
    assert len({d["eta_min"] for d in shown}) == 1  # the promise itself never changes


def test_genie_knows_the_minutes_left(client, engine, model):
    user = new_user(client)
    order_id = place(client, user)
    started(engine, order_id, 135)  # half way
    order = client.get(f"/api/orders/{order_id}", headers=user).json()
    assert 0 < order["minutes_left"] <= order["eta_min"] / 2 + 1
    model.script = [use("track_order", order_id=order_id), text("Almost there.")]
    chat(client, user, "where is my order?")
    told = json.loads(model.requests[-1]["messages"][-1]["content"])
    assert told["minutes_left"] == order["minutes_left"] and "eta_min" not in told
