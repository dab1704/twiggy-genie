"""Order with friends. Friends only SUGGEST dishes through a shared link. The host decides.

Nothing here previews or places an order. The one way into the cart is the host pressing Add,
which calls the normal cart.add_item, so every normal check runs again.
"""
import secrets
from datetime import timedelta
from types import SimpleNamespace
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import AfterValidator, BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app import cart as cart_logic
from app.auth import current_user, hash_token
from app.catalog import require_location
from app.db import get_session
from app.errors import AppError
from app.ids import is_order_id, is_text_id
from app.models import Dish, GroupLink, GroupSuggestion, Restaurant, User, now_utc
from app.policy import check_dish
from app.rate_limit import RateLimiter
from app.routes_auth import Allergens, Diet, _caller_ip
from app.text_checks import SafeText

router = APIRouter(prefix="/api/group")

LINK_LIFETIME = timedelta(hours=2)
MAX_SUGGESTIONS = 20  # for each link
limiter = RateLimiter(limit=120, window_seconds=600)  # public routes: per address, and per link


def _clean_name(value: str) -> str:
    """Drop line breaks and invisible characters, then allow 1 to 30 letters."""
    name = " ".join("".join(c if c.isprintable() else " " for c in value).split())
    if not 1 <= len(name) <= 30:
        raise ValueError("must be 1 to 30 characters")
    return name


class NewLink(BaseModel):
    """The restaurant the host picked."""
    restaurant_id: str = Field(max_length=20)


class Friend(BaseModel):
    """What a friend cannot eat. It is used for this one answer and never saved."""
    diet: Diet
    allergens: Allergens = []


class Suggestion(Friend):
    """A friend's limits, their name and the dish they want."""
    name: Annotated[SafeText, AfterValidator(_clean_name)]
    dish_id: str = Field(max_length=20)


# ---------- the host (login needed) ----------

def _my_link(session: Session, host: User) -> GroupLink | None:
    """The host's newest link that is not closed."""
    return session.scalar(
        select(GroupLink).where(GroupLink.host_id == host.id, GroupLink.closed_at.is_(None)).order_by(GroupLink.id.desc()).limit(1)
    )


def _close_links(session: Session, host: User) -> None:
    """Close every open link of this host."""
    session.execute(update(GroupLink).where(GroupLink.host_id == host.id, GroupLink.closed_at.is_(None)).values(closed_at=now_utc()))


@router.post("")
def make_link(body: NewLink, host: User = Depends(current_user), session: Session = Depends(get_session)):
    """Make a new link for one open restaurant in the host's city. The old link stops working."""
    require_location(host)
    place = session.get(Restaurant, body.restaurant_id) if is_text_id(body.restaurant_id) else None
    if place is None:
        raise AppError("NOT_FOUND", "Restaurant not found")
    if place.city != host.city:
        raise AppError("OUT_OF_AREA", f"{place.name} does not deliver to {host.city}")
    if not place.is_open:
        raise AppError("RESTAURANT_CLOSED", f"{place.name} is closed right now")
    session.scalar(select(User.id).where(User.id == host.id).with_for_update())  # so two clicks leave one link
    _close_links(session, host)
    code = secrets.token_urlsafe(24)  # 192 random bits, shown once
    link = GroupLink(code_hash=hash_token(code), host_id=host.id, restaurant_id=place.id, expires_at=now_utc() + LINK_LIFETIME)
    session.add(link)
    session.commit()
    return {"id": link.id, "code": code}


@router.get("")
def my_group(host: User = Depends(current_user), session: Session = Depends(get_session)):
    """The host's link and what friends suggested."""
    link = _my_link(session, host)
    if link is None:
        return {"group": None}
    place = session.get(Restaurant, link.restaurant_id)
    rows = session.execute(
        select(GroupSuggestion, Dish).join(Dish, Dish.id == GroupSuggestion.dish_id)
        .where(GroupSuggestion.link_id == link.id, GroupSuggestion.status != "removed").order_by(GroupSuggestion.id)
    ).all()
    return {"group": {
        "id": link.id,
        "restaurant": {"id": place.id, "name": place.name},
        "expires_at": link.expires_at,
        "link_open": link.expires_at > now_utc(),
        "suggestions": [{"id": s.id, "name": s.name, "dish": d.name, "price": d.price, "status": s.status} for s, d in rows],
    }}


@router.delete("")
def close_link(host: User = Depends(current_user), session: Session = Depends(get_session)):
    """The link stops working at once."""
    _close_links(session, host)
    session.commit()
    return {"group": None}


@router.post("/suggestions/{number}/{action}")
def decide(number: int, action: Literal["add", "remove"], host: User = Depends(current_user), session: Session = Depends(get_session)):
    """The host adds or removes one suggestion. Returns the cart."""
    link = _my_link(session, host)
    row = session.get(GroupSuggestion, number) if is_order_id(number) else None
    if link is None or row is None or row.link_id != link.id:
        raise AppError("NOT_FOUND", "Suggestion not found")
    dish_id = row.dish_id
    # Change "waiting" in one step. A second click finds nothing to change, so the dish is added once.
    claimed = session.execute(
        update(GroupSuggestion).where(GroupSuggestion.id == number, GroupSuggestion.status == "waiting")
        .values(status="added" if action == "add" else "removed")
    ).rowcount
    session.commit()
    if claimed and action == "add":
        try:
            return cart_logic.add_item(session, host, dish_id, 1)
        except Exception:  # the cart said no: put the suggestion back and show the cart's reason
            session.rollback()
            session.execute(update(GroupSuggestion).where(GroupSuggestion.id == number).values(status="waiting"))
            session.commit()
            raise
    return cart_logic.view_cart(session, host)


# ---------- friends (no login, only the code) ----------

def _open_link(session: Session, request: Request, code: str) -> tuple[GroupLink, Restaurant, User]:
    """Check the rate limit and the code. Wrong, expired and closed codes all get the same answer."""
    code_hash = hash_token(code)
    if not limiter.allow(f"ip:{_caller_ip(request)}", f"link:{code_hash}"):
        raise AppError("RATE_LIMITED", "Too many tries. Wait a few minutes")
    link = session.scalar(select(GroupLink).where(
        GroupLink.code_hash == code_hash, GroupLink.closed_at.is_(None), GroupLink.expires_at > now_utc()
    ))
    if link is None:
        raise AppError("NOT_FOUND", "This link does not work any more. Ask your friend for a new one")
    place = session.get(Restaurant, link.restaurant_id)
    return link, place, session.get(User, link.host_id)


def _dishes_for_both(session: Session, place: Restaurant, host: User, friend: Friend) -> list[Dish]:
    """Dishes that pass check_dish for the friend AND the host. Nobody learns who hid the rest."""
    if not place.is_open:
        raise AppError("RESTAURANT_CLOSED", "This restaurant is closed right now")
    limits = SimpleNamespace(diet=friend.diet, allergens=friend.allergens)
    dishes = session.scalars(select(Dish).where(Dish.restaurant_id == place.id).order_by(Dish.id))
    return [d for d in dishes if check_dish(limits, d) is None and check_dish(host, d) is None]


@router.get("/{code}")
def link_info(code: str, request: Request, session: Session = Depends(get_session)):
    """What a friend sees first: only the restaurant and when the link ends."""
    link, place, _ = _open_link(session, request, code)
    return {"restaurant": place.name, "cuisine": place.cuisine, "expires_at": link.expires_at}


@router.post("/{code}/menu")
def friend_menu(code: str, body: Friend, request: Request, session: Session = Depends(get_session)):
    """The dishes this friend can suggest."""
    _, place, host = _open_link(session, request, code)
    dishes = _dishes_for_both(session, place, host, body)
    return {
        "restaurant": place.name,
        "dishes": [{"id": d.id, "name": d.name, "price": d.price, "veg_type": d.veg_type, "spice": d.spice_level} for d in dishes],
    }


@router.post("/{code}/suggest")
def suggest(code: str, body: Suggestion, request: Request, session: Session = Depends(get_session)):
    """Save one suggestion. The dish is checked again here. The cart is not touched."""
    link, place, host = _open_link(session, request, code)
    dish = next((d for d in _dishes_for_both(session, place, host, body) if d.id == body.dish_id), None)
    if dish is None:
        raise AppError("NOT_FOUND", "That dish is not on this list")
    session.scalar(select(GroupLink.id).where(GroupLink.id == link.id).with_for_update())  # one at a time, so the limit holds
    mine = GroupSuggestion.link_id == link.id
    same = session.scalar(select(GroupSuggestion.id).where(
        mine, GroupSuggestion.name == body.name, GroupSuggestion.dish_id == dish.id, GroupSuggestion.status == "waiting"
    ))
    if same is None:
        if session.scalar(select(func.count(GroupSuggestion.id)).where(mine)) >= MAX_SUGGESTIONS:
            raise AppError("INVALID_INPUT", f"This link already has {MAX_SUGGESTIONS} suggestions")
        session.add(GroupSuggestion(link_id=link.id, name=body.name, dish_id=dish.id))
    session.commit()
    return {"suggested": dish.name}
