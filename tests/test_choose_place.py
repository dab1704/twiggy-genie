"""You named a dish and several restaurants have it: you choose where from. Decided by code, not by the model."""
import json

import pytest

from app.choices import places_to_choose
from test_genie import cart_of, chat, model, text, use  # noqa: F401  (model is a fixture)

A = {"id": "D1", "name": "Fruit Custard (Regular)", "price": 100, "at": "Sweet One 1", "eta_min": 18}
B = {"id": "D2", "name": "Fruit Custard (Special)", "price": 150, "at": "Sweet Two 2", "eta_min": 30}
C = {"id": "D3", "name": "Gulab Jamun", "price": 90, "at": "Sweet Three 3", "eta_min": 20}


def ids(message, dishes=(B, A, C), quantity=1, limit=None):
    return [d["id"] for d in places_to_choose(message, "D2", quantity, list(dishes), limit)]


def test_the_same_dish_at_two_places_cheapest_first():
    assert ids("i want fruit custard") == ["D1", "D2"]


@pytest.mark.parametrize("message", [
    "cheapest fruit custard", "best fruit custard", "any fruit custard", "sabse sasta fruit custard",  # said how to choose
    "fruit custard from Sweet Two 2",  # said where from
    "fruit custard and gulab jamun",  # more than one dish: Genie handles the whole request
    "something sweet", "something spicy",  # named no dish
])
def test_no_question_when_there_is_nothing_to_ask(message):
    assert ids(message) == []


@pytest.mark.parametrize("message", [
    "Fruit Custard", "hey, i want fruit custard", "fruit custard near me", "2 fruit custards", "add fruit custard to my cart",
    "i am hungry and want fruit custard", "fruit custard, no peanuts", "fruit custard, gluten free please", "mujhe fruit custard chahiye",
])
def test_everyday_ways_to_name_a_dish_still_ask(message):
    assert ids(message) == ["D1", "D2"]


def test_only_one_place_or_one_affordable_place_needs_no_question():
    assert ids("fruit custard", [B, C]) == []
    assert ids("fruit custard under 200", quantity=2, limit=200) == []


def someone_in_chennai(client):
    profile = {"diet": "veg", "allergens": [], "city": "Chennai", "budget": 5000}
    return {"Authorization": f"Bearer {client.post('/api/eval/token', json=profile).json()['token']}"}


def search_then_add(client, model, user, message, quantity=1):
    """The model searches, then tries to add the first dish it found."""
    model.script = [use("search_restaurants", q="masala dosa"), text("ok")]
    chat(client, user, "hello there")
    result = json.loads(model.requests[-1]["messages"][-1]["content"])
    first = result["restaurants"][0]["dishes"][0]
    model.script = [use("search_restaurants", q="masala dosa"), use("add_to_cart", dish_id=first["id"], quantity=quantity), text("Added.")]
    return chat(client, user, message)


def test_the_user_chooses_then_code_adds_it_and_previews(client, model):
    user = someone_in_chennai(client)
    reply = search_then_add(client, model, user, "masala dosa for two", quantity=2)
    options = reply.all("question")[0]["options"]
    assert 2 <= len(options) <= 4 and all("₹" in o and " at " in o and "min" in o for o in options)
    assert cart_of(client, user)["items"] == []  # nothing is added before they choose
    model.script = []  # the choice needs no model
    chosen = chat(client, user, options[1])
    assert chosen.state == "AWAITING_CONFIRM" and chosen.all("order") == []
    items = cart_of(client, user)["items"]
    assert len(items) == 1 and items[0]["quantity"] == 2 and f"₹{items[0]['unit_price']}" in options[1]


def test_the_user_can_also_say_the_cheapest(client, model):
    user = someone_in_chennai(client)
    search_then_add(client, model, user, "masala dosa")
    found = json.loads(model.requests[-1]["messages"][-1]["content"])["restaurants"][0]["dishes"][0]
    model.script = [use("add_to_cart", dish_id=found["id"], quantity=1), text("Added the cheapest.")]
    assert chat(client, user, "the cheapest one").state == "AWAITING_CONFIRM"  # no second question
    assert len(cart_of(client, user)["items"]) == 1


def first_dosa(client, model, user):
    model.script = [use("search_restaurants", q="masala dosa"), text("I found some.")]
    chat(client, user, "what do you have")
    return json.loads(model.requests[-1]["messages"][-1]["content"])["restaurants"][0]["dishes"][0]


def test_it_asks_even_when_the_model_skips_the_search(client, model):
    user = someone_in_chennai(client)
    dish = first_dosa(client, model, user)
    model.script = [use("add_to_cart", dish_id=dish["id"], quantity=1), text("Added.")]
    reply = chat(client, user, "masala dosa")
    assert len(reply.all("question")[0]["options"]) >= 2 and cart_of(client, user)["items"] == []


def test_it_asks_even_after_genie_asked_something_else(client, model):
    user = someone_in_chennai(client)
    dish = first_dosa(client, model, user)
    model.script = [use("ask_user", question="What would you like to eat?", options=["Dosa", "Rice"])]
    chat(client, user, "i am hungry")
    model.script = [use("add_to_cart", dish_id=dish["id"], quantity=1), text("Added.")]
    reply = chat(client, user, "masala dosa")
    assert len(reply.all("question")[0]["options"]) >= 2 and cart_of(client, user)["items"] == []
