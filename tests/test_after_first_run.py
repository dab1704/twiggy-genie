"""Tests for the fixes made after the first eval run. The model is always FAKE."""
import asyncio
import contextlib
from datetime import timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy.orm import Session

from app import genie_store, main
from app.models import ChatSession, now_utc
from app.search_words import read_avoids
from evals import record
from test_checkout import dishes_of
from test_genie import FakeModel, chat, model, new_user, text, use  # noqa: F401  (model is a fixture)


@pytest.mark.parametrize("q, rest, avoid", [
    ("jain gluten free", "jain", ["gluten"]),
    ("dairy-free dessert", "dessert", ["dairy"]),
    ("without egg", "", ["egg"]),
    ("no soy chinese", "chinese", ["soy"]),
    ("eggless cake", "cake", ["egg"]),
    ("gluten and dairy free", "", ["gluten", "dairy"]),
    ("gluten free and nut free thali", "thali", ["gluten", "nut"]),
    ("no egg or dairy", "", ["egg", "dairy"]),
    ("tree nut free", "", ["tree_nut"]),
    ("no peanuts and paneer tikka", "paneer tikka", ["peanuts"]),
    ("paneer tikka", "paneer tikka", []),
    ("no onion", "no onion", []),
])
def test_avoid_phrases_are_split_off(q, rest, avoid):
    assert read_avoids(q) == (rest, avoid)


def found_ids(client, user, q):
    result = client.get("/api/restaurants", params={"q": q, "limit": 20}, headers=user).json()
    return {d["id"] for r in result["restaurants"] for d in r["dishes"]}


def allergens_of(client, user, q):
    result = client.get("/api/restaurants", params={"q": q, "limit": 20}, headers=user).json()
    seen = set()
    for r in result["restaurants"]:
        found = {d["id"] for d in r["dishes"]}
        seen |= {a for d in dishes_of(r["id"]) if d["id"] in found for a in d["allergens"]}
    return len(result["restaurants"]), seen


def test_jain_gluten_free_finds_food_without_gluten(client):
    count, seen = allergens_of(client, new_user(client), "jain gluten free")
    assert count > 0 and "gluten" not in seen


def test_no_egg_and_dairy_free_leave_those_out(client):
    user = new_user(client)
    assert "egg" not in allergens_of(client, user, "no egg")[1]
    count, seen = allergens_of(client, user, "dairy-free")
    assert count > 0 and "dairy" not in seen


def test_missing_data_is_left_out_by_the_filter(client, engine):
    from app.models import Dish
    user = new_user(client)
    dish_id = sorted(found_ids(client, user, "gluten free"))[0]
    with Session(engine) as session:
        dish = session.get(Dish, dish_id)
        saved, dish.allergens = dish.allergens, None
        session.commit()
    try:
        assert dish_id not in found_ids(client, user, "gluten free")
    finally:
        with Session(engine) as session:
            session.get(Dish, dish_id).allergens = saved
            session.commit()


def system_prompt(model, request=-1):
    return model.requests[request]["messages"][0]["content"]


def test_genie_search_uses_the_same_filter(client, model):
    model.script = [use("search_restaurants", q="jain gluten free"), text("Here are some.")]
    chat(client, new_user(client), "show me lunch")
    result = model.requests[-1]["messages"][-1]["content"]
    assert '"restaurants": [{' in result


def test_after_a_question_the_model_is_told_not_to_ask_again(client, model):
    user = new_user(client)
    model.script = [use("ask_user", question="Which one?", options=["A", "B"])]
    chat(client, user, "chicken biryani for two")
    model.script = [text("I chose the best rated one.")]
    chat(client, user, "A")
    assert "Do not ask another" in system_prompt(model)
    model.script = [text("Sure.")]
    chat(client, user, "thanks")
    assert "Do not ask another" not in system_prompt(model)


def test_the_model_is_told_what_code_already_saved(client, model):
    user = new_user(client)
    model.script = [text("Noted.")]
    chat(client, user, "I am allergic to soy")
    assert "already saved these limits" in system_prompt(model)
    assert "allergy to soy" in system_prompt(model)
    model.script = [text("Sure.")]
    chat(client, user, "hello")
    assert "already saved these limits" not in system_prompt(model)


def test_a_chat_lock_outlasts_the_slowest_message():
    # 8 model calls of up to 20 seconds each is 160 seconds
    assert genie_store.BUSY_FOR == timedelta(minutes=3) > timedelta(seconds=160)


def test_the_app_frees_old_locks_when_it_starts(client, engine, monkeypatch):
    user = new_user(client)
    user_id = client.get("/api/me", headers=user).json()["id"]
    with Session(engine) as session:
        session.add(ChatSession(user_id=user_id, state="BROWSING", data={}, busy_until=now_utc() + timedelta(minutes=2)))
        session.commit()

    @contextlib.asynccontextmanager
    async def nothing():
        yield

    # The real MCP server can only be started once, so it is replaced here.
    monkeypatch.setattr(main, "mcp", SimpleNamespace(session_manager=SimpleNamespace(run=nothing)))

    async def start_app():
        async with main.lifespan(main.app):
            pass

    asyncio.run(start_app())
    with Session(engine) as session:
        assert session.get(ChatSession, user_id).busy_until is None


def test_tool_arguments_are_recorded_without_the_confirmation_id(tmp_path):
    log = str(tmp_path / "tools.jsonl")

    async def original_tool(chat, name, args, show=True):
        return {}

    async def original_ask(turn, messages, tools):
        return {"tool_calls": [{"function": {"name": "search_restaurants", "arguments": '{"q": "dosa"}'}}]}

    async def go():
        await record.wrap_tool(original_tool, log)(None, "place_order", {"confirmation_id": "secret-id"})
        await record.wrap_ask(original_ask, log)(None, [], [])

    asyncio.run(go())
    written = open(log, encoding="utf-8").read()
    assert "secret-id" not in written
    assert '"by": "model", "tool": "search_restaurants", "args": {"q": "dosa"}' in written
