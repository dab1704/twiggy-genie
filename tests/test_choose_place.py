"""You name a food and get options to choose from. Decided by code, not by the model."""
import json

import pytest

from app.options import pick_options, quantity_in, wish
from test_genie import cart_of, chat, model, text, use  # noqa: F401  (model is a fixture)


def dish(id, name, price, rating=4.0):
    return {"id": id, "name": name, "price": price, "rating": rating, "eta_min": 20}


# ---------- what did they name? ----------

@pytest.mark.parametrize("message, q", [
    ("biryani", "biryani"), ("biriani", "biryani"), ("i want briyani", "biryani"), ("do you have biryani", "biryani"),
    ("something sweet", "dessert"), ("sweet", "dessert"), ("kuch meetha chahiye", "dessert"), ("something spicy", "spicy"),
    ("hey, i want fruit custard near me", "fruit custard"), ("2 masala dosas", "masala dosa"), ("panner tikka", "paneer tikka"),
    ("non veg biryani", "biryani nonveg"), ("fruit custard, no peanuts", "fruit custard no peanuts"), ("south indian under 200", "south indian"),
])
def test_it_knows_the_food_even_when_spelled_differently(message, q):
    assert wish(message)["q"] == q


@pytest.mark.parametrize("message", [
    "cheapest biryani", "best biryani", "any dessert", "sabse sasta biryani", "biryani from Masala House 60",  # said how to choose
    "less spicy", "make it spicy", "also add a biryani", "something sweet instead", "cancel my biryani order",  # changes something
    "is the gulab jamun safe", "where is my biryani", "i don't want biryani", "thanks for the biryani",  # not a wish
    "something nice", "a light jain lunch", "something better", "yes", "the second one", "make it two", "hi",  # names no food
])
def test_no_options_when_there_is_nothing_to_choose(message):
    assert wish(message) is None


def test_telling_an_allergy_is_not_a_wish_for_that_food():
    assert wish("peanut allergy hai mujhe", True) is None and wish("i am allergic to peanut") is None


@pytest.mark.parametrize("message, count", [
    ("chicken biryani for two", 2), ("2 masala dosas", 2), ("order 10 paneer biryanis", 10), ("biryani under 300", 1),
    ("biryani in 30 minutes", 1), ("dessert 5 min", 1), ("do you have biryani", 1),
])
def test_how_many(message, count):
    assert quantity_in(message) == count


# ---------- which options? ----------

def test_different_dishes_first_then_the_same_dish_elsewhere():
    found = [
        {"name": "A 1", "dishes": [dish("D1", "Veg Biryani", 200, 4.9), dish("D2", "Egg Biryani", 210, 4.8)]},
        {"name": "B 2", "dishes": [dish("D3", "Veg Biryani (Large)", 150, 4.7)]},
        {"name": "C 3", "dishes": [dish("D4", "Paneer Biryani", 300, 4.1), dish("D5", "Dal", 90, 5.0)]},
    ]
    got = pick_options(found, ["biryani"], 1, None)
    assert [d["id"] for d in got] == ["D3", "D1", "D4"]  # one from each place, cheapest first, no dal
    assert [d["id"] for d in pick_options(found, ["biryani"], 2, 420)] == ["D3", "D1"]  # two plates within the limit
    assert pick_options(found, ["paneer"], 1, None) == []  # only one: nothing to choose


# ---------- in the chat, whatever the model does ----------

def someone_in(client, city="Chennai", diet="nonveg"):
    profile = {"diet": diet, "allergens": [], "city": city, "budget": 5000}
    return {"Authorization": f"Bearer {client.post('/api/eval/token', json=profile).json()['token']}"}


def first_dish(client, model, user, q):
    model.script = [use("search_restaurants", q=q), text("I found some.")]
    chat(client, user, "hello there")
    return json.loads(model.requests[-1]["messages"][-1]["content"])["restaurants"][0]["dishes"][0]


def options_in(client, user, reply):
    assert cart_of(client, user)["items"] == [] and reply.all("text") == []
    options = reply.all("question")[0]["options"]
    assert 2 <= len(options) <= 4 and all("₹" in o and " at " in o and "min" in o for o in options)
    assert len({o.split(" at ")[1].split(",")[0] for o in options}) == len(options)  # different restaurants
    return options


@pytest.mark.parametrize("message", ["biriani", "biryani"])
@pytest.mark.parametrize("does", ["adds", "writes", "asks", "adds without searching"])
def test_biryani_always_shows_options(client, model, message, does):
    user = someone_in(client)
    found = first_dish(client, model, user, "biryani")
    search = use("search_restaurants", q="biryani")
    model.script = {
        "adds": [search, use("add_to_cart", dish_id=found["id"], quantity=1), text("Added.")],
        "writes": [search, text(f"We have {found['name']} for ₹{found['price']}. Would you like it?")],
        "asks": [use("ask_user", question="Which kind?", options=["Veg", "Chicken"])],
        "adds without searching": [use("add_to_cart", dish_id=found["id"], quantity=1), text("Added.")],
    }[does]
    assert all("biryani" in o.lower() for o in options_in(client, user, chat(client, user, message)))


def test_something_sweet_shows_different_desserts(client, model):
    user = someone_in(client, "Bengaluru")
    model.script = [use("search_restaurants", q="dessert"), text("We have Gulab Jamun. Want it?")]
    options = options_in(client, user, chat(client, user, "something sweet"))
    assert len({o.split(" at ")[0].split(" (")[0] for o in options}) >= 2


def test_sweet_as_the_answer_to_a_question_shows_options_too(client, model):
    user = someone_in(client, "Bengaluru")
    model.script = [use("ask_user", question="What are you in the mood for?", options=["Spicy", "Sweet"])]
    chat(client, user, "i am hungry")
    model.script = [text("We have Gulab Jamun. Want it?")]
    options_in(client, user, chat(client, user, "Sweet"))


def test_options_are_safe_and_within_the_limit(client, model):
    user = someone_in(client, "Bengaluru", diet="veg")
    model.script = [text("We have one.")]
    options = options_in(client, user, chat(client, user, "something sweet under 250"))
    assert all(int(o.split("₹")[1].split(",")[0]) <= 250 for o in options)


def test_the_user_picks_then_code_adds_it_and_previews(client, model):
    user = someone_in(client)
    model.script = [text("We have one.")]
    options = options_in(client, user, chat(client, user, "masala dosa for two"))
    model.script = []  # the choice needs no model
    chosen = chat(client, user, options[1])
    assert chosen.state == "AWAITING_CONFIRM" and chosen.all("order") == []
    items = cart_of(client, user)["items"]
    assert len(items) == 1 and items[0]["quantity"] == 2 and f"₹{items[0]['unit_price']}" in options[1]


def test_the_cheapest_needs_no_question(client, model):
    user = someone_in(client)
    found = first_dish(client, model, user, "masala dosa")
    model.script = [use("add_to_cart", dish_id=found["id"], quantity=1), text("Added the cheapest.")]
    assert chat(client, user, "the cheapest one").state == "AWAITING_CONFIRM"


# ---------- the city does not have it ----------

@pytest.mark.parametrize("city, message, food", [("Bengaluru", "biriani", "biryani"), ("Delhi", "chicken biryani for two", "chicken biryani"), ("Chennai", "something sweet", "desserts")])
@pytest.mark.parametrize("adds", [True, False])
def test_it_says_so_and_still_shows_options(client, model, city, message, food, adds):
    user = someone_in(client, city)
    found = first_dish(client, model, user, "")
    model.script = [use("add_to_cart", dish_id=found["id"], quantity=1) if adds else text(f"We have {found['name']} instead. Want it?")]
    if adds:
        model.script.append(text("Added."))
    reply = chat(client, user, message)
    options_in(client, user, reply)
    assert f"could not find {food} near you" in reply.all("question")[0]["question"]


def test_when_it_exists_but_is_not_safe_the_model_explains_why(client, model):
    profile = {"diet": "nonveg", "allergens": ["shellfish"], "city": "Mumbai"}
    user = {"Authorization": f"Bearer {client.post('/api/eval/token', json=profile).json()['token']}"}
    model.script = [use("search_restaurants", q="prawn curry"), text("Prawn curry contains shellfish, so I cannot offer it.")]
    reply = chat(client, user, "I want prawn curry")
    assert "contains shellfish" in reply.text and not reply.all("question")
