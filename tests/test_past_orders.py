"""Genie remembers what you ordered, but checks everything again today. No AI is used."""
import pytest
from sqlalchemy.orm import Session

from app.models import Dish, Restaurant
from app.past_orders import wants
from test_checkout import DISH_A1, DISH_A2
from test_genie import cart_of, chat, model, new_user, previewed, text, use  # noqa: F401  (model is a fixture)


def order(client, model, user, dish=DISH_A1, quantity=1):
    previewed(client, model, user, dish, quantity)
    placed = chat(client, user, "yes").all("order")[0]
    model.script = []  # from here the model must not be needed
    return placed


@pytest.fixture
def change(engine):
    """Change one row for a test, and put it back after."""
    undo = []

    def set_value(table, row_id, name, value):
        with Session(engine) as session:
            row = session.get(table, row_id)
            undo.append((table, row_id, name, getattr(row, name)))
            setattr(row, name, value)
            session.commit()

    yield set_value
    with Session(engine) as session:
        for table, row_id, name, old in reversed(undo):
            setattr(session.get(table, row_id), name, old)
        session.commit()


@pytest.mark.parametrize("message", ["my usual", "My usual please!", "order my usual", "the usual", "I'll have my usual", "mera usual order kar do"])
def test_usual_phrases(message):
    assert wants(message) == "usual"


@pytest.mark.parametrize("message", ["repeat my last order", "same as last time", "reorder", "order the same again", "pichla order dobara kar do"])
def test_repeat_phrases(message):
    assert wants(message) == "repeat"


@pytest.mark.parametrize("message", ["where is my last order", "cancel my last order", "my usual but less spicy", "is this the usual price", "yes", ""])
def test_other_messages_are_not_taken(message):
    assert wants(message) is None


def test_usual_is_the_dish_ordered_most_and_waits_for_yes(client, model):
    user = new_user(client)
    order(client, model, user, DISH_A1)
    order(client, model, user, DISH_A1)
    order(client, model, user, DISH_A2)
    reply = chat(client, user, "my usual")
    assert reply.state == "AWAITING_CONFIRM" and reply.all("order") == []
    assert [i["dish_id"] for i in cart_of(client, user)["items"]] == [DISH_A1["id"]]
    assert "2 of your past orders" in reply.all("text")[0]["text"]
    assert len(chat(client, user, "yes").all("order")) == 1


def test_repeat_is_the_last_order_with_its_quantity(client, model):
    user = new_user(client)
    order(client, model, user, DISH_A1)
    order(client, model, user, DISH_A2, quantity=3)
    chat(client, user, "repeat my last order")
    assert [(i["dish_id"], i["quantity"]) for i in cart_of(client, user)["items"]] == [(DISH_A2["id"], 3)]


def test_a_new_allergy_or_diet_blocks_the_usual(client, model, change):
    user = new_user(client)
    order(client, model, user)
    change(Dish, DISH_A1["id"], "allergens", ["peanut"])
    client.put("/api/me", headers=user, json={"allergens": ["peanut"]})
    reply = chat(client, user, "my usual")
    assert reply.all("text")[0]["text"].startswith("I left out") and reply.all("preview") == []
    assert cart_of(client, user)["items"] == []


def test_a_closed_restaurant_blocks_it_and_a_new_price_is_said(client, model, change):
    user = new_user(client)
    order(client, model, user)
    change(Dish, DISH_A1["id"], "price", DISH_A1["price"] + 25)
    reply = chat(client, user, "my usual")
    assert f"Today it is ₹{DISH_A1['price'] + 25}" in reply.all("text")[0]["text"]
    client.delete("/api/cart", headers=user)
    change(Restaurant, DISH_A1["restaurant_id"], "is_open", False)
    assert chat(client, user, "my usual").all("preview") == []


def test_a_cart_with_food_is_never_touched(client, model):
    user = new_user(client)
    order(client, model, user, DISH_A1)
    previewed(client, model, user, DISH_A2)
    model.script = []
    chat(client, user, "my usual")
    assert [i["dish_id"] for i in cart_of(client, user)["items"]] == [DISH_A2["id"]]


def test_no_history_and_other_users_history(client, model):
    order(client, model, new_user(client))
    stranger = new_user(client)
    assert "not ordered anything yet" in chat(client, stranger, "my usual").all("text")[0]["text"]
    assert cart_of(client, stranger)["items"] == []


def test_cancelled_orders_do_not_count(client, model):
    user = new_user(client)
    placed = order(client, model, user)
    client.post(f"/api/orders/{placed['id']}/cancel", headers=user)
    assert "not ordered anything yet" in chat(client, user, "my usual").all("text")[0]["text"]


def test_usual_with_a_change_goes_to_the_model_with_the_dish(client, model):
    user = new_user(client)
    order(client, model, user)
    model.script = [text("Which one?")]
    chat(client, user, "my usual but less spicy")
    assert DISH_A1["id"] in model.requests[-1]["messages"][0]["content"]
