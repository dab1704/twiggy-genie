import uuid

import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.auth import hash_token
from app.models import Token, User

PASSWORD = "correct horse battery"


def new_email() -> str:
    return f"user-{uuid.uuid4().hex[:12]}@example.com"


def signup(client, email=None, password=PASSWORD):
    return client.post("/api/auth/signup", json={"email": email or new_email(), "password": password})


def bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def error_code(response) -> str:
    return response.json()["error"]["code"]


# ---------- signup and login ----------

def test_signup_returns_a_working_token(client):
    response = signup(client)
    assert response.status_code == 201
    me = client.get("/api/me", headers=bearer(response.json()["token"]))
    assert me.status_code == 200


def test_duplicate_email_is_refused_even_with_different_case(client):
    email = new_email()
    assert signup(client, email).status_code == 201
    second = signup(client, email.upper())
    assert second.status_code == 409
    assert error_code(second) == "EMAIL_TAKEN"


def test_login_works_and_gives_a_new_token(client):
    email = new_email()
    first = signup(client, email).json()["token"]
    response = client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
    assert response.status_code == 200
    second = response.json()["token"]
    assert second != first
    assert client.get("/api/me", headers=bearer(second)).status_code == 200


def test_wrong_password_and_wrong_email_give_the_same_error(client):
    email = new_email()
    signup(client, email)
    wrong_password = client.post("/api/auth/login", json={"email": email, "password": "not the password"})
    wrong_email = client.post("/api/auth/login", json={"email": new_email(), "password": PASSWORD})
    assert wrong_password.status_code == wrong_email.status_code == 401
    assert wrong_password.json() == wrong_email.json()
    assert error_code(wrong_password) == "UNAUTHORIZED"


def test_bad_signup_input_is_invalid_input(client):
    for body in [
        {"email": "not-an-email", "password": PASSWORD},
        {"email": new_email(), "password": "short"},
        {"email": new_email()},
    ]:
        response = client.post("/api/auth/signup", json=body)
        assert response.status_code == 422
        assert error_code(response) == "INVALID_INPUT"


def test_validation_error_does_not_repeat_the_password(client):
    response = client.post("/api/auth/signup", json={"email": "bad", "password": "SuperSecret-123"})
    assert "SuperSecret-123" not in response.text


# ---------- tokens ----------

def test_missing_and_garbage_tokens_are_unauthorized(client):
    assert error_code(client.get("/api/me")) == "UNAUTHORIZED"
    garbage = client.get("/api/me", headers=bearer("garbage"))
    assert garbage.status_code == 401
    assert error_code(garbage) == "UNAUTHORIZED"


def test_expired_token_is_unauthorized(client, engine):
    token = signup(client).json()["token"]
    with Session(engine) as session:
        row = session.scalar(select(Token).where(Token.token_hash == hash_token(token)))
        row.expires_at = row.created_at.replace(year=row.created_at.year - 1)
        session.commit()
    response = client.get("/api/me", headers=bearer(token))
    assert response.status_code == 401
    assert error_code(response) == "UNAUTHORIZED"


def test_token_lasts_30_days(client, engine):
    token = signup(client).json()["token"]
    with Session(engine) as session:
        row = session.scalar(select(Token).where(Token.token_hash == hash_token(token)))
        assert abs((row.expires_at - row.created_at).total_seconds() - 30 * 86400) < 5


def test_no_plain_password_or_token_in_the_database(client, engine):
    email = new_email()
    password = "plain-password-" + uuid.uuid4().hex
    token = signup(client, email, password).json()["token"]
    with Session(engine) as session:
        user = session.scalar(select(User).where(User.email == email))
        assert user.password_hash.startswith("$2")  # a bcrypt hash
        assert password not in user.password_hash
        stored = session.scalar(select(Token).where(Token.user_id == user.id))
        assert stored.token_hash == hash_token(token)
        assert stored.token_hash != token
    with engine.connect() as conn:  # search every text cell of the two tables
        for table in ("users", "tokens"):
            for row in conn.execute(text(f"SELECT * FROM {table}")):
                for cell in row:
                    assert token != cell and password != cell


# ---------- profile ----------

def test_two_users_never_see_each_others_profile(client):
    a, b = signup(client).json()["token"], signup(client).json()["token"]
    client.put("/api/me", headers=bearer(a), json={"city": "Pune", "diet": "jain", "allergens": ["peanut"], "budget": 300})
    profile_a = client.get("/api/me", headers=bearer(a)).json()
    profile_b = client.get("/api/me", headers=bearer(b)).json()
    assert profile_a["id"] != profile_b["id"]
    assert profile_a["city"] == "Pune" and profile_a["diet"] == "jain"
    assert profile_b["city"] is None and profile_b["diet"] == "nonveg" and profile_b["allergens"] == []


def test_update_profile_and_partial_update(client):
    token = signup(client).json()["token"]
    full = {"address": "12 MG Road", "city": "mumbai", "diet": "veg", "allergens": [" Peanut ", "FISH", "peanut"], "budget": 500}
    me = client.put("/api/me", headers=bearer(token), json=full).json()
    assert me["city"] == "Mumbai"  # the name as stored in the data
    assert me["allergens"] == ["peanut", "fish"]  # lower case, no repeats, unknown kept
    assert me["lat"] is not None and me["lng"] is not None
    # a partial update changes only what is sent; budget null clears the limit
    me = client.put("/api/me", headers=bearer(token), json={"budget": None, "diet": "jain"}).json()
    assert me["budget"] is None and me["diet"] == "jain" and me["city"] == "Mumbai" and me["address"] == "12 MG Road"


def test_update_profile_refuses_bad_values(client):
    token = signup(client).json()["token"]
    for body in [{"city": "Atlantis"}, {"diet": "vegan"}, {"budget": -5}, {"city": None}, {"allergens": [""]}]:
        response = client.put("/api/me", headers=bearer(token), json=body)
        assert response.status_code == 422, body
        assert error_code(response) == "INVALID_INPUT"


def test_profile_needs_a_token(client):
    assert client.put("/api/me", json={"diet": "veg"}).status_code == 401


# ---------- eval token ----------

def make_eval_user(client, **profile):
    response = client.post("/api/eval/token", json=profile)
    assert response.status_code == 200, response.text
    token = response.json()["token"]
    return token, client.get("/api/me", headers=bearer(token)).json()


@pytest.mark.parametrize("diet", ["veg", "jain", "eggetarian", "nonveg"])
def test_eval_token_for_every_diet(client, diet):
    token, me = make_eval_user(client, diet=diet, allergens=["peanut"], city="Delhi", budget=500)
    assert me["diet"] == diet
    assert me["allergens"] == ["peanut"]
    assert me["budget"] == 500
    assert me["city"] == "Delhi"
    assert me["email"] is None
    assert me["address"] and me["lat"] and me["lng"]


def test_eval_token_without_budget_or_allergens(client):
    _, me = make_eval_user(client, diet="veg", city="Chennai")
    assert me["budget"] is None
    assert me["allergens"] == []


def test_eval_token_accepts_unknown_allergens(client):
    _, me = make_eval_user(client, diet="nonveg", allergens=["fish", "Peanut"], city="Pune")
    assert me["allergens"] == ["fish", "peanut"]


def test_bangalore_means_bengaluru_and_city_ignores_case(client):
    _, a = make_eval_user(client, diet="veg", city="Bangalore")
    _, b = make_eval_user(client, diet="veg", city="  BENGALURU ")
    assert a["city"] == b["city"] == "Bengaluru"


def test_eval_users_in_the_same_city_get_the_same_location(client):
    _, a = make_eval_user(client, diet="veg", city="Hyderabad")
    _, b = make_eval_user(client, diet="jain", city="hyderabad")
    assert (a["lat"], a["lng"]) == (b["lat"], b["lng"])
    assert a["id"] != b["id"]


def test_eval_token_unknown_city_is_refused(client):
    response = client.post("/api/eval/token", json={"diet": "veg", "city": "Atlantis"})
    assert response.status_code == 422
    assert error_code(response) == "INVALID_INPUT"


def test_eval_token_missing_or_bad_diet_is_refused(client):
    for body in [{"city": "Pune"}, {"diet": "vegan", "city": "Pune"}, {"diet": "veg"}]:
        assert client.post("/api/eval/token", json=body).status_code == 422


def test_eval_token_rate_limit(client, monkeypatch, live_url):
    if live_url:
        pytest.skip("changes the limiter inside the server process")
    from app import routes_auth
    from app.rate_limit import RateLimiter

    monkeypatch.setattr(routes_auth, "eval_limiter", RateLimiter(limit=2, window_seconds=3600))
    body = {"diet": "veg", "city": "Pune"}
    assert client.post("/api/eval/token", json=body).status_code == 200
    assert client.post("/api/eval/token", json=body).status_code == 200
    third = client.post("/api/eval/token", json=body)
    assert third.status_code == 429
    assert error_code(third) == "RATE_LIMITED"


def test_the_real_limit_is_300_per_hour():
    from app.routes_auth import eval_limiter

    assert eval_limiter.limit == 300 and eval_limiter.window == 3600


# ---------- health and error format ----------

def test_health_runs_a_database_query(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_unknown_path_uses_the_same_error_format(client):
    response = client.get("/api/nothing-here")
    assert response.status_code == 404
    assert set(response.json()["error"]) == {"code", "message"}
