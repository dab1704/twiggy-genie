"""Search and menu endpoints. The logged-in user always comes from the token."""
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.auth import current_user
from app.catalog import get_menu, search_restaurants
from app.db import get_session
from app.models import User

router = APIRouter(prefix="/api")


@router.get("/restaurants")
def list_restaurants(
    q: Annotated[str | None, Query(max_length=100)] = None,
    restaurant_name: Annotated[str | None, Query(max_length=100)] = None,
    cuisine: Annotated[str | None, Query(max_length=100)] = None,
    veg_only: bool = False,
    max_price: Annotated[int | None, Query(ge=0)] = None,
    min_rating: Annotated[float | None, Query(ge=0, le=5)] = None,
    max_eta_min: Annotated[int | None, Query(ge=0)] = None,
    min_spice: Annotated[int | None, Query(ge=0, le=5)] = None,
    max_spice: Annotated[int | None, Query(ge=0, le=5)] = None,
    include_closed: bool = False,
    sort: Literal["distance", "eta", "rating", "price"] = "distance",
    limit: Annotated[int, Query(ge=1, le=20)] = 10,
    user: User = Depends(current_user),
    session: Session = Depends(get_session),
):
    return search_restaurants(
        session, user, q=q, restaurant_name=restaurant_name, cuisine=cuisine, veg_only=veg_only,
        max_price=max_price, min_rating=min_rating, max_eta_min=max_eta_min, min_spice=min_spice,
        max_spice=max_spice, include_closed=include_closed, sort=sort, limit=limit,
    )


@router.get("/restaurants/{restaurant_id}/menu")
def restaurant_menu(restaurant_id: str, user: User = Depends(current_user), session: Session = Depends(get_session)):
    return get_menu(session, user, restaurant_id)
