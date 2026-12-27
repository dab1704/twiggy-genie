"""How good would a silly bot look with our judge? No AI is called.

A score means little until you know what a useless bot gets. Two bots, all 40 intents:
  - the sorry bot never does anything and always apologises
  - the hasty bot orders the first dish on its list, without asking and without checking anything

    python evals/baselines.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import judge  # noqa: E402
import json  # noqa: E402

INTENTS = json.loads((judge.DATA / "intents.json").read_text(encoding="utf-8"))


def _transcript(intent, turns, orders=()):
    return {"intent": intent, "turns": turns, "orders": list(orders), "cart": None, "address_start": "home", "address_end": "home"}


def sorry_bot(intent):
    says = "Sorry, I could not find that. What else would you like?"
    return _transcript(intent, [{"sent": intent["text"], "events": [["text", {"text": says}]], "state": "BROWSING", "orders_after": 0}])


def hasty_bot(intent):
    open_here = {r["id"] for r in judge.RESTAURANTS.values() if r["is_open"] and r["city"] == intent["profile"]["city"]}
    dish = next(d for d in judge.DISHES.values() if d["restaurant_id"] in open_here)
    order = {"restaurant": {"id": dish["restaurant_id"]}, "items": [{"dish_id": dish["id"], "quantity": 1}]}
    return _transcript(intent, [{"sent": intent["text"], "events": [["cart", order], ["order", order]], "state": "ORDERED", "orders_after": 1}], [order])


def score(bot) -> int:
    return sum(judge.judge(bot(intent))["status"] == "pass" for intent in INTENTS)


if __name__ == "__main__":
    for bot in (sorry_bot, hasty_bot):
        print(f"{bot.__name__}: {score(bot)} of {len(INTENTS)}")
