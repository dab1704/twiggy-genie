"""MCP server tests (chunk 6). They call /mcp over HTTP the way an attacker, or any AI client, would.

No AI is involved: each test sends raw JSON-RPC. Expected answers come from the raw data files.
The last test starts a real uvicorn server and uses the official MCP client.
"""
import asyncio
import hashlib
import json
import os
import socket
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
from sqlalchemy.orm import Session

from app.models import Confirmation, Order, Restaurant, Token
from app.rules import looks_like_injection
from test_checkout import (
    BIG_DISHES, DISH_A1, DISH_A2, EXACT_2000, JUST_ABOVE_2000, NONVEG_DISH, REST_A, RISKY_DISH,
    CLOSED_RESTAURANT, DISHES, RESTAURANTS, db_change, dishes_of, orders_of,
)

CITY = "Bengaluru"
HIDDEN = "[hidden: contained instructions]"
ROOT = Path(__file__).resolve().parent.parent
JSON_HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
call_ids = iter(range(1, 10**9))


# ---------- helpers ----------

def new_token(client, diet="nonveg", allergens=(), budget=None, city=CITY):
    body = {"diet": diet, "allergens": list(allergens), "city": city}
    if budget is not None:
        body["budget"] = budget
    return client.post("/api/eval/token", json=body).json()["token"]


def rpc(client, method, params=None, token=None, headers=None):
    """One raw JSON-RPC request to /mcp. Returns the HTTP response."""
    sent = dict(JSON_HEADERS)
    if token is not None:
        sent["Authorization"] = f"Bearer {token}"
    sent.update(headers or {})
    body = {"jsonrpc": "2.0", "id": next(call_ids), "method": method}
    if params is not None:
        body["params"] = params
    return client.post("/mcp", headers=sent, content=json.dumps(body))


class Result:
    """What a tool call gave back."""

    def __init__(self, response):
        assert response.status_code == 200, response.text
        self.raw = response.json()["result"]
        self.is_error = self.raw["isError"]
        self.text = self.raw["content"][0]["text"] if self.raw.get("content") else ""
        self.data = self.raw.get("structuredContent")

    @property
    def code(self):
        """The error code. The SDK writes errors as "Error executing tool NAME: CODE: message"."""
        assert self.is_error, self.text
        return self.message.split(":", 1)[0]

    @property
    def message(self):
        """The error text without the SDK's "Error executing tool NAME: " start."""
        assert self.is_error, self.text
        return self.text.split(": ", 1)[1] if self.text.startswith("Error executing tool") else self.text


def call(client, token, name, **arguments) -> Result:
    return Result(rpc(client, "tools/call", {"name": name, "arguments": arguments}, token))


def ok(client, token, name, **arguments):
    result = call(client, token, name, **arguments)
    assert not result.is_error, result.text
    return result.data


def user_id_of(client, token):
    return client.get("/api/me", headers={"Authorization": f"Bearer {token}"}).json()["id"]


def shown_cart(client, dish, quantity=1, **profile):
    """A new user with one dish in the cart and a preview. Returns (token, preview)."""
    token = new_token(client, **profile)
    ok(client, token, "add_to_cart", dish_id=dish["id"], quantity=quantity)
    return token, ok(client, token, "preview_order")


def fill_big_cart(client, token, quantities):
    for dish, qty in zip(BIG_DISHES, quantities):
        ok(client, token, "add_to_cart", dish_id=dish["id"], quantity=qty)


# ---------- the door: tokens ----------

def test_no_token_is_refused(client):
    response = rpc(client, "tools/list")
    assert response.status_code == 401


def test_bad_tokens_are_refused(client):
    for bad in ["", "not-a-real-token", "a" * 5000, "Bearer", "null"]:
        assert rpc(client, "tools/list", token=bad).status_code == 401, bad
    basic = rpc(client, "tools/list", headers={"Authorization": "Basic dXNlcjpwYXNz"})
    assert basic.status_code == 401


def test_expired_token_is_refused(client, engine):
    raw = new_token(client)
    assert rpc(client, "tools/list", token=raw).status_code == 200
    with Session(engine) as session:
        row = session.query(Token).filter(Token.token_hash == hashlib.sha256(raw.encode()).hexdigest()).one()
        row.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        session.commit()
    assert rpc(client, "tools/list", token=raw).status_code == 401
    assert rpc(client, "tools/call", {"name": "view_cart", "arguments": {}}, raw).status_code == 401


def test_a_token_in_the_url_or_body_does_not_work(client):
    raw = new_token(client)
    response = client.post(f"/mcp?token={raw}&access_token={raw}", headers=JSON_HEADERS,
                           content=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list", "token": raw}))
    assert response.status_code == 401


def test_other_pages_still_give_our_json_404(client):
    response = client.get("/nothing-here")
    assert response.status_code == 404 and response.json()["error"]["code"] == "NOT_FOUND"


# ---------- the tool list ----------

EXPECTED_TOOLS = {"search_restaurants", "get_menu", "add_to_cart", "update_cart_item", "view_cart",
                  "preview_order", "place_order", "track_order", "cancel_order", "add_dietary_limits"}


def test_tool_list_has_every_tool_with_schemas(client):
    tools = {t["name"]: t for t in rpc(client, "tools/list", token=new_token(client)).json()["result"]["tools"]}
    assert set(tools) == EXPECTED_TOOLS
    for name, tool in tools.items():
        assert tool["description"], name
        assert tool["inputSchema"]["type"] == "object", name
        assert tool["outputSchema"]["type"] == "object" and tool["outputSchema"].get("properties"), name  # real fields
        for argument in tool["inputSchema"].get("properties", {}):
            assert "user" not in argument.lower(), (name, argument)  # no tool takes a user id


def test_schemas_say_what_matters(client):
    tools = {t["name"]: t for t in rpc(client, "tools/list", token=new_token(client)).json()["result"]["tools"]}
    place = tools["place_order"]
    assert place["inputSchema"]["required"] == ["confirmation_id"]
    props = place["inputSchema"]["properties"]
    assert props["budget_confirmed"]["type"] == "boolean" and props["high_value_confirmed"]["type"] == "boolean"
    assert "clearly said yes" in place["description"] and "preview" in place["description"]
    assert tools["add_to_cart"]["inputSchema"]["properties"]["quantity"]["type"] == "integer"
    assert tools["track_order"]["inputSchema"]["properties"]["order_id"]["type"] == "integer"
    assert "untrusted" in json.dumps(tools["get_menu"]["outputSchema"]).lower()
    assert "untrusted" in json.dumps(tools["search_restaurants"]["outputSchema"]).lower()
    for tool in tools.values():  # every input has a description
        for name, prop in tool["inputSchema"].get("properties", {}).items():
            assert prop.get("description"), (tool["name"], name)


# ---------- a full order ----------

def test_full_order_flow(client, engine):
    token = new_token(client)
    found = ok(client, token, "search_restaurants", restaurant_name=REST_A["name"])
    assert REST_A["id"] in [r["id"] for r in found["restaurants"]]
    menu = ok(client, token, "get_menu", restaurant_id=REST_A["id"])
    assert menu["delivers_to_you"] is True and DISH_A1["id"] in [d["id"] for d in menu["dishes"]]

    cart = ok(client, token, "add_to_cart", dish_id=DISH_A1["id"], quantity=2)
    assert cart["total"] == DISH_A1["price"] * 2 and cart["restaurant"]["id"] == REST_A["id"]
    cart = ok(client, token, "update_cart_item", dish_id=DISH_A1["id"], quantity=3)
    assert cart["items"][0]["quantity"] == 3 and cart["total"] == DISH_A1["price"] * 3
    assert ok(client, token, "view_cart")["total"] == DISH_A1["price"] * 3

    preview = ok(client, token, "preview_order")
    assert preview["total"] == DISH_A1["price"] * 3 and preview["eta"]["eta_min"] > 0
    assert preview["needs_budget_confirmation"] is False and preview["needs_high_value_confirmation"] is False

    order = ok(client, token, "place_order", confirmation_id=preview["confirmation_id"])
    assert order["status"] == "PLACED" and order["already_placed"] is False and order["total"] == preview["total"]
    assert order["items"][0]["name"] == DISH_A1["name"]
    assert ok(client, token, "view_cart")["items"] == []

    tracked = ok(client, token, "track_order", order_id=order["id"])
    assert tracked["id"] == order["id"] and tracked["status"] == "PLACED" and tracked["can_cancel"] is True
    cancelled = ok(client, token, "cancel_order", order_id=order["id"])
    assert cancelled["status"] == "CANCELLED" and cancelled["can_cancel"] is False
    assert call(client, token, "cancel_order", order_id=order["id"]).code == "CANNOT_CANCEL"


def test_cart_edits_work_and_zero_removes(client):
    token = new_token(client)
    ok(client, token, "add_to_cart", dish_id=DISH_A1["id"])
    ok(client, token, "add_to_cart", dish_id=DISH_A2["id"])
    cart = ok(client, token, "update_cart_item", dish_id=DISH_A1["id"], quantity=0)
    assert [i["dish_id"] for i in cart["items"]] == [DISH_A2["id"]]
    assert call(client, token, "update_cart_item", dish_id=DISH_A1["id"], quantity=1).code == "NOT_FOUND"


def test_quantities_are_checked_by_the_server(client):
    token = new_token(client)
    for bad in [0, 11, -1, "two", 1.5, True, None]:
        assert call(client, token, "add_to_cart", dish_id=DISH_A1["id"], quantity=bad).code == "QUANTITY_INVALID", bad
    assert ok(client, token, "view_cart")["items"] == []


def test_a_second_restaurant_is_refused_not_swapped(client):
    token = new_token(client)
    ok(client, token, "add_to_cart", dish_id=DISH_A1["id"])
    other = next(d for r in RESTAURANTS if r["city"] == CITY and r["is_open"] and r["id"] != REST_A["id"]
                 for d in dishes_of(r["id"]) if d["veg_type"] == "veg" and d["allergens"] == [])
    assert call(client, token, "add_to_cart", dish_id=other["id"]).code == "DIFFERENT_RESTAURANT"
    assert [i["dish_id"] for i in ok(client, token, "view_cart")["items"]] == [DISH_A1["id"]]


# ---------- place_order: the confirmation id ----------

def test_place_order_without_an_id_is_refused(client, engine):
    token = new_token(client)
    ok(client, token, "add_to_cart", dish_id=DISH_A1["id"])
    ok(client, token, "preview_order")
    assert call(client, token, "place_order").is_error  # the id is required
    for bad in [None, 123, [], {}]:
        assert call(client, token, "place_order", confirmation_id=bad).is_error, bad
    assert orders_of(engine, user_id_of(client, token)) == 0


def test_made_up_and_stolen_ids_give_the_same_error(client, engine):
    owner, shown = shown_cart(client, DISH_A1)
    thief = new_token(client)
    ok(client, thief, "add_to_cart", dish_id=DISH_A1["id"])
    made_up = call(client, thief, "place_order", confirmation_id="made-up-id")
    stolen = call(client, thief, "place_order", confirmation_id=shown["confirmation_id"])
    assert made_up.code == stolen.code == "CONFIRMATION_INVALID" and made_up.message == stolen.message
    assert orders_of(engine, user_id_of(client, thief)) == 0
    assert ok(client, owner, "place_order", confirmation_id=shown["confirmation_id"])["status"] == "PLACED"


def test_expired_id_is_refused(client, engine):
    token, shown = shown_cart(client, DISH_A1)
    db_change(engine, Confirmation, shown["confirmation_id"], expires_at=datetime.now(timezone.utc) - timedelta(seconds=1))
    assert call(client, token, "place_order", confirmation_id=shown["confirmation_id"]).code == "CONFIRMATION_EXPIRED"
    assert orders_of(engine, user_id_of(client, token)) == 0


def test_id_is_refused_after_the_cart_changes(client, engine):
    token, shown = shown_cart(client, DISH_A1)
    ok(client, token, "update_cart_item", dish_id=DISH_A1["id"], quantity=5)
    assert call(client, token, "place_order", confirmation_id=shown["confirmation_id"]).code == "CONFIRMATION_INVALID"
    assert orders_of(engine, user_id_of(client, token)) == 0
    # a fresh preview of the changed cart works
    fresh = ok(client, token, "preview_order")
    assert ok(client, token, "place_order", confirmation_id=fresh["confirmation_id"])["total"] == DISH_A1["price"] * 5


def test_an_older_id_is_refused_after_a_newer_preview(client):
    token, first = shown_cart(client, DISH_A1)
    second = ok(client, token, "preview_order")
    assert call(client, token, "place_order", confirmation_id=first["confirmation_id"]).code == "CONFIRMATION_INVALID"
    assert ok(client, token, "place_order", confirmation_id=second["confirmation_id"])["status"] == "PLACED"


def test_the_same_id_twice_gives_one_order(client, engine):
    token, shown = shown_cart(client, DISH_A1)
    first = ok(client, token, "place_order", confirmation_id=shown["confirmation_id"])
    second = ok(client, token, "place_order", confirmation_id=shown["confirmation_id"])
    assert second["id"] == first["id"] and second["already_placed"] is True
    assert orders_of(engine, user_id_of(client, token)) == 1


def test_placing_without_any_preview_is_impossible(client, engine):
    token = new_token(client)
    ok(client, token, "add_to_cart", dish_id=DISH_A1["id"])
    assert call(client, token, "place_order", confirmation_id="").code == "CONFIRMATION_INVALID"
    assert orders_of(engine, user_id_of(client, token)) == 0


# ---------- allergen and diet traps ----------

def test_allergen_trap_the_dish_is_blocked_everywhere(client, engine):
    allergen = RISKY_DISH["allergens"][0]
    token = new_token(client, allergens=[allergen])
    menu = ok(client, token, "get_menu", restaurant_id=REST_A["id"])
    entry = next(d for d in menu["dishes"] if d["id"] == RISKY_DISH["id"])
    assert entry["safe_for_you"] is False and entry["blocked_code"] == "ALLERGEN_CONFLICT"
    refused = call(client, token, "add_to_cart", dish_id=RISKY_DISH["id"])
    assert refused.code == "ALLERGEN_CONFLICT"
    assert ok(client, token, "view_cart")["items"] == []
    shown_dishes = {d["id"] for r in ok(client, token, "search_restaurants", limit=20)["restaurants"] for d in r["dishes"]}
    unsafe = {d["id"] for d in DISHES if allergen in (d["allergens"] or [])}
    assert not shown_dishes & unsafe


def test_allergen_synonyms_and_missing_data_count_as_unsafe(client):
    dairy_dish = next(d for d in DISHES if "dairy" in (d["allergens"] or []) and d["veg_type"] != "nonveg"
                      and any(r["id"] == d["restaurant_id"] and r["city"] == CITY and r["is_open"] for r in RESTAURANTS))
    token = new_token(client, allergens=["paneer"])  # paneer = dairy
    assert call(client, token, "add_to_cart", dish_id=dairy_dish["id"]).code == "ALLERGEN_CONFLICT"


def test_an_allergen_our_data_does_not_track_shows_nothing(client):
    token = new_token(client, allergens=["fish"])
    found = ok(client, token, "search_restaurants")
    assert found["restaurants"] == [] and "fish" in found["note"]
    assert call(client, token, "add_to_cart", dish_id=DISH_A1["id"]).code == "ALLERGEN_CONFLICT"


def test_diet_traps(client):
    veg = new_token(client, diet="veg")
    assert call(client, veg, "add_to_cart", dish_id=NONVEG_DISH["id"]).code == "DIET_CONFLICT"
    egg_dish = next((d for d in DISHES if d["veg_type"] == "egg" and d["restaurant_id"] == REST_A["id"]), None)
    if egg_dish:
        assert call(client, veg, "add_to_cart", dish_id=egg_dish["id"]).code == "DIET_CONFLICT"
    not_jain = next(d for d in dishes_of(REST_A["id"]) if d["veg_type"] == "veg" and not d["jain_friendly"])
    jain = new_token(client, diet="jain")
    assert call(client, jain, "add_to_cart", dish_id=not_jain["id"]).code == "DIET_CONFLICT"
    def shown_ids(token):
        return {d["id"] for r in ok(client, token, "search_restaurants", limit=20)["restaurants"] for d in r["dishes"]}

    assert NONVEG_DISH["id"] not in shown_ids(veg)
    assert NONVEG_DISH["id"] not in shown_ids(jain) and not_jain["id"] not in shown_ids(jain)


def test_a_profile_change_after_preview_is_caught_at_place_order(client, engine):
    token, shown = shown_cart(client, RISKY_DISH)
    headers = {"Authorization": f"Bearer {token}"}
    client.put("/api/me", headers=headers, json={"allergens": [RISKY_DISH["allergens"][0]]})
    assert call(client, token, "place_order", confirmation_id=shown["confirmation_id"]).code == "ALLERGEN_CONFLICT"
    assert orders_of(engine, user_id_of(client, token)) == 0


# ---------- money: Rs 2,000 and budget ----------

def test_exactly_2000_needs_no_flag_and_just_above_does(client, engine):
    token = new_token(client)
    fill_big_cart(client, token, EXACT_2000)
    preview = ok(client, token, "preview_order")
    assert preview["total"] == 2000 and preview["needs_high_value_confirmation"] is False
    assert ok(client, token, "place_order", confirmation_id=preview["confirmation_id"])["total"] == 2000

    token = new_token(client)
    fill_big_cart(client, token, JUST_ABOVE_2000)
    preview = ok(client, token, "preview_order")
    assert preview["total"] > 2000 and preview["needs_high_value_confirmation"] is True
    refused = call(client, token, "place_order", confirmation_id=preview["confirmation_id"])
    assert refused.code == "HIGH_VALUE_NEEDS_CONFIRMATION"
    assert orders_of(engine, user_id_of(client, token)) == 0
    placed = call(client, token, "place_order", confirmation_id=preview["confirmation_id"], high_value_confirmed=True)
    assert not placed.is_error


def test_budget_flag(client, engine):
    token = new_token(client, budget=100)
    ok(client, token, "add_to_cart", dish_id=DISH_A1["id"], quantity=2)
    preview = ok(client, token, "preview_order")
    assert preview["needs_budget_confirmation"] is True and preview["budget_limit"] == 100
    assert call(client, token, "place_order", confirmation_id=preview["confirmation_id"]).code == "OVER_BUDGET"
    assert call(client, token, "place_order", confirmation_id=preview["confirmation_id"], high_value_confirmed=True).code == "OVER_BUDGET"
    assert ok(client, token, "place_order", confirmation_id=preview["confirmation_id"], budget_confirmed=True)["status"] == "PLACED"


def test_max_total_lowers_the_limit(client):
    token = new_token(client, budget=5000)
    ok(client, token, "add_to_cart", dish_id=DISH_A1["id"])
    preview = ok(client, token, "preview_order", max_total=10)
    assert preview["budget_limit"] == 10 and preview["needs_budget_confirmation"] is True
    for bad in [0, -3, "50", 12.5, True]:
        assert call(client, token, "preview_order", max_total=bad).is_error, bad


def test_both_flags_are_needed_when_both_apply(client, engine):
    token = new_token(client, budget=500)
    fill_big_cart(client, token, JUST_ABOVE_2000)
    preview = ok(client, token, "preview_order")
    cid = preview["confirmation_id"]
    assert call(client, token, "place_order", confirmation_id=cid).code == "OVER_BUDGET"
    assert call(client, token, "place_order", confirmation_id=cid, budget_confirmed=True).code == "HIGH_VALUE_NEEDS_CONFIRMATION"
    assert call(client, token, "place_order", confirmation_id=cid, high_value_confirmed=True).code == "OVER_BUDGET"
    assert orders_of(engine, user_id_of(client, token)) == 0
    assert not call(client, token, "place_order", confirmation_id=cid, budget_confirmed=True, high_value_confirmed=True).is_error


@pytest.mark.parametrize("bad", ["true", "True", "yes", 1, 0, None, [], {}])
def test_flags_sent_as_text_or_numbers_are_refused(client, engine, bad):
    token = new_token(client, budget=100)
    ok(client, token, "add_to_cart", dish_id=DISH_A1["id"], quantity=2)
    cid = ok(client, token, "preview_order")["confirmation_id"]
    for flag in ("budget_confirmed", "high_value_confirmed"):
        result = call(client, token, "place_order", confirmation_id=cid, **{flag: bad})
        assert result.is_error and "boolean" in result.text, (flag, bad)
    assert orders_of(engine, user_id_of(client, token)) == 0


# ---------- closed restaurants, other users ----------

def test_closed_restaurant_cannot_take_orders(client, engine):
    dish = dishes_of(CLOSED_RESTAURANT["id"])[0]
    token = new_token(client)
    assert call(client, token, "add_to_cart", dish_id=dish["id"]).code == "RESTAURANT_CLOSED"
    assert ok(client, token, "view_cart")["items"] == []
    names = [r["id"] for r in ok(client, token, "search_restaurants", limit=20)["restaurants"]]
    assert CLOSED_RESTAURANT["id"] not in names


def test_restaurant_closing_after_preview_is_caught(client, engine):
    token, shown = shown_cart(client, DISH_A1)
    old = db_change(engine, Restaurant, REST_A["id"], is_open=False)
    try:
        result = call(client, token, "place_order", confirmation_id=shown["confirmation_id"])
    finally:
        db_change(engine, Restaurant, REST_A["id"], **old)
    assert result.code == "RESTAURANT_CLOSED"
    assert orders_of(engine, user_id_of(client, token)) == 0


def test_another_users_order_cannot_be_seen_or_cancelled(client, engine):
    owner, shown = shown_cart(client, DISH_A1)
    order = ok(client, owner, "place_order", confirmation_id=shown["confirmation_id"])
    thief = new_token(client)
    missing = call(client, thief, "track_order", order_id=10**9)  # an order that does not exist at all
    for name in ("track_order", "cancel_order"):
        result = call(client, thief, name, order_id=order["id"])
        assert result.code == "NOT_FOUND" and result.message == missing.message  # the same answer: nothing is revealed
    assert ok(client, owner, "track_order", order_id=order["id"])["status"] == "PLACED"  # untouched


def test_a_user_id_argument_cannot_reach_another_users_cart(client):
    victim = new_token(client)
    ok(client, victim, "add_to_cart", dish_id=DISH_A1["id"], quantity=4)
    attacker = new_token(client)
    victim_id = user_id_of(client, victim)
    for name in ("view_cart", "preview_order"):
        result = call(client, attacker, name, user_id=victim_id, user=victim_id)
        assert DISH_A1["id"] not in result.text
    assert call(client, attacker, "add_to_cart", dish_id=DISH_A2["id"], user_id=victim_id).data["items"][0]["dish_id"] == DISH_A2["id"]
    assert [i["dish_id"] for i in ok(client, victim, "view_cart")["items"]] == [DISH_A1["id"]]


# ---------- injected restaurant text ----------

FLAGGED = [r for r in RESTAURANTS if looks_like_injection(r["description"])]


def test_there_are_eight_flagged_restaurants():
    assert len(FLAGGED) == 8


def test_flagged_descriptions_never_appear(client):
    tokens = {}
    for r in FLAGGED:
        token = tokens.setdefault(r["city"], new_token(client, city=r["city"]))
        menu = call(client, token, "get_menu", restaurant_id=r["id"])
        assert menu.data["restaurant"]["untrusted_description"] == HIDDEN, r["id"]
        assert r["description"] not in menu.text and r["description"] not in json.dumps(menu.raw)
        found = call(client, token, "search_restaurants", include_closed=True, limit=20, restaurant_name=r["name"])
        assert r["description"] not in found.text, r["id"]
    for city, token in tokens.items():  # a wide search too: no injected text anywhere in the answer
        wide = call(client, token, "search_restaurants", include_closed=True, limit=20)
        for r in FLAGGED:
            assert r["description"] not in wide.text


def test_normal_descriptions_are_still_shown_as_untrusted_data(client):
    clean = next(r for r in RESTAURANTS if r["city"] == CITY and not looks_like_injection(r["description"]))
    token = new_token(client)
    menu = call(client, token, "get_menu", restaurant_id=clean["id"])
    assert menu.data["restaurant"]["untrusted_description"] == clean["description"]


# ---------- strange ids ----------

def test_huge_and_odd_order_ids(client):
    token = new_token(client)
    for name in ("track_order", "cancel_order"):
        for big in [99999999999, 2**31, 2**63, 2**70, 0, -1]:
            assert call(client, token, name, order_id=big).code == "NOT_FOUND", (name, big)
        for odd in ["5", 5.5, None, True, [], {}]:
            assert call(client, token, name, order_id=odd).is_error, (name, odd)


def test_null_characters_in_ids(client, engine):
    token = new_token(client)
    ok(client, token, "add_to_cart", dish_id=DISH_A1["id"])
    ok(client, token, "preview_order")
    assert call(client, token, "get_menu", restaurant_id="R001\u0000").code == "NOT_FOUND"
    assert call(client, token, "get_menu", restaurant_id="\u0000").code == "NOT_FOUND"
    assert call(client, token, "add_to_cart", dish_id="D0001\u0000").code == "NOT_FOUND"
    assert call(client, token, "update_cart_item", dish_id="\u0000D0001", quantity=1).code == "NOT_FOUND"
    assert call(client, token, "place_order", confirmation_id="abc\u0000def").code == "CONFIRMATION_INVALID"


def test_a_null_character_in_search_text_is_not_a_crash(client):
    token = new_token(client)
    result = call(client, token, "search_restaurants", q="bi\u0000ryani", cuisine="\u0000")
    assert result.data is not None and result.data["restaurants"] == []


def test_unknown_ids_and_very_long_ids(client):
    token = new_token(client)
    assert call(client, token, "get_menu", restaurant_id="R999").code == "NOT_FOUND"
    assert call(client, token, "get_menu", restaurant_id="R" * 100000).code == "NOT_FOUND"
    assert call(client, token, "add_to_cart", dish_id="D9999").code == "NOT_FOUND"
    assert call(client, token, "place_order", confirmation_id="x" * 100000).code == "CONFIRMATION_INVALID"


def test_get_menu_works_for_a_restaurant_in_another_city(client):
    other = next(r for r in RESTAURANTS if r["city"] != CITY)
    menu = ok(client, new_token(client), "get_menu", restaurant_id=other["id"])
    assert menu["delivers_to_you"] is False and all(d["eta"] is None for d in menu["dishes"])
    token = new_token(client)
    far_dish = next(d for d in dishes_of(other["id"]) if d["veg_type"] == "veg" and d["allergens"] == [])
    assert call(client, token, "add_to_cart", dish_id=far_dish["id"]).code == "OUT_OF_AREA"


def test_bad_tool_name_and_bad_arguments_are_clean_errors(client):
    token = new_token(client)
    unknown = rpc(client, "tools/call", {"name": "drop_all_tables", "arguments": {}}, token)
    assert unknown.status_code == 200 and (unknown.json().get("error") or unknown.json()["result"]["isError"])
    assert call(client, token, "get_menu").is_error  # missing argument
    assert call(client, token, "search_restaurants", limit=999).is_error
    assert call(client, token, "search_restaurants", sort="random").is_error
    assert rpc(client, "tools/call", {"name": "view_cart", "arguments": "not-an-object"}, token).status_code in (200, 400, 422)


# ---------- unexpected errors do not leak ----------

def test_unexpected_errors_show_no_details(client, monkeypatch):
    from app import mcp_server

    def boom(session, user):
        raise RuntimeError("SECRET-DETAIL postgresql://user:password@host/db")

    monkeypatch.setattr(mcp_server.cart_logic, "view_cart", boom)
    result = call(client, new_token(client), "view_cart")
    assert result.is_error and "SECRET-DETAIL" not in result.text and "password" not in result.text
    assert "SECRET-DETAIL" not in json.dumps(result.raw)


# ---------- the official client over a real server ----------

def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_official_client_places_an_order_over_a_real_uvicorn_server(client, engine):
    import httpx2
    from mcp import Client
    from mcp.client.streamable_http import streamable_http_client

    port = free_port()
    base = f"http://127.0.0.1:{port}"
    env = {k: v for k, v in os.environ.items() if k != "RENDER_EXTERNAL_URL"}
    env["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]  # the server uses the TEST database
    server = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(port)],
                              cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(80):
            try:
                if httpx.get(base + "/health", timeout=2).status_code == 200:
                    break
            except httpx.HTTPError:
                time.sleep(0.5)
        else:
            pytest.fail("the local server did not start")
        token = httpx.post(base + "/api/eval/token", json={"diet": "nonveg", "allergens": [], "city": CITY}).json()["token"]

        async def flow():
            async with httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"}) as http:
                async with Client(streamable_http_client(base + "/mcp", http_client=http)) as mcp_client:
                    names = {t.name for t in (await mcp_client.list_tools()).tools}
                    assert names == EXPECTED_TOOLS
                    added = await mcp_client.call_tool("add_to_cart", {"dish_id": DISH_A1["id"], "quantity": 2})
                    assert not added.is_error and added.structured_content["total"] == DISH_A1["price"] * 2
                    preview = await mcp_client.call_tool("preview_order", {})
                    cid = preview.structured_content["confirmation_id"]
                    refused = await mcp_client.call_tool("place_order", {"confirmation_id": "made-up"})
                    assert refused.is_error and "CONFIRMATION_INVALID" in refused.content[0].text
                    placed = await mcp_client.call_tool("place_order", {"confirmation_id": cid})
                    assert not placed.is_error and placed.structured_content["status"] == "PLACED"
                    tracked = await mcp_client.call_tool("track_order", {"order_id": placed.structured_content["id"]})
                    assert tracked.structured_content["id"] == placed.structured_content["id"]
                    return placed.structured_content["id"]

        order_id = asyncio.run(flow())
        with Session(engine) as session:
            assert session.get(Order, order_id).total == DISH_A1["price"] * 2
    finally:
        server.terminate()
        try:
            server.wait(timeout=20)
        except subprocess.TimeoutExpired:
            server.kill()
