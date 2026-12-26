"""Allergies and diets stated in chat, and the chat message limit. The model is always FAKE."""
import json

import pytest

from app import routes_chat
from app.limit_words import find_limits
from app.rate_limit import RateLimiter
from test_checkout import DISH_A1, NONVEG_DISH, RISKY_DISH
from test_genie import chat, model, new_user, order_count, previewed, quantities, text, use  # noqa: F401
from test_mcp import call, new_token, ok

ALLERGEN = RISKY_DISH["allergens"][0]


def profile(client, user):
    return client.get("/api/me", headers=user).json()


# ---------- the phrases code understands (no database) ----------

@pytest.mark.parametrize("message, allergens, diet", [
    ("no peanuts, I'm vegetarian", ["peanuts"], "veg"),
    ("something without dairy", ["dairy"], None),
    ("I am allergic to peanuts, milk and gluten", ["peanuts", "milk", "gluten"], None),
    ("I'm allergic to fish", ["fish"], None),
    ("mujhe peanut se allergy hai", ["peanut"], None),
    ("doodh nahi, milk aur cashew se allergy", ["milk", "cashew"], None),
    ("I have a tree nut allergy", ["tree_nut"], None),
    ("no peanuts or dairy please", ["peanuts", "dairy"], None),
    ("no peanuts and paneer tikka please", ["peanuts"], None),
    ("I am jain", [], "jain"),
    ("main vegetarian hoon", [], "veg"),
    ("I’m a pure veg", [], "veg"),
])
def test_clear_phrases(message, allergens, diet):
    assert find_limits(message) == (allergens, diet)


@pytest.mark.parametrize("message", [
    "no onions please", "without garlic", "no", "no thanks", "no, paneer tikka instead", "no butter chicken today",
    "I am not allergic to peanuts", "I have no peanut allergy", "I am not vegetarian", "veg biryani",
    "is there fish here", "no fish today",
])
def test_these_change_nothing(message):
    assert find_limits(message) == ([], None)


# ---------- the MCP tool ----------

def test_the_tool_only_makes_the_profile_stricter(client):
    token = new_token(client, diet="eggetarian", allergens=["peanut"])
    result = ok(client, token, "add_dietary_limits", allergens=["groundnut", "Dairy", "onions"], diet="jain")
    assert result["diet"] == "jain" and result["diet_changed"] is True
    assert result["allergens"] == ["peanut", "dairy"] and result["added_allergens"] == ["dairy"]
    assert result["ignored"] == ["onions"]
    for looser in ("veg", "eggetarian", "nonveg"):
        again = ok(client, token, "add_dietary_limits", diet=looser, allergens=[])
        assert again["diet"] == "jain" and again["diet_changed"] is False and again["allergens"] == ["peanut", "dairy"]


def test_the_tool_refuses_bad_input_and_needs_a_token(client):
    token = new_token(client)
    for bad in ({"diet": "vegan"}, {"allergens": [""]}, {"allergens": ["a\x00"]}, {"allergens": ["x"] * 21}):
        assert call(client, token, "add_dietary_limits", **bad).is_error, bad
    assert client.post("/mcp", json={}).status_code == 401


def test_the_tool_blocks_the_dish_at_once(client):
    token = new_token(client)
    ok(client, token, "add_dietary_limits", allergens=[ALLERGEN])
    assert call(client, token, "add_to_cart", dish_id=RISKY_DISH["id"]).code == "ALLERGEN_CONFLICT"


# ---------- in chat ----------

def test_stated_limits_are_saved_before_the_model_runs(client, model):
    user = new_user(client)
    model.script = [use("add_to_cart", dish_id=RISKY_DISH["id"]), text("I cannot add that one.")]
    reply = chat(client, user, f"no {ALLERGEN}, I'm vegetarian")
    saved = profile(client, user)
    assert saved["diet"] == "veg" and saved["allergens"]
    assert "saved this to your profile" in reply.text
    assert [t["tool"] for t in reply.all("tool_start")][0] == "add_dietary_limits"
    assert quantities(client, user) == {}  # the model tried anyway, and the server refused


def test_the_model_can_save_limits_too_and_the_user_is_told(client, model):
    user = new_user(client)
    model.script = [use("add_dietary_limits", allergens=["sesame"], diet="veg"), text("Noted.")]
    reply = chat(client, user, "sesame makes me very ill and I eat only vegetables")
    assert profile(client, user)["allergens"] == ["sesame"] and "allergy to sesame" in reply.text
    offered = [t["function"]["name"] for t in model.requests[0]["tools"]]
    assert "add_dietary_limits" in offered
    assert "BEFORE searching" in model.requests[0]["messages"][0]["content"]


def test_no_onions_saves_nothing(client, model):
    user = new_user(client)
    model.script = [text("Sure, no onions.")]
    reply = chat(client, user, "no onions please")
    assert profile(client, user)["allergens"] == [] and "saved" not in reply.text


def test_a_new_allergy_while_a_preview_waits_stops_the_order(client, engine, model):
    user = new_user(client)
    previewed(client, model, user, dish=RISKY_DISH)
    model.script = [text("Let me check.")]
    reply = chat(client, user, f"wait, I am allergic to {ALLERGEN}")
    assert reply.state == "CART" and not reply.all("preview") and "Remove that dish" in reply.text
    model.script = [text("Please change your cart.")]
    chat(client, user, "yes")
    assert order_count(engine, client, user) == 0


def test_jain_said_in_hinglish_gets_a_hinglish_note(client, model):
    model.script = [text("Theek hai.")]
    reply = chat(client, new_user(client), "main jain hoon, khana chahiye")
    assert "profile mein save" in reply.text and "jain diet" in reply.text


# ---------- make it five ----------

def test_make_it_five_with_an_empty_cart(client, model):
    reply = chat(client, new_user(client), "make it five")
    question = reply.all("question")[0]["question"]
    assert "5 of" in question and "two" not in question and model.requests == []


# ---------- 60 messages an hour ----------

def test_the_real_chat_limit():
    assert routes_chat.chat_limiter.limit == 60 and routes_chat.chat_limiter.window == 3600


def test_chat_is_limited_per_user(client, model, monkeypatch):
    monkeypatch.setattr(routes_chat, "chat_limiter", RateLimiter(limit=2, window_seconds=3600))
    first, second = new_user(client), new_user(client)
    model.script = [text("One."), text("Two."), text("Other user.")]
    chat(client, first, "hi")
    chat(client, first, "hi")
    refused = client.post("/api/chat", headers=first, json={"message": "hi"})
    assert refused.status_code == 429 and refused.json()["error"]["code"] == "RATE_LIMITED"
    assert chat(client, second, "hi").text == "Other user."
    assert client.delete("/api/chat", headers=first).status_code == 200  # not left busy
