"""Tests for the review fixes: blocked dishes, search words, bad input, profile location, allergen words,
login limit. Expected answers come from the raw data files.
"""
import uuid

import pytest

from app.genie_tools import shorten
from app.rules import normalise_allergens
from app.search_words import all_words_match, read_search_text
from test_checkout import DISH_A1
from test_mcp import call, new_token, ok
from test_search import DISHES_BY_RESTAURANT, RESTAURANTS, ref_safe

CITY = "Bengaluru"
PASSWORD = "correct horse battery"


def user(client, diet="nonveg", allergens=(), city=CITY):
    token = new_token(client, diet=diet, allergens=allergens, city=city)
    return {"Authorization": f"Bearer {token}"}


def search(client, headers, **params):
    response = client.get("/api/restaurants", headers=headers, params={"limit": 20, **params})
    assert response.status_code == 200, response.text
    return response.json()


def open_dishes(city=CITY):
    """(restaurant, dish) for every dish of the city's open restaurants."""
    return [(r, d) for r in RESTAURANTS if r["city"] == city and r["is_open"] for d in DISHES_BY_RESTAURANT[r["id"]]]


def invalid(response):
    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == "INVALID_INPUT"


# ---------- blocked dishes ----------

def test_all_matches_unsafe_gives_counts_and_no_dishes(client):
    me = {"diet": "veg", "allergens": []}
    body = search(client, user(client, "veg"), q="chicken")
    matching = [(r, d) for r, d in open_dishes() if "chicken" in f"{d['name']} {r['cuisine']}".lower()]
    unsafe = [(r, d) for r, d in matching if not ref_safe(me, d)]
    assert unsafe and len(unsafe) == len(matching)
    assert body["restaurants"] == []
    assert body["blocked"]["dish_count"] == len(unsafe)
    assert body["blocked"]["restaurant_count"] == len({r["id"] for r, _ in unsafe})
    assert body["blocked"]["code"] == "DIET_CONFLICT" and "vegetarian" in body["blocked"]["reason"]
    assert "none is safe" in body["note"] and body["blocked"]["reason"] in body["note"]


def test_safe_matches_are_listed_and_blocked_ones_only_counted(client):
    me = {"diet": "nonveg", "allergens": ["dairy"]}
    body = search(client, user(client, allergens=["dairy"]), max_price=200)
    cheap = [(r, d) for r, d in open_dishes() if d["price"] <= 200]
    unsafe_ids = {d["id"] for _, d in cheap if not ref_safe(me, d)}
    assert body["restaurants"] and unsafe_ids
    assert body["blocked"]["dish_count"] == len(unsafe_ids) and body["blocked"]["code"] == "ALLERGEN_CONFLICT"
    assert not unsafe_ids & {d["id"] for r in body["restaurants"] for d in r["dishes"]}
    assert "not in this list" in body["note"]


@pytest.mark.parametrize("allergens", [[], ["fish"]])
def test_nothing_matching_at_all_says_so(client, allergens):
    body = search(client, user(client, "veg", allergens), q="zzzz")
    assert body["restaurants"] == [] and body["blocked"] is None
    assert body["note"].startswith("Nothing in your city matches")


def test_blocked_is_in_the_mcp_output_and_reaches_genie(client):
    token = new_token(client, diet="veg")
    found = ok(client, token, "search_restaurants", q="chicken")
    assert found["blocked"]["dish_count"] > 0
    short = shorten("search_restaurants", found)
    assert short["blocked"] == found["blocked"] and short["note"] == found["note"] and short["restaurants"] == []


# ---------- search words ----------

def test_reading_the_words():
    assert read_search_text("Some SPICY veg food, please order something!") == ([], {"spicy", "veg"})
    assert read_search_text("vegetarian jain dosa") == (["dosa"], {"veg", "jain"})
    assert read_search_text("non-veg biryani") == (["biryani"], {"nonveg"})


def test_plurals():
    assert all_words_match(["biryanis"], "Chicken Biryani") and all_words_match(["prawns"], "Prawn Curry")
    assert all_words_match(["curries"], "Prawn Curry") and not all_words_match(["pizzas"], "Prawn Curry")


@pytest.mark.parametrize("asked, same_as", [
    ({"q": "biryanis"}, {"q": "biryani"}),
    ({"q": "some biryani food please, order something"}, {"q": "biryani"}),
    ({"q": "spicy"}, {"min_spice": 3}),
    ({"q": "spicy", "max_spice": 2}, {"max_spice": 2}),  # a spice filter was given, so it wins
    ({"q": "spicy", "min_spice": 1}, {"min_spice": 1}),
    ({"q": "veg biryani"}, {"q": "biryani", "veg_only": True}),
    ({"q": "vegetarian"}, {"veg_only": True}),
])
def test_words_work_like_filters(client, asked, same_as):
    headers = user(client, city="Chennai")  # Bengaluru has no biryani
    first = search(client, headers, **asked)
    assert first["restaurants"] and first == search(client, headers, **same_as)


def test_prawns_finds_prawn_dishes(client):
    headers = user(client, city="Chennai")
    found = search(client, headers, q="prawns")
    assert found["restaurants"] and found == search(client, headers, q="prawn")


def test_jain_shows_only_jain_friendly_veg_dishes(client):
    body = search(client, user(client), q="jain")
    by_id = {d["id"]: d for _, d in open_dishes()}
    shown = [by_id[d["id"]] for r in body["restaurants"] for d in r["dishes"]]
    assert shown and all(d["veg_type"] == "veg" and d["jain_friendly"] for d in shown)


def test_other_words_must_still_match(client):
    assert search(client, user(client), q="spicy zzzz")["restaurants"] == []


# ---------- no 500s ----------

@pytest.mark.parametrize("too_big", [2**31, 10**30, 1e300])
def test_huge_max_total(client, too_big):
    token = new_token(client)
    ok(client, token, "add_to_cart", dish_id=DISH_A1["id"])
    headers = {"Authorization": f"Bearer {token}"}
    invalid(client.post("/api/orders/preview", headers=headers, json={"max_total": too_big}))
    if isinstance(too_big, int):
        assert call(client, token, "preview_order", max_total=too_big).is_error


def test_the_largest_max_total_still_works(client):
    token = new_token(client)
    ok(client, token, "add_to_cart", dish_id=DISH_A1["id"])
    assert ok(client, token, "preview_order", max_total=2**31 - 1)["budget_limit"] == 2**31 - 1


def test_null_characters_are_invalid_input(client):
    headers = user(client)
    email = f"null-{uuid.uuid4().hex}@example.com"
    invalid(client.put("/api/me", headers=headers, json={"address": "12 MG\x00Road"}))
    invalid(client.put("/api/me", headers=headers, json={"allergens": ["pea\x00nut"]}))
    invalid(client.post("/api/eval/token", json={"diet": "veg", "city": CITY, "allergens": ["a\x00"]}))
    invalid(client.post("/api/auth/signup", json={"email": "a\x00" + email, "password": PASSWORD}))
    invalid(client.post("/api/auth/signup", json={"email": email, "password": PASSWORD + "\x00"}))
    invalid(client.post("/api/auth/login", json={"email": "a\x00" + email, "password": PASSWORD}))
    invalid(client.post("/api/auth/login", json={"email": email, "password": "x\x00"}))
    invalid(client.post("/api/chat", headers=headers, json={"message": "hi\x00"}))


# ---------- profile location ----------

def me(client, headers):
    return client.get("/api/me", headers=headers).json()


def put(client, headers, **body):
    return client.put("/api/me", headers=headers, json=body)


def test_a_location_near_the_centre_is_saved(client):
    headers = user(client)
    before = me(client, headers)
    lat, lng = before["lat"] + 0.1, before["lng"]  # about 11 km
    assert put(client, headers, lat=lat, lng=lng).status_code == 200
    after = me(client, headers)
    assert (after["lat"], after["lng"], after["address"]) == (lat, lng, before["address"])
    assert put(client, headers, city=CITY).status_code == 200  # same city again: nothing is reset
    assert me(client, headers) == after


def test_bad_locations_are_refused(client):
    headers = user(client)
    before = me(client, headers)
    lat, lng = before["lat"], before["lng"]
    invalid(put(client, headers, lat=lat))
    invalid(put(client, headers, lng=lng))
    invalid(put(client, headers, lat=None, lng=None))
    invalid(put(client, headers, lat=lat + 1, lng=lng))  # about 111 km
    invalid(put(client, headers, lat=200, lng=lng))
    nan = client.put("/api/me", headers={**headers, "Content-Type": "application/json"}, content='{"lat": NaN, "lng": 1}')
    invalid(nan)
    assert me(client, headers) == before


def test_changing_city_without_an_address_clears_it(client):
    headers = user(client)
    assert put(client, headers, city="Mumbai").json()["address"] is None
    assert client.get("/api/restaurants", headers=headers).json()["error"]["code"] == "NO_ADDRESS"
    assert put(client, headers, city="Pune", address="5 FC Road").json()["address"] == "5 FC Road"


def test_the_location_is_checked_against_the_new_city(client):
    headers = user(client)
    pune = me(client, user(client, city="Pune"))
    response = put(client, headers, city="Pune", address="5 FC Road", lat=pune["lat"], lng=pune["lng"])
    assert response.status_code == 200 and response.json()["lat"] == pune["lat"]


# ---------- allergen words ----------

@pytest.mark.parametrize("allergen, words", [
    ("dairy", "lactose curd cheese butter cream yogurt"),
    ("tree_nut", "walnut pistachio hazelnut"),
    ("soy", "soybean soybeans tofu"),
    ("shellfish", "lobster"),
])
def test_new_allergen_words(allergen, words):
    for word in words.split():
        assert normalise_allergens([word.title()]) == ([allergen], []), word


# ---------- login limit ----------

def login(client, email, password="wrong password", ip="10.0.0.1"):
    return client.post("/api/auth/login", json={"email": email, "password": password},
                       headers={"X-Forwarded-For": ip})


def account(client):
    email = f"limit-{uuid.uuid4().hex[:12]}@example.com"
    assert client.post("/api/auth/signup", json={"email": email, "password": PASSWORD}).status_code == 201
    return email


def test_eleventh_try_is_rate_limited_even_with_the_right_password(client):
    email = account(client)
    assert [login(client, email).status_code for _ in range(10)] == [401] * 10
    blocked = login(client, email, PASSWORD)
    assert blocked.status_code == 429 and blocked.json()["error"]["code"] == "RATE_LIMITED"


def test_correct_logins_do_not_count(client):
    email = account(client)
    for _ in range(9):
        login(client, email)
    assert [login(client, email, PASSWORD).status_code for _ in range(5)] == [200] * 5
    assert login(client, email).status_code == 401  # the 10th failure
    assert login(client, email).status_code == 429


def test_a_faked_ip_does_not_get_more_tries_on_one_email(client):
    email = account(client)
    for i in range(10):
        login(client, email.upper(), ip=f"10.1.0.{i}")
    assert login(client, email, ip="10.9.9.9").status_code == 429


def test_one_ip_is_limited_across_emails(client):
    for i in range(10):
        login(client, f"nobody-{i}@example.com", ip="10.2.0.1")
    assert login(client, "someone-else@example.com", ip="10.2.0.1").status_code == 429
    assert login(client, "someone-else@example.com", ip="10.2.0.2").status_code == 401
