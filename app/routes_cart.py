"""Cart endpoints. The logged-in user always comes from the token."""
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app import cart as cart_logic
from app.auth import current_user
from app.db import get_session
from app.models import User

router = APIRouter(prefix="/api")


# quantity is accepted as any JSON value on purpose: cart.py refuses bad ones with QUANTITY_INVALID.
class AddItemBody(BaseModel):
    dish_id: str = Field(max_length=20)
    quantity: Any = 1


class SetQuantityBody(BaseModel):
    quantity: Any


@router.get("/cart")
def get_cart(user: User = Depends(current_user), session: Session = Depends(get_session)):
    return cart_logic.view_cart(session, user)


@router.delete("/cart")
def delete_cart(user: User = Depends(current_user), session: Session = Depends(get_session)):
    return cart_logic.clear_cart(session, user)


@router.post("/cart/items")
def add_cart_item(body: AddItemBody, user: User = Depends(current_user), session: Session = Depends(get_session)):
    return cart_logic.add_item(session, user, body.dish_id, body.quantity)


@router.put("/cart/items/{dish_id}")
def set_cart_item(
    dish_id: str, body: SetQuantityBody, user: User = Depends(current_user), session: Session = Depends(get_session)
):
    return cart_logic.set_quantity(session, user, dish_id, body.quantity)
