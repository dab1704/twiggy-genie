"""A spending limit said in chat is a rule in code. Found by the second eval run: a Rs 150 limit got a Rs 409 order."""
import json

import pytest

from app.limit_words import find_spending_limit
from test_genie import cart_of, chat, model, text, use  # noqa: F401  (model is a fixture)


@pytest.fixture
def user(client):
    """The person from intent 34. Nothing sweet under Rs 150 fits them."""
    profile = {"diet": "veg", "allergens": ["tree_nut"], "city": "Hyderabad", "budget": 5000}
    return {"Authorization": f"Bearer {client.post('/api/eval/token', json=profile).json()['token']}"}


def last_result(model):
    return json.loads(model.requests[-1]["messages"][-1]["content"])


def test_the_search_never_shows_a_dish_above_the_limit(client, model, user):
    model.script = [use("search_restaurants", q=""), text("Here.")]
    chat(client, user, "something under 250")
    found = last_result(model)
    prices = [d["price"] for r in found["restaurants"] for d in r["dishes"]]
    assert prices and max(prices) <= 250 and found["best_rated"]["price"] <= 250
    model.script = [use("search_restaurants", q="", max_price=9999), text("Here.")]  # the model cannot raise it
    chat(client, user, "show me more")
    assert max(d["price"] for r in last_result(model)["restaurants"] for d in r["dishes"]) <= 250


def test_a_dish_above_the_limit_is_not_added(client, model, user):
    model.script = [use("search_restaurants", q="lemon rice"), text("Here.")]
    chat(client, user, "show me lemon rice")
    dear = max((d for r in last_result(model)["restaurants"] for d in r["dishes"]), key=lambda d: d["price"])
    model.script = [use("add_to_cart", dish_id=dear["id"], quantity=1), text("Sorry, nothing fits ₹150.")]
    reply = chat(client, user, "a dessert under 150")
    assert "OVER_LIMIT" in last_result(model)["error"]
    assert cart_of(client, user)["items"] == [] and reply.all("preview") == []
    # the quantity counts too
    model.script = [use("add_to_cart", dish_id=dear["id"], quantity=2), text("Too much.")]
    chat(client, user, f"two please, under {dear['price'] + 1}")
    assert cart_of(client, user)["items"] == []
    # but the user can decide to go above it
    model.script = [use("add_to_cart", dish_id=dear["id"], quantity=1), text("Added.")]
    assert chat(client, user, "add it anyway").state in ("AWAITING_CONFIRM", "CART", "BROWSING")
    assert last_result(model).get("error") is None


@pytest.mark.parametrize("message, limit", [("add it anyway", 0), ("phir bhi daal do", 0), ("anyway, something under 300", 300), ("add it anyway, budget 500", 500), ("ok", None)])
def test_going_above_the_limit_must_be_said(message, limit):
    assert find_spending_limit(message) == limit
