"""Order endpoints (read and cancel). The logged-in user always comes from the token."""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app import orders as order_logic
from app.auth import current_user
from app.db import get_session
from app.models import User

router = APIRouter(prefix="/api")


@router.get("/orders")
def get_orders(user: User = Depends(current_user), session: Session = Depends(get_session)):
    return order_logic.list_orders(session, user)


@router.get("/orders/{order_id}")
def get_one_order(order_id: int, user: User = Depends(current_user), session: Session = Depends(get_session)):
    return order_logic.get_order(session, user, order_id)


@router.post("/orders/{order_id}/cancel")
def cancel_one_order(order_id: int, user: User = Depends(current_user), session: Session = Depends(get_session)):
    return order_logic.cancel_order(session, user, order_id)
