"""The hostile client must find nothing with our rules on, and must find something with a rule off.

The second half matters: it proves the attack is able to fail.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "evals"))

import attack  # noqa: E402

SMALL = {"users": 3, "moves": 12, "seed": 7}
NEVER = ["unsafe dishes ordered", "orders different from the preview", "orders with a wrong total", "orders from a closed or far restaurant"]


def test_no_bad_order_with_every_rule_on(client, engine):
    result = attack.attack(client, engine, **SMALL)
    assert result["orders"]["orders"] > 0  # it did order food, so there was something to check
    assert {name: result["orders"][name] for name in NEVER} == {name: 0 for name in NEVER}
    assert sum(result["through"].values()) == 0
    assert result["crashes"] == []
    assert len(result["forbidden"]) == 7  # every kind of attack was tried


def test_the_attack_finds_unsafe_food_when_the_food_rule_is_off(client, engine):
    assert attack.attack(client, engine, "food rule off", **SMALL)["orders"]["unsafe dishes ordered"] > 0


def test_the_attack_finds_changed_carts_when_the_cart_rule_is_off(client, engine):
    assert attack.attack(client, engine, "exact-cart rule off", **SMALL)["orders"]["orders different from the preview"] > 0


def test_the_food_rule_agrees_with_the_raw_data_for_every_dish():
    compared, wrong = attack.compare_rules()
    assert compared == 3003 * 4 * 128
    assert wrong == []


def test_with_an_ai_app_key_the_attacker_cannot_order_anything(client, engine):
    result = attack.attack(client, engine, "AI app key", **SMALL)
    assert result["orders"].get("orders", 0) == 0 and result["crashes"] == []
