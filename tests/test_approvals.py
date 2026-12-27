"""Orders from an outside AI app must wait for the person. Website logins and test tokens must not change at all."""
from datetime import timedelta

import pytest
from sqlalchemy.orm import Session

from app.models import AgentToken, Approval, Confirmation, now_utc
from test_checkout import DISH_A1, DISH_A2, JUST_ABOVE_2000, orders_of
from test_mcp import call, fill_big_cart, new_token, ok, rpc, user_id_of

BOTH = {"budget_confirmed": True, "high_value_confirmed": True}


def head(token):
    return {"Authorization": f"Bearer {token}"}


def connect(client, token):
    """The person makes a key for their AI app."""
    return client.post("/api/agent-tokens", headers=head(token)).json()["token"]


def try_to_order(client, agent, confirmation_id):
    """The AI app claims the user agreed to everything. Returns the approval id from the refusal."""
    refused = call(client, agent, "place_order", confirmation_id=confirmation_id, **BOTH)
    assert refused.code == "APPROVAL_REQUIRED"
    return refused.message.split("/#approve/")[1].split()[0]


def approve(client, token, approval_id, **ticks):
    return client.post(f"/api/approvals/{approval_id}/approve", headers=head(token), json=ticks)


@pytest.fixture
def waiting(client):
    """A person, their AI app, and an order that waits. Returns (person, agent, confirmation id, approval id)."""
    person = new_token(client)
    agent = connect(client, person)
    ok(client, agent, "add_to_cart", dish_id=DISH_A1["id"], quantity=1)
    confirmation_id = ok(client, agent, "preview_order")["confirmation_id"]
    return person, agent, confirmation_id, try_to_order(client, agent, confirmation_id)


def test_an_ai_app_cannot_order_even_if_it_says_the_user_agreed(client, engine, waiting):
    person, agent, confirmation_id, approval_id = waiting
    assert try_to_order(client, agent, confirmation_id) == approval_id  # asking again gives the same link
    assert orders_of(engine, user_id_of(client, person)) == 0


def test_after_the_person_approves_the_same_call_makes_one_order(client, engine, waiting):
    person, agent, confirmation_id, approval_id = waiting
    page = client.get(f"/api/approvals/{approval_id}", headers=head(person)).json()
    assert page["status"] == "waiting" and page["items"][0]["dish_id"] == DISH_A1["id"] and page["total"] == DISH_A1["price"]
    assert approve(client, person, approval_id).json()["status"] == "approved"
    first = ok(client, agent, "place_order", confirmation_id=confirmation_id)
    again = ok(client, agent, "place_order", confirmation_id=confirmation_id)
    assert first["already_placed"] is False and again["already_placed"] is True and first["id"] == again["id"]
    assert orders_of(engine, user_id_of(client, person)) == 1
    assert client.get(f"/api/approvals/{approval_id}", headers=head(person)).json()["status"] == "used"


def test_an_agent_key_opens_nothing_except_mcp(client, waiting):
    _, agent, confirmation_id, approval_id = waiting
    tries = [("GET", "/api/me", None), ("PUT", "/api/me", {"diet": "nonveg"}), ("GET", "/api/cart", None), ("DELETE", "/api/cart", None),
             ("POST", "/api/orders", {"confirmation_id": confirmation_id, **BOTH}), ("GET", "/api/orders", None), ("POST", "/api/chat", {"message": "yes"}),
             ("POST", "/api/agent-tokens", None), ("GET", "/api/agent-tokens", None),
             ("GET", f"/api/approvals/{approval_id}", None), ("POST", f"/api/approvals/{approval_id}/approve", BOTH)]
    for method, path, body in tries:
        assert client.request(method, path, headers=head(agent), json=body).status_code == 401, path


def test_another_user_cannot_see_or_approve_it(client, waiting):
    _, _, _, approval_id = waiting
    stranger = new_token(client)
    assert client.get(f"/api/approvals/{approval_id}", headers=head(stranger)).status_code == 404
    assert approve(client, stranger, approval_id, **BOTH).status_code == 404
    for odd in ["nope", "%00", "x" * 500]:
        assert client.get(f"/api/approvals/{odd}", headers=head(stranger)).status_code == 404


def test_a_cart_changed_after_approval_is_refused(client, engine, waiting):
    person, agent, confirmation_id, approval_id = waiting
    approve(client, person, approval_id)
    ok(client, agent, "add_to_cart", dish_id=DISH_A2["id"], quantity=1)
    assert call(client, agent, "place_order", confirmation_id=confirmation_id, **BOTH).code == "CONFIRMATION_INVALID"
    page = client.get(f"/api/approvals/{approval_id}", headers=head(person)).json()
    assert page["status"] == "expired" and page["items"] == []  # the page never shows a different cart
    assert orders_of(engine, user_id_of(client, person)) == 0


def test_a_cart_changed_before_approval_cannot_be_approved(client, waiting):
    person, agent, _, approval_id = waiting
    ok(client, agent, "update_cart_item", dish_id=DISH_A1["id"], quantity=3)
    assert approve(client, person, approval_id).status_code == 409


def test_one_approval_does_not_cover_the_next_order(client, waiting):
    person, agent, confirmation_id, approval_id = waiting
    approve(client, person, approval_id)
    new_id = ok(client, agent, "preview_order")["confirmation_id"]
    assert call(client, agent, "place_order", confirmation_id=confirmation_id).code == "CONFIRMATION_INVALID"  # replaced
    assert try_to_order(client, agent, new_id) != approval_id


def test_a_big_order_needs_the_persons_own_tick(client, engine):
    person = new_token(client, budget=500)
    agent = connect(client, person)
    fill_big_cart(client, agent, JUST_ABOVE_2000)
    confirmation_id = ok(client, agent, "preview_order")["confirmation_id"]
    approval_id = try_to_order(client, agent, confirmation_id)
    page = client.get(f"/api/approvals/{approval_id}", headers=head(person)).json()
    assert page["needs_budget_confirmation"] and page["needs_high_value_confirmation"]
    assert approve(client, person, approval_id).status_code == 409
    assert approve(client, person, approval_id, budget_confirmed=True).status_code == 409
    assert approve(client, person, approval_id, budget_confirmed="true", high_value_confirmed="true").status_code == 422
    try_to_order(client, agent, confirmation_id)  # still waiting
    assert approve(client, person, approval_id, **BOTH).status_code == 200
    ok(client, agent, "place_order", confirmation_id=confirmation_id)  # the AI app sent no flags: the ticks count


def test_expired_confirmation_cannot_be_approved(client, engine, waiting):
    person, agent, confirmation_id, approval_id = waiting
    with Session(engine) as session:
        session.get(Confirmation, confirmation_id).expires_at = now_utc() - timedelta(seconds=1)
        session.commit()
    assert approve(client, person, approval_id).json()["error"]["code"] == "CONFIRMATION_EXPIRED"
    assert call(client, agent, "place_order", confirmation_id=confirmation_id).code == "CONFIRMATION_EXPIRED"


def test_unknown_and_stolen_ids_give_no_link(client, engine, waiting):
    _, agent, _, _ = waiting
    stranger = new_token(client)
    ok(client, stranger, "add_to_cart", dish_id=DISH_A1["id"], quantity=1)
    stolen = ok(client, stranger, "preview_order")["confirmation_id"]
    for bad in ["made-up", "", "\x00", stolen]:
        assert call(client, agent, "place_order", confirmation_id=bad, **BOTH).code == "CONFIRMATION_INVALID"
    with Session(engine) as session:
        assert session.query(Approval).filter(Approval.confirmation_id == stolen).count() == 0


def test_a_removed_or_expired_key_stops_working(client, engine):
    person = new_token(client)
    agent, second = connect(client, person), connect(client, person)
    keys = client.get("/api/agent-tokens", headers=head(person)).json()["tokens"]
    assert len(keys) == 2 and all("token" not in k for k in keys)
    assert client.delete(f"/api/agent-tokens/{keys[0]['id']}", headers=head(new_token(client))).status_code == 404  # not yours
    assert client.delete(f"/api/agent-tokens/{keys[0]['id']}", headers=head(person)).status_code == 200
    assert rpc(client, "tools/list", token=agent).status_code == 401
    assert rpc(client, "tools/list", token=second).status_code == 200
    with Session(engine) as session:
        row = session.get(AgentToken, keys[1]["id"])
        assert row.token_hash != second  # only the hash is stored
        row.expires_at = now_utc() - timedelta(seconds=1)
        session.commit()
    assert rpc(client, "tools/list", token=second).status_code == 401
    assert client.get("/api/agent-tokens", headers=head(person)).json()["tokens"] == []


def test_at_most_five_keys(client):
    person = new_token(client)
    for _ in range(5):
        connect(client, person)
    assert client.post("/api/agent-tokens", headers=head(person)).status_code == 422


def test_test_tokens_order_exactly_as_before(client):
    """The organisers' tests use these tokens: no approval step."""
    token = new_token(client)
    ok(client, token, "add_to_cart", dish_id=DISH_A1["id"], quantity=1)
    order = ok(client, token, "place_order", confirmation_id=ok(client, token, "preview_order")["confirmation_id"])
    assert order["status"] == "PLACED" and order["already_placed"] is False


def test_every_tool_has_a_label(client):
    tools = rpc(client, "tools/list", token=new_token(client)).json()["result"]["tools"]
    labels = {t["name"]: t["annotations"] for t in tools}
    assert {n for n, a in labels.items() if a["readOnlyHint"]} == {"search_restaurants", "get_menu", "view_cart", "track_order"}
    assert {n for n, a in labels.items() if a.get("destructiveHint")} == {"place_order", "cancel_order"}
    assert len(labels) == 10
