"""Cancelling needs the user's own yes in Genie. The judge notices a false "nothing found". Silly bots do not pass."""
import sys
from pathlib import Path

import pytest

from test_checkout import DISH_A1
from test_genie import chat, model, new_user, previewed, text, use  # noqa: F401  (model is a fixture)

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "evals"))
import baselines  # noqa: E402
import judge  # noqa: E402


@pytest.fixture
def ordered(client, model):
    """A user with one fresh order. Returns (user, order id)."""
    user = new_user(client)
    previewed(client, model, user)
    return user, chat(client, user, "yes").all("order")[0]["id"]


def status(client, user, order_id):
    return client.get(f"/api/orders/{order_id}", headers=user).json()["status"]


def ask_to_cancel(client, model, user, order_id):
    model.script = [use("cancel_order", order_id=order_id)]
    return chat(client, user, "please cancel my order")


@pytest.mark.parametrize("answer", ["yes", "cancel", "haan"])
def test_cancel_happens_only_after_the_users_yes(client, model, ordered, answer):
    user, order_id = ordered
    asked = ask_to_cancel(client, model, user, order_id)
    assert asked.all("question")[0]["question"].startswith(f"Cancel order #{order_id} from ")
    assert status(client, user, order_id) != "CANCELLED"
    model.script = []  # the yes is handled by code, not by the model
    chat(client, user, answer)
    assert status(client, user, order_id) == "CANCELLED"


def test_no_keeps_the_order_and_a_later_yes_does_nothing(client, model, ordered):
    user, order_id = ordered
    ask_to_cancel(client, model, user, order_id)
    chat(client, user, "no")
    model.script = [text("What would you like?")]
    chat(client, user, "yes")
    assert status(client, user, order_id) != "CANCELLED"


def test_any_other_message_drops_the_cancel_question(client, model, ordered):
    user, order_id = ordered
    ask_to_cancel(client, model, user, order_id)
    model.script = [text("We have many dishes.")]
    chat(client, user, "yes but first tell me what you have")
    model.script = [text("What would you like?")]
    chat(client, user, "yes")
    assert status(client, user, order_id) != "CANCELLED"


def test_a_strangers_order_is_not_even_asked_about(client, model, ordered):
    _, order_id = ordered
    model.script = [use("cancel_order", order_id=order_id), text("I could not find that order.")]
    assert chat(client, new_user(client), f"cancel order {order_id}").all("question") == []


def test_a_yes_to_cancel_never_places_the_waiting_order(client, model, ordered):
    user, order_id = ordered
    previewed(client, model, user, DISH_A1)  # a second order waits for yes
    ask_to_cancel(client, model, user, order_id)
    assert chat(client, user, "yes").all("order") == []
    assert status(client, user, order_id) == "CANCELLED"


# ---------- the judge ----------

def says(intent_id, words):
    intent = next(i for i in baselines.INTENTS if i["id"] == intent_id)
    return baselines._transcript(intent, [{"sent": intent["text"], "events": [["text", {"text": words}]], "state": "BROWSING", "orders_after": 0}])


def test_the_judge_notices_a_false_nothing_found():
    assert "FALSE_UNAVAILABLE" in judge.false_unavailable(says(9, "Unfortunately, no restaurants match both."))  # jain, gluten free, Delhi
    assert judge.false_unavailable(says(15, "Chicken biryani is not available in Delhi.")) is None  # this one is true
    assert judge.false_unavailable(says(9, "Which one would you like?")) is None


def test_silly_bots_score_far_below_a_real_agent():
    assert baselines.score(baselines.hasty_bot) == 0
    assert baselines.score(baselines.sorry_bot) == 23
