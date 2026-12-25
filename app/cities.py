"""City helpers. The list of cities comes from the restaurants in the database."""
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Restaurant

# Other names people use -> the name used in the data (compared in lower case).
CITY_ALIASES = {"bangalore": "bengaluru"}


def list_cities(session: Session) -> list[str]:
    return sorted(session.scalars(select(Restaurant.city).distinct()))


def find_city(session: Session, name: str) -> str | None:
    """Return the city name as stored in the data, or None if we do not serve it."""
    wanted = name.strip().casefold()
    wanted = CITY_ALIASES.get(wanted, wanted)
    for city in list_cities(session):
        if city.casefold() == wanted:
            return city
    return None


def city_centre(session: Session, city: str) -> tuple[float, float]:
    """Average position of the city's restaurants. Every user in a city gets the same point."""
    lat, lng = session.execute(
        select(func.avg(Restaurant.lat), func.avg(Restaurant.lng)).where(Restaurant.city == city)
    ).one()
    return float(lat), float(lng)
