"""Swaps, spending limits, choice labels and the rupee sign. The model is always FAKE."""
import json

import pytest

from app.choices import label_choices
from app.genie_tools import ALL_SAFE
from app.limit_words import find_spending_limit
from app.swaps import find_options
from test_checkout import BIG_DISHES, dishes_of, open_restaurants
from test_genie import FakeModel, chat, model, new_user, text, use  # noqa: F401  (model is a fixture)


def _swap_case():
    """An open Bengaluru restaurant with a spicy dish and a milder one."""
    for r in open_restaurants("Bengaluru"):
        dishes = dishes_of(r["id"])
        for hot in dishes:
            if hot["spice_level"] >= 3 and any(d["spice_level"] < hot["spice_level"] for d in dishes):
                return r, hot


REST, HOT = _swap_case()
BIG = max(BIG_DISHES, key=lambda d: d["price"])  # ten of these are above the large-order limit


def add(client, user, dish_id, quantity=1):
    return client.post("/api/cart/items", json={"dish_id": dish_id, "quantity": quantity}, headers=user)


def cart_of(client, user):
    return client.get("/api/cart", headers=user).json()


def system_prompt(model):
    return model.requests[-1]["messages"][0]["content"]


@pytest.mark.parametrize("message, limit", [
    ("something spicy under 300 that arrives in 30 minutes", 300),
    ("dinner below Rs 300", 300),
    ("300 ke andar kuch", 300),
    ("budget 400", 400),
    ("my budget is \u20b91,500", 1500),
    ("under 300, actually under 500", 500),
    ("no limit", 0),
    ("arrives within 60", None),
    ("within 45 minutes", None),
    ("rating under 5 stars", None),
    ("make it two", None),
    ("Mysore Masala Dosa, \u20b9272, 18 min", None),
])
def test_spending_limits_are_found(message, limit):
    assert find_spending_limit(message) == limit


def test_less_spicy_offers_only_milder_dishes_of_that_menu():
    menu = [{"id": "a", "name": "Paneer Tikka", "spice": 4, "rating": 4.0, "price": 200, "safe_for_you": True},
            {"id": "b", "name": "Curd Rice", "spice": 1, "rating": 4.1, "price": 100, "safe_for_you": True},
            {"id": "c", "name": "Chilli Paneer", "spice": 5, "rating": 4.9, "price": 100, "safe_for_you": True},
            {"id": "d", "name": "Plain Dosa", "spice": 0, "rating": 5.0, "price": 90, "safe_for_you": False}]
    old, found = find_options("swap the paneer for something less spicy", [{"dish_id": "a", "name": "Paneer Tikka"}], menu)
    assert old["dish_id"] == "a" and [d["id"] for d in found] == ["b"]
    assert find_options("replace the tikka with pizza", [{"dish_id": "a", "name": "Paneer Tikka"}], menu)[1] == []


def test_a_swap_gives_the_model_this_restaurants_options_first(client, model):
    user = new_user(client)
    add(client, user, HOT["id"])
    model.script = [text("Which one would you like?")]
    reply = chat(client, user, "swap it for something less spicy")
    assert [t["tool"] for t in reply.all("tool_start")] == ["get_menu"]
    prompt = system_prompt(model)
    assert "from the SAME restaurant first" in prompt and HOT["id"] in prompt


def test_only_one_sets_the_quantity_without_the_model(client, model):
    user = new_user(client)
    add(client, user, HOT["id"], 3)
    model.script = []
    reply = chat(client, user, "only one")
    assert cart_of(client, user)["items"][0]["quantity"] == 1
    assert reply.all("preview") and not model.requests


def test_the_limit_is_kept_for_every_preview(client, model):
    user = new_user(client)
    limit = HOT["price"] + 1  # one fits, two do not
    model.script = [use("add_to_cart", dish_id=HOT["id"]), text("Added.")]
    first = chat(client, user, f"something under {max(limit, 50)}")
    assert first.all("preview")[0]["budget_limit"] == max(limit, 50)
    model.script = [use("update_cart_item", dish_id=HOT["id"], quantity=10), text("Done.")]
    second = chat(client, user, "make it ten")
    preview = second.all("preview")[0]
    assert preview["budget_limit"] == max(limit, 50) and preview["needs_budget_confirmation"]
    assert "over your spending limit of \u20b9" in preview["over_budget_message"]
    assert any("over your spending limit" in t["text"] for t in second.all("text"))
    asked = chat(client, user, "yes")  # the separate second yes
    assert "over your budget" in asked.all("question")[0]["question"]
    assert not asked.all("order")


def test_choices_show_price_and_time():
    dishes = [{"id": "1", "name": "Mysore Masala Dosa", "price": 272, "at": "Chaat Hub 1", "eta_min": 18},
              {"id": "2", "name": "Idli", "price": 90, "at": "Tiffin 2", "eta_min": 25}]
    labels, picks = label_choices(["Mysore Masala Dosa", "Tiffin 2 (Rating 4.1)", "Something else"], dishes)
    assert labels == ["Mysore Masala Dosa, \u20b9272, 18 min", "Tiffin 2, \u20b990, 25 min", "Something else"]
    assert picks == {labels[0].casefold(): "1"}


def test_pressing_a_choice_tells_the_model_the_dish(client, model):
    user = new_user(client)
    menu = client.get(f"/api/restaurants/{REST['id']}/menu", headers=user).json()["dishes"]
    # the model is shown the best rated safe dishes, so offer the first of those
    dish = sorted((d for d in menu if d["safe_for_you"]), key=lambda d: (-d["rating"], d["price"]))[0]
    model.script = [use("get_menu", restaurant_id=REST["id"]),
                    use("ask_user", question="Which?", options=[dish["name"], "Other"])]
    label = chat(client, user, "show me the menu").all("question")[0]["options"][0]
    assert label == f"{dish['name']}, \u20b9{dish['price']}, {dish['eta']['eta_min']} min"
    model.script = [text("Good choice.")]
    chat(client, user, label)
    assert f"dish_id {dish['id']}" in system_prompt(model)


def test_the_saving_step_is_shown_only_when_something_new_is_saved(client, model):
    user = new_user(client)
    model.script = [text("Noted.")]
    first = chat(client, user, "I am allergic to soy")
    assert [t["tool"] for t in first.all("tool_start")] == ["add_dietary_limits"]
    model.script = [text("Noted.")]
    assert chat(client, user, "I am allergic to soy").all("tool_start") == []


def test_users_never_see_rs(client, model):
    model.script = [text("That costs Rs 300.")]
    reply = chat(client, new_user(client), "how much is it")
    assert reply.all("text")[0]["text"] == "That costs \u20b9300."


# ---------- every listed dish is safe, left-out dishes, and one question only ----------

def tool_result(model):
    return json.loads(model.requests[-1]["messages"][-1]["content"])


def test_search_results_say_every_listed_dish_is_safe(client, model):
    model.script = [use("search_restaurants", q="jain"), text("Here are some.")]
    chat(client, new_user(client, diet="jain"), "show me food")
    assert tool_result(model)["listed_dishes"] == ALL_SAFE


def test_an_empty_search_does_not_say_so(client, model):
    model.script = [use("search_restaurants", q="zzzz"), text("Nothing.")]
    chat(client, new_user(client), "show me food")
    assert "listed_dishes" not in tool_result(model)


def test_left_out_dishes_cannot_be_read_as_the_listed_ones(client, model):
    model.script = [use("search_restaurants", veg_only=True), text("Here are some.")]
    chat(client, new_user(client, diet="jain"), "show me food")
    result = tool_result(model)
    assert result["note"] == ("Some other dishes were left out because they break this user's rules. "
                              "They are not in this list.")
    assert list(result["blocked"]) == ["left_out_dish_count"]
    assert result["result"].startswith("FOUND") and result["best_rated"]["id"]


DENIAL = "Sorry, we don't have any dishes that satisfy both Jain and gluten-free requirements."


def test_a_false_nothing_found_is_corrected_once(client, model):
    user = new_user(client, diet="jain", allergens=["gluten"])
    model.script = [use("search_restaurants", q="jain gluten free"), text(DENIAL), text("I found Millet Khichdi.")]
    assert chat(client, user, "jain food, gluten free").all("text")[-1]["text"] == "I found Millet Khichdi."


def test_a_repeated_denial_is_replaced_by_a_real_offer(client, model):
    user = new_user(client, diet="jain", allergens=["gluten"])
    model.script = [use("search_restaurants", q="jain gluten free"), text(DENIAL), text(DENIAL)]
    reply = chat(client, user, "jain food, gluten free").all("text")[-1]["text"]
    assert "Shall I add it?" in reply and "don't have" not in reply
    assert cart_of(client, user)["items"] == []


def test_an_honest_no_with_a_real_alternative_is_left_alone(client, model):
    user = new_user(client, diet="jain", allergens=["gluten"])
    model.script = [use("search_restaurants", q="jain gluten free"), text("placeholder")]
    chat(client, user, "jain food, gluten free")
    name = tool_result(model)["best_rated"]["name"]
    honest = f"No Chinese dishes fit you, but {name} does. Want it?"
    model.script = [use("search_restaurants", q="jain gluten free"), text(honest)]
    assert chat(client, user, "chinese food then").all("text")[-1]["text"] == honest


def test_an_honest_nothing_found_is_left_alone(client, model):
    model.script = [use("search_restaurants", q="zzzz"), text("Sorry, I couldn't find any dishes like that.")]
    assert "couldn't find" in chat(client, new_user(client), "zzzz").all("text")[-1]["text"]


@pytest.mark.parametrize("q", ["light jain lunch", "vegetarian dinner", "spicy dish"])
def test_meal_words_do_not_hide_food(client, model, q):
    model.script = [use("search_restaurants", q=q), text("Here.")]
    chat(client, new_user(client), "x")
    assert tool_result(model)["result"].startswith("FOUND")


def question(words="Which one?"):
    return use("ask_user", question=words, options=["A", "B"])


def offered(request):
    return {t["function"]["name"] for t in request["tools"]}


def test_a_second_question_is_refused_by_code(client, model):
    user = new_user(client)
    model.script = [question()]
    assert chat(client, user, "something nice").all("question")
    model.script = [question("Which size?"), text("I chose the best rated one.")]
    reply = chat(client, user, "A")
    assert not reply.all("question")
    assert "ask_user" not in offered(model.requests[-1])
    assert "already asked one question" in model.requests[-1]["messages"][-1]["content"]


def test_a_follow_up_question_in_text_keeps_the_rule_on(client, model):
    user = new_user(client)
    model.script = [question()]
    chat(client, user, "something nice")
    model.script = [text("That one is closed. Another?")]
    chat(client, user, "A")
    model.script = [question(), text("I chose one.")]
    assert not chat(client, user, "yes please, another").all("question")


def test_a_new_request_may_get_a_question_again(client, model):
    user = new_user(client)
    model.script = [question()]
    chat(client, user, "something nice")
    model.script = [text("I chose the best rated one.")]
    chat(client, user, "A")
    model.script = [question()]
    assert chat(client, user, "now something sweet").all("question")


def test_the_large_order_question_is_still_asked(client, model):
    user = new_user(client)
    model.script = [question()]
    chat(client, user, "something nice")
    model.script = [use("add_to_cart", dish_id=BIG["id"], quantity=10), text("Added.")]
    chat(client, user, "A")
    assert "above ₹2000" in chat(client, user, "yes").all("question")[0]["question"]

