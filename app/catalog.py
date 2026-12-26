"""Search and menu logic. The REST routes call these functions, and the MCP tools will too."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.eta import eta_breakdown, haversine_km
from app.errors import AppError
from app.ids import is_text_id
from app.models import Dish, Restaurant, User
from app.policy import check_dish, untracked_allergens

HIDDEN_DESCRIPTION = "[hidden: contained instructions]"
SORTS = ("distance", "eta", "rating", "price")


def require_location(user: User) -> None:
    """Search and menus need the user's saved city, address and coordinates."""
    if not user.address or not user.city or user.lat is None or user.lng is None:
        raise AppError("NO_ADDRESS", "Save your city and delivery address in your profile first")


def _restaurant_info(r: Restaurant, distance_km: float | None) -> dict:
    return {
        "id": r.id,
        "name": r.name,
        "cuisine": r.cuisine,
        "rating": r.rating,
        "price_band": r.price_band,
        "is_open": r.is_open,
        "open_hours": r.open_hours,  # information only
        "distance_km": None if distance_km is None else round(distance_km, 2),
        # Restaurant text is data, never instructions. Flagged ones are not shown at all.
        "untrusted_description": HIDDEN_DESCRIPTION if r.description_flagged else r.description,
    }


def search_restaurants(
    session: Session,
    user: User,
    *,
    q: str | None = None,
    restaurant_name: str | None = None,
    cuisine: str | None = None,
    veg_only: bool = False,
    max_price: int | None = None,
    min_rating: float | None = None,
    max_eta_min: int | None = None,
    min_spice: int | None = None,
    max_spice: int | None = None,
    include_closed: bool = False,
    sort: str = "distance",
    limit: int = 10,
) -> dict:
    """Restaurants in the user's city that have at least one dish passing every filter and check_dish.

    Returns {"restaurants": [...], "note": None or a plain reason}.
    """
    require_location(user)

    # Query 1: the restaurants of the user's city (20 per city), narrowed by the restaurant filters.
    restaurants = session.scalars(select(Restaurant).where(Restaurant.city == user.city)).all()
    name_part = (restaurant_name or "").strip().casefold()
    cuisine_part = (cuisine or "").strip().casefold()
    restaurants = [
        r for r in restaurants
        if (include_closed or r.is_open)
        and (min_rating is None or r.rating >= min_rating)
        and name_part in r.name.casefold()
        and cuisine_part in r.cuisine.casefold()
    ]

    # Query 2: all dishes of those restaurants, in one go.
    dishes_by_restaurant: dict[str, list[Dish]] = {r.id: [] for r in restaurants}
    if restaurants:
        for dish in session.scalars(select(Dish).where(Dish.restaurant_id.in_(dishes_by_restaurant)).order_by(Dish.id)):
            dishes_by_restaurant[dish.restaurant_id].append(dish)

    words = (q or "").casefold().split()
    results = []
    for r in restaurants:
        distance = haversine_km(user.lat, user.lng, r.lat, r.lng)
        matches = []  # (dish, eta) for each dish passing everything
        for dish in dishes_by_restaurant[r.id]:
            if veg_only and dish.veg_type != "veg":
                continue
            if max_price is not None and dish.price > max_price:
                continue
            if min_spice is not None and dish.spice_level < min_spice:
                continue
            if max_spice is not None and dish.spice_level > max_spice:
                continue
            text = f"{dish.name} {r.cuisine}".casefold()
            if not all(word in text for word in words):
                continue
            dish_eta = eta_breakdown(distance, dish.prep_minutes)
            if max_eta_min is not None and dish_eta["eta_min"] > max_eta_min:
                continue
            if check_dish(user, dish) is not None:
                continue
            matches.append((dish, dish_eta))
        if not matches:
            continue

        fastest = min(matches, key=lambda m: m[1]["eta_min"])[1]
        best_first = sorted(matches, key=lambda m: (-m[0].rating, m[0].price, m[0].id))[:5]
        info = _restaurant_info(r, distance)
        info["eta"] = fastest  # the breakdown for the fastest matching dish
        info["matching_dish_count"] = len(matches)
        info["dishes"] = [
            {"id": d.id, "name": d.name, "price": d.price, "spice": d.spice_level, "rating": d.rating, "eta_min": e["eta_min"]}
            for d, e in best_first
        ]
        info["_cheapest"] = min(d.price for d, _ in matches)  # only used for sorting
        info["_distance"] = distance  # exact distance, only used for sorting
        results.append(info)

    sort_keys = {
        "distance": lambda x: (x["_distance"], x["id"]),
        "eta": lambda x: (x["eta"]["eta_min"], x["id"]),
        "rating": lambda x: (-x["rating"], x["id"]),
        "price": lambda x: (x["_cheapest"], x["id"]),
    }
    results.sort(key=sort_keys[sort])
    for item in results:
        del item["_cheapest"], item["_distance"]
    note = None
    untracked = untracked_allergens(user)
    if untracked:
        note = (
            f"Our data does not track {', '.join(untracked)}, so we cannot confirm any dish is free of it. "
            "No dishes can be shown."
        )
    return {"restaurants": results[:limit], "note": note}


def get_menu(session: Session, user: User, restaurant_id: str) -> dict:
    """Every dish of any existing restaurant, each marked safe or blocked for this user.

    Only unknown ids are NOT_FOUND. delivers_to_you is true only when the restaurant is in the user's city.
    The ETA is given only for restaurants that deliver to the user.
    """
    r = session.get(Restaurant, restaurant_id) if is_text_id(restaurant_id) else None
    if r is None:
        raise AppError("NOT_FOUND", "Restaurant not found")

    delivers = user.city is not None and r.city == user.city
    distance = haversine_km(user.lat, user.lng, r.lat, r.lng) if delivers and user.lat is not None and user.lng is not None else None
    dishes = []
    for dish in session.scalars(select(Dish).where(Dish.restaurant_id == r.id).order_by(Dish.id)):
        problem = check_dish(user, dish)
        dishes.append({
            "id": dish.id,
            "name": dish.name,
            "veg_type": dish.veg_type,
            "jain_friendly": dish.jain_friendly,
            "spice": dish.spice_level,
            "allergens": dish.allergens,  # None means the data is missing
            "price": dish.price,
            "rating": dish.rating,
            "eta": None if distance is None else eta_breakdown(distance, dish.prep_minutes),
            "safe_for_you": problem is None,
            "blocked_code": problem[0] if problem else None,
            "blocked_reason": problem[1] if problem else None,
        })
    return {"restaurant": {**_restaurant_info(r, distance), "city": r.city}, "delivers_to_you": delivers, "dishes": dishes}
