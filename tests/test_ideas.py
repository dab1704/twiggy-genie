"""The three ideas on the empty chat screen: the time in India, the weather, and only food this user can have."""
from datetime import datetime

import httpx
import pytest

from app import ideas
from app.cities import city_centre

CITIES = ["Bengaluru", "Chennai", "Delhi", "Hyderabad", "Mumbai", "Pune"]
HOURS = [8, 13, 17, 20, 1]  # one hour inside each meal time


@pytest.fixture(autouse=True)
def no_real_weather(monkeypatch):
    """Tests never call Open-Meteo. By default the weather is mild."""
    ideas.saved.clear()
    monkeypatch.setattr(ideas, "fetch", lambda lat, lng: (27.0, 0.0))


def at_hour(monkeypatch, hour):
    monkeypatch.setattr(ideas, "now", lambda: datetime(2026, 12, 27, hour, 0, tzinfo=ideas.IST))


def login(client, **profile):
    body = {"diet": "nonveg", "allergens": [], "city": "Bengaluru", **profile}
    token = client.post("/api/eval/token", json=body).json()["token"]
    return {"Authorization": f"Bearer {token}"}


def found_by_search(client, headers, idea):
    """Does the normal search find this idea's food for this user?"""
    q, names = ideas.search_for(idea)
    found = client.get("/api/restaurants", params={"q": q, "limit": 20}, headers=headers).json()
    dishes = [d["name"].lower() for r in found["restaurants"] for d in r["dishes"]]
    return any(all(name in dish for name in names) for dish in dishes)


def test_login_needed(client):
    assert client.get("/api/ideas").status_code == 401


@pytest.mark.parametrize("hour, meal", [
    (5, "breakfast"), (10, "breakfast"), (11, "lunch"), (15, "lunch"), (16, "evening snack"), (18, "evening snack"),
    (19, "dinner"), (22, "dinner"), (23, "late night"), (0, "late night"), (4, "late night"),
])
def test_meal_time(hour, meal):
    assert ideas.meal_at(datetime(2026, 12, 27, hour, 0, tzinfo=ideas.IST)) == meal


@pytest.mark.parametrize("temperature, rain, kind", [
    (27, 0, None), (27, 1.2, "warm me up"), (16, 0, "warm me up"), (38, 0, "cool me down"), (38, 2, "warm me up"),
])
def test_what_the_weather_asks_for(temperature, rain, kind):
    assert ideas.kind_of(temperature, rain) == kind


def test_three_ideas_that_the_normal_search_finds(client, engine, monkeypatch):
    headers = login(client, diet="veg", allergens=["dairy"], city="Pune")
    for hour in HOURS:
        at_hour(monkeypatch, hour)
        got = client.get("/api/ideas", headers=headers).json()["ideas"]
        assert len(got) == 3 and len(set(got)) == 3
        assert all(found_by_search(client, headers, idea) for idea in got), got


@pytest.mark.parametrize("sky", [(27.0, 0.0), (15.0, 0.0), (39.0, 0.0)])
def test_bengaluru_never_gets_biryani(client, engine, monkeypatch, sky):
    monkeypatch.setattr(ideas, "fetch", lambda lat, lng: sky)
    headers = login(client)
    for hour in HOURS:
        at_hour(monkeypatch, hour)
        got = client.get("/api/ideas", headers=headers).json()["ideas"]
        assert got and not any("biryani" in idea.lower() for idea in got), got


def test_an_allergy_we_cannot_check_means_no_ideas(client, engine):
    assert client.get("/api/ideas", headers=login(client, allergens=["fish"])).json()["ideas"] == []


@pytest.mark.parametrize("sky, label, ideas_for_it", [
    ((24.0, 3.0), "warm me up", ideas.WARM), ((39.0, 0.0), "cool me down", ideas.COOL),
])
def test_the_weather_goes_first(client, engine, monkeypatch, sky, label, ideas_for_it):
    monkeypatch.setattr(ideas, "fetch", lambda lat, lng: sky)
    at_hour(monkeypatch, 13)
    got = client.get("/api/ideas", headers=login(client, city="Delhi")).json()
    assert got["weather"] == label and got["ideas"][0] in ideas_for_it


def test_ideas_still_come_when_the_weather_call_fails(client, engine, monkeypatch):
    def broken(lat, lng):
        raise httpx.ConnectTimeout("too slow")

    monkeypatch.setattr(ideas, "fetch", broken)
    response = client.get("/api/ideas", headers=login(client))
    assert response.status_code == 200
    assert response.json()["weather"] is None and len(response.json()["ideas"]) == 3


def test_only_the_city_centre_is_sent_and_it_is_kept_30_minutes(client, engine, monkeypatch):
    from sqlalchemy.orm import Session

    sent, clock = [], [1000.0]
    monkeypatch.setattr(ideas, "fetch", lambda lat, lng: sent.append((lat, lng)) or (27.0, 0.0))
    monkeypatch.setattr(ideas, "seconds", lambda: clock[0])
    with Session(engine) as session:
        centre = city_centre(session, "Chennai")
    headers = login(client, city="Chennai")
    own = {"lat": centre[0] + 0.05, "lng": centre[1] + 0.05}
    assert client.put("/api/me", json=own, headers=headers).status_code == 200

    client.get("/api/ideas", headers=headers)
    client.get("/api/ideas", headers=headers)
    assert sent == [centre]
    clock[0] += 31 * 60
    client.get("/api/ideas", headers=headers)
    assert sent == [centre, centre]


def test_the_weather_call_waits_two_seconds_at_most(monkeypatch):
    seen = {}

    def fake_get(url, **options):
        seen.update(options, url=url)
        return httpx.Response(200, json={"current": {"temperature_2m": 31.5, "precipitation": 0.4}}, request=httpx.Request("GET", url))

    monkeypatch.undo()  # this one test uses the real fetch, with a fake network
    monkeypatch.setattr(ideas.httpx, "get", fake_get)
    assert ideas.fetch(12.9, 77.6) == (31.5, 0.4)
    assert seen["timeout"] == 2 and seen["url"].startswith("https://api.open-meteo.com/")
    assert seen["params"]["latitude"] == 12.9 and seen["params"]["longitude"] == 77.6
