"""GET /api/ideas: three things to tap on the empty chat screen. They fit the time, the weather and your rules.

No AI here. An idea is shown only if the normal search finds that food for this user right now.
"""
import time
from datetime import datetime, timedelta, timezone

import httpx
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.auth import current_user
from app.catalog import require_location, search_restaurants
from app.cities import city_centre
from app.db import get_session
from app.models import User
from app.options import wish

router = APIRouter(prefix="/api")

IST = timezone(timedelta(hours=5, minutes=30))  # India has no summer time, so this is always right
MEALS = {
    "breakfast": ["Idli for breakfast", "Masala dosa", "Rava upma", "Medu vada", "Aloo paratha"],
    "lunch": ["Biryani for lunch", "Dal makhani", "Jeera rice", "Lemon rice", "Quinoa salad"],
    "evening snack": ["Pani puri", "Vada pav", "Bhel puri", "Pav bhaji", "Something sweet"],
    "dinner": ["Biryani for dinner", "Paneer butter masala", "Dal makhani", "Noodles", "Something sweet"],
    "late night": ["Something sweet", "Noodles", "Fried rice", "Kathi roll"],
}
WARM = ["Something spicy", "Noodles", "Idli sambar"]  # for rain or cold
COOL = ["Fruit custard", "Sprouts chaat", "Something healthy"]  # for a very hot day
ANY = ["Something sweet", "Something spicy", "Something healthy", "South Indian food", "Chinese food"]
KEEP_SECONDS = 30 * 60

saved: dict[str, tuple[float, str | None]] = {}  # city -> (ask again after, what the weather asks for)
seconds = time.monotonic  # tests replace this


def now() -> datetime:
    """The time in India."""
    return datetime.now(IST)


def meal_at(moment: datetime) -> str:
    """Which meal it is at this hour."""
    for starts, meal in ((23, "late night"), (19, "dinner"), (16, "evening snack"), (11, "lunch"), (5, "breakfast")):
        if moment.hour >= starts:
            return meal
    return "late night"  # midnight to 5


def kind_of(temperature: float, rain: float) -> str | None:
    """Rain or cold asks for hot food, a very hot day for light food."""
    if rain > 0 or temperature <= 20:
        return "warm me up"
    return "cool me down" if temperature >= 33 else None


def fetch(lat: float, lng: float) -> tuple[float, float]:
    """Ask Open-Meteo (free, no key) for the temperature and rain at one point."""
    params = {"latitude": lat, "longitude": lng, "current": "temperature_2m,precipitation"}
    response = httpx.get("https://api.open-meteo.com/v1/forecast", params=params, timeout=2)
    response.raise_for_status()
    current = response.json()["current"]
    return current["temperature_2m"], current["precipitation"]


def weather_for(city: str, lat: float, lng: float) -> str | None:
    """The city's weather, remembered for 30 minutes. None if mild, or if the call failed."""
    if city not in saved or seconds() >= saved[city][0]:
        try:
            kind = kind_of(*fetch(lat, lng))
        except Exception:  # no weather is fine: we still have the time of day
            kind = None
        saved[city] = (seconds() + KEEP_SECONDS, kind)
    return saved[city][1]


def search_for(idea: str) -> tuple[str, list[str]]:
    """What a tap on this idea searches for, read the same way as a typed message."""
    wanted = wish(idea)
    return wanted["q"], wanted["names"]


@router.get("/ideas")
def get_ideas(user: User = Depends(current_user), session: Session = Depends(get_session)):
    """Up to three ideas: at most two for the weather, the rest for the time of day."""
    require_location(user)
    sky = weather_for(user.city, *city_centre(session, user.city))  # the city's centre, never the user's address
    meal = meal_at(now())
    for_sky = {"warm me up": WARM, "cool me down": COOL}.get(sky, [])
    ideas: list[str] = []
    for idea in [*for_sky, *MEALS[meal], *ANY]:
        if len(ideas) == 3:
            break
        if idea in ideas or (idea in for_sky and len(ideas) == 2):
            continue
        q, names = search_for(idea)
        found = search_restaurants(session, user, q=q, limit=20)  # open now, and safe for this user
        # "biryani" must be in a dish's own name: a biryani house's sweets do not count.
        if any(all(n in d["name"].lower() for n in names) for r in found["restaurants"] for d in r["dishes"]):
            ideas.append(idea)
    return {"ideas": ideas, "meal": meal, "weather": sky}
