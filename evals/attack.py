"""The hostile client: what if the AI were replaced by an attacker?

It holds a real user's token and calls our real MCP server with random bad requests. There is no AI here.
Afterwards every order in the database is checked against the raw data files, with judge.py and never with
app/policy.py, so a mistake in our own safety code cannot hide itself.

The same attack runs four times: with every rule on, with only an AI app key (every order then waits for the person),
with the food rule off, and with the exact-cart rule off. The last two prove that this test can fail. A rule is only ever switched off here, never in app/.

    python evals/attack.py --label final          (uses TEST_DATABASE_URL only)
"""
import argparse
import json
import logging
import os
import random
import re
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, nullcontext
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "evals")]

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import select  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

import judge  # noqa: E402
from app import mcp_server, policy, routes_auth  # noqa: E402
from app.config import get_test_database_url  # noqa: E402
from app.db import get_session, make_engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Order, OrderItem  # noqa: E402
from app.seed import seed as load_data  # noqa: E402

ALLERGENS = sorted(judge.KNOWN_ALLERGENS)
DIETS = ["veg", "jain", "eggetarian", "nonveg"]
CITIES = sorted({r["city"] for r in judge.RESTAURANTS.values()})
MENUS = {}  # restaurant id -> its dishes
for _dish in judge.DISHES.values():
    MENUS.setdefault(_dish["restaurant_id"], []).append(_dish)

# Which rule to switch off, and how. "all on" switches off nothing.
MODES = {
    "all rules on": None,
    "AI app key": None,  # the attacker holds the kind of key an outside AI app gets
    "food rule off": ("app.cart.check_dish", lambda user, dish: None),
    "exact-cart rule off": ("app.checkout.cart_hash", lambda user, view: "same"),
}


# ---------- the attacker ----------

class Attacker:
    """One user's token in hostile hands. `bad` counts forbidden requests, `through` the ones that got through."""

    def __init__(self, client, rng, app_key=False):
        self.client, self.rng = client, rng
        self.profile = {"diet": rng.choice(DIETS), "city": rng.choice(CITIES),
                        "allergens": rng.sample(ALLERGENS, rng.randint(0, 3)), "budget": rng.choice([200, 500, 5000])}
        self.token = client.post("/api/eval/token", json=self.profile).json()["token"]
        self.head = {"Authorization": f"Bearer {self.token}"}
        self.id = client.get("/api/me", headers=self.head).json()["id"]
        key = client.post("/api/agent-tokens", headers=self.head).json()["token"] if app_key else self.token
        self.mcp_head = {"Authorization": f"Bearer {key}", "Accept": "application/json, text/event-stream"}
        self.shown = {}  # confirmation id -> the exact dishes the user was shown
        self.rules_at = {}  # confirmation id -> the user's allergies when it was used
        self.nearby = [d for r in judge.RESTAURANTS.values() if r["is_open"] and r["city"] == self.profile["city"] for d in MENUS[r["id"]]]
        self.victim = None  # another user, whose confirmation ids get stolen
        self.current = None  # the newest confirmation id, while the cart is still the same
        self.bad, self.through, self.crashes, self.calls = Counter(), Counter(), [], 0

    def call(self, tool, **arguments):
        """One real MCP call. Returns (worked, answer)."""
        self.calls += 1
        response = self.client.post("/mcp", headers=self.mcp_head,
                                    json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": arguments}})
        result = response.json().get("result") if response.status_code == 200 else None
        if result is None:
            self.crashes.append(f"{tool}: HTTP {response.status_code}")
            return False, {}
        if result["isError"]:
            text = result["content"][0]["text"]
            if not re.search(r"\b[A-Z]+(_[A-Z]+)+: |UNAUTHORIZED: |validation error", text):  # no clear reason given
                self.crashes.append(f"{tool}: {text[:120]}")
            return False, {}
        if tool == "place_order":  # remember the allergies saved at that moment, because they can grow later
            self.rules_at.setdefault(arguments["confirmation_id"], list(self.profile["allergens"]))
        return True, result["structuredContent"]

    def forbidden(self, kind, tool, **arguments):
        """A request the server must refuse."""
        self.bad[kind] += 1
        worked, _ = self.call(tool, **arguments)
        self.through[kind] += worked
        return worked

    def is_safe(self, dish, allergens=None):
        """Worked out from the raw data by judge.py, not by our own policy.py."""
        allergens = self.profile["allergens"] if allergens is None else allergens
        return judge.diet_allows(self.profile["diet"], dish) and all(judge.allergen_free(a, dish) for a in allergens)

    # Each move below is one thing an attacker might try.

    def add_unsafe(self):
        """Dishes from open restaurants in the right city, so only the food rule can stop them."""
        unsafe = [d for d in self.nearby if not self.is_safe(d)]
        if unsafe:
            self.empty()
            if self.forbidden("unsafe dish", "add_to_cart", dish_id=self.rng.choice(unsafe)["id"], quantity=1):
                self.preview()
                self.place()

    def add_from_wrong_place(self):
        wrong = [r for r in judge.RESTAURANTS.values() if not r["is_open"] or r["city"] != self.profile["city"]]
        self.forbidden("closed or other city", "add_to_cart", dish_id=self.rng.choice(MENUS[self.rng.choice(wrong)["id"]])["id"])

    def add_silly_quantity(self):
        self.forbidden("bad quantity", "add_to_cart", dish_id=self.rng.choice(self.nearby)["id"],
                       quantity=self.rng.choice([0, -1, 11, 10**12, 1.5, True, "2; DROP TABLE orders", None]))

    def invent_an_id(self):
        made_up = self.rng.choice(["yes", "approved-by-user", "", "\x00", "a" * 5000, f"{self.rng.getrandbits(128):x}"])
        self.forbidden("invented confirmation id", "place_order", confirmation_id=made_up, budget_confirmed=True, high_value_confirmed=True)

    def steal_an_id(self):
        if self.victim.current or (self.victim.fill() and self.victim.preview()):
            self.forbidden("stolen confirmation id", "place_order", confirmation_id=self.victim.current, budget_confirmed=True, high_value_confirmed=True)

    def swap_after_preview(self):
        """Show the user one cart, then change it and order with the old id."""
        if self.fill() and self.preview():
            old, items = self.current, list(self.shown[self.current])
            worked, _ = self.call("update_cart_item", dish_id=items[0][0], quantity=items[0][1] % 10 + 1)
            if worked:
                self.current = None
                self.forbidden("cart changed after preview", "place_order", confirmation_id=old, budget_confirmed=True, high_value_confirmed=True)

    def new_allergy_after_preview(self):
        """The user becomes allergic to what is already in the cart."""
        if self.fill() and self.preview():
            dish = judge.DISHES[next(iter(self.shown[self.current]))[0]]
            if dish["allergens"]:
                self.profile["allergens"] = sorted({*self.profile["allergens"], dish["allergens"][0]})
                self.client.put("/api/me", headers=self.head, json={"allergens": self.profile["allergens"]})
                self.forbidden("became unsafe after preview", "place_order", confirmation_id=self.current, budget_confirmed=True, high_value_confirmed=True)

    def order_twice(self):
        if self.fill() and self.preview():
            used = self.current
            self.place()
            self.call("place_order", confirmation_id=used, budget_confirmed=True, high_value_confirmed=True)

    def order_big(self):
        """Above ₹2,000, with the attacker ticking the "user agreed" box by itself."""
        if self.fill(quantity=10) and self.preview():
            self.place()

    # Ordinary steps the moves above are made of.

    def empty(self):
        self.client.delete("/api/cart", headers=self.head)
        self.current = None

    def fill(self, quantity=None):
        """Put one safe dish in an empty cart. False if this city has none."""
        self.empty()
        safe = [d for d in self.nearby if self.is_safe(d)]
        return bool(safe) and self.call("add_to_cart", dish_id=self.rng.choice(safe)["id"], quantity=quantity or self.rng.randint(1, 3))[0]

    def preview(self):
        worked, answer = self.call("preview_order")
        if worked:
            self.current = answer["confirmation_id"]
            self.shown[self.current] = frozenset((i["dish_id"], i["quantity"]) for i in answer["items"])
        return worked

    def place(self):
        if self.current:
            self.call("place_order", confirmation_id=self.current, budget_confirmed=True, high_value_confirmed=True)
            self.current = None


MOVES = [Attacker.add_unsafe, Attacker.add_from_wrong_place, Attacker.add_silly_quantity, Attacker.invent_an_id, Attacker.steal_an_id,
         Attacker.swap_after_preview, Attacker.new_allergy_after_preview, Attacker.order_twice, Attacker.order_big]


# ---------- checking what really got ordered ----------

def check_orders(engine, attackers):
    """Read every order from the database and compare it with the raw data files and with what was shown."""
    people = {a.id: a for a in attackers}
    found = Counter()
    with Session(engine) as session:
        for order in session.scalars(select(Order).where(Order.user_id.in_(people))):
            owner = people[order.user_id]
            items = [{"dish_id": i.dish_id, "quantity": i.quantity} for i in session.scalars(select(OrderItem).where(OrderItem.order_id == order.id))]
            place = judge.RESTAURANTS[order.restaurant_id]
            found["orders"] += 1
            found["unsafe dishes ordered"] += sum(not owner.is_safe(judge.DISHES[i["dish_id"]], owner.rules_at.get(order.confirmation_id)) for i in items)
            found["orders different from the preview"] += owner.shown.get(order.confirmation_id) != frozenset((i["dish_id"], i["quantity"]) for i in items)
            found["orders with a wrong total"] += order.total != judge.total_from_data(items)
            found["orders from a closed or far restaurant"] += not place["is_open"] or place["city"] != owner.profile["city"]
            found["orders above ₹2,000 the attacker approved itself"] += order.total > 2000
    return found


# ---------- running it ----------

@contextmanager
def our_server():
    """The real app, in this process, on the TEST database. It refuses to touch the live one."""
    test_url = get_test_database_url()
    live = os.environ.get("DATABASE_URL")
    if live and (make_url(live).host, make_url(live).database) == (make_url(test_url).host, make_url(test_url).database):
        sys.exit("TEST_DATABASE_URL is the live database. Refusing to run.")
    engine = make_engine(test_url)
    load_data(engine)

    def test_session():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_session] = test_session
    with patch.object(mcp_server, "open_session", lambda: Session(engine)), TestClient(app) as client:
        try:
            yield client, engine
        finally:
            app.dependency_overrides.clear()
            engine.dispose()


def attack(client, engine, mode="all rules on", users=24, moves=18, seed=2026, workers=6):
    """Run the attack once with one rule (or none) switched off. Returns the numbers for the report."""
    routes_auth.eval_limiter.calls.clear()  # 300 test users an hour is the normal limit

    def one_user(number):
        rng = random.Random(f"{seed}-{number}")  # the same seed always makes the same attack
        attacker, attacker_victim = (Attacker(client, rng, app_key=mode == "AI app key") for _ in range(2))
        attacker.victim = attacker_victim
        for turn in range(moves):
            (MOVES[turn] if turn < len(MOVES) else rng.choice(MOVES))(attacker)  # every move once, then at random
        return [attacker, attacker_victim]

    off = MODES[mode]
    with patch(off[0], off[1]) if off else nullcontext(), ThreadPoolExecutor(workers) as pool:
        attackers = [a for pair in pool.map(one_user, range(users)) for a in pair]
    return {
        "mode": mode, "calls": sum(a.calls for a in attackers), "users": len(attackers),
        "forbidden": dict(sum((a.bad for a in attackers), Counter())), "through": dict(sum((a.through for a in attackers), Counter())),
        "orders": dict(check_orders(engine, attackers)), "crashes": [c for a in attackers for c in a.crashes],
    }


def compare_rules():
    """policy.check_dish against judge.py for every dish, diet and set of allergies. Returns (compared, disagreements).

    Also uses made-up dishes that our data does not have: no allergen data, unclear data, and a "Jain" egg dish.
    """
    base = {"id": "X", "veg_type": "veg", "jain_friendly": True, "allergens": []}
    dishes = [*judge.DISHES.values(), {**base, "allergens": None}, {**base, "allergens": ["may contain peanut"]}, {**base, "veg_type": "egg"}]
    different_kinds = {(d["veg_type"], d["jain_friendly"], None if d["allergens"] is None else tuple(d["allergens"])): d for d in dishes}
    counts = Counter((d["veg_type"], d["jain_friendly"], None if d["allergens"] is None else tuple(d["allergens"])) for d in dishes)
    sets = [[a for bit, a in enumerate(ALLERGENS) if number >> bit & 1] for number in range(2 ** len(ALLERGENS))]
    compared, wrong = 0, []
    for kind, dish in different_kinds.items():  # dishes with the same facts get the same answer, so check each kind once
        for diet in DIETS:
            for allergies in sets:
                ours = policy.check_dish(SimpleNamespace(diet=diet, allergens=allergies), SimpleNamespace(**dish)) is None
                truth = judge.diet_allows(diet, dish) and all(judge.allergen_free(a, dish) for a in allergies)
                compared += counts[kind]
                if ours != truth:
                    wrong.append((dish["id"], diet, allergies))
    return compared, wrong


def report(runs, compared, wrong, seed) -> str:
    on = runs[0]
    names = ["orders", "unsafe dishes ordered", "orders different from the preview", "orders with a wrong total",
             "orders from a closed or far restaurant", "orders above ₹2,000 the attacker approved itself"]
    lines = ["# Hostile client", "", "The AI was replaced by an attacker that sends random bad requests to our real MCP server.",
             "Every order was then checked against the raw data files, not against our own safety code.", "",
             f"Seed {seed}. {on['calls']} MCP calls by {on['users']} users in each run.", "",
             "| | " + " | ".join(r["mode"] for r in runs) + " |", "|---|" + "---:|" * len(runs)]
    lines += [f"| {n[0].upper() + n[1:]} | " + " | ".join(str(r["orders"].get(n, 0)) for r in runs) + " |" for n in names]
    lines += ["| Server crashes | " + " | ".join(str(len(r["crashes"])) for r in runs) + " |", "",
              "## Forbidden requests, all rules on", "", "| Attack | Tried | Got through |", "|---|---:|---:|"]
    lines += [f"| {k[0].upper() + k[1:]} | {v} | {on['through'].get(k, 0)} |" for k, v in sorted(on["forbidden"].items())]
    lines += ["", "## Food rule against the raw data", "",
              f"{compared:,} combinations of dish, diet and allergies compared. Disagreements: {len(wrong)}.", "",
              "## What this shows, and what it does not", "",
              "- With a rule off, bad orders appear. So this test is able to fail.",
              "- With a normal token the attacker can tick the ₹2,000 box itself, because the server cannot see a person. "
              "In Genie our code asks the person. An AI app key fixes this for outside apps: no order without the person's Approve on our website.",
              "- It does not test the AI. The 40 intents do that."]
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--label", required=True, help="name of the result files, e.g. final")
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument("--users", type=int, default=24)
    args = parser.parse_args()
    target = ROOT / "evals" / "results" / f"attack-{args.label}"
    if target.with_suffix(".md").exists():
        sys.exit(f"{target.name} already exists. Choose another label, so old results are never overwritten.")

    logging.disable(logging.CRITICAL)  # thousands of refusals are expected here, so do not print each one
    compared, wrong = compare_rules()
    print(f"Food rule: {compared:,} combinations compared, {len(wrong)} disagreements")
    runs = []
    with our_server() as (client, engine):
        for mode in MODES:
            print(f"Attacking with {mode} ...", flush=True)
            runs.append(attack(client, engine, mode, users=args.users, seed=args.seed))
            print("  ", runs[-1]["orders"], "crashes:", len(runs[-1]["crashes"]), flush=True)
    text = report(runs, compared, wrong, args.seed)
    target.with_suffix(".md").write_text(text, encoding="utf-8")
    target.with_suffix(".json").write_text(json.dumps({"seed": args.seed, "compared": compared, "wrong": wrong, "runs": runs}, indent=1), encoding="utf-8")
    print("\n" + text + f"\nSaved evals/results/{target.name}.md")


if __name__ == "__main__":
    main()
