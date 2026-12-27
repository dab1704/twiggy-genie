"""Reading and cancelling orders. The REST routes call these, and the MCP tools will too.

Every query filters by the user, so someone else's order id is simply NOT_FOUND.
Orders are created in chunk 5 (place order).
"""
import os
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.errors import AppError
from app.ids import is_order_id
from app.models import Order, OrderItem, Restaurant, User
from app.order_status import CAN_CANCEL, minutes_left, order_status, timeline


def _fast_sim() -> bool:
    return os.environ.get("FAST_SIM") == "1"


def _status(order: Order, now: datetime) -> str:
    return order_status(order.placed_at, now, order.cancelled_at, _fast_sim())


def _summary(session: Session, order: Order, now: datetime) -> dict:
    restaurant = session.get(Restaurant, order.restaurant_id)
    return {
        "id": order.id,
        "status": _status(order, now),
        "restaurant": {"id": restaurant.id, "name": restaurant.name},
        "total": order.total,
        "placed_at": order.placed_at,
        "eta_min": order.eta_minutes,  # the real prep + travel time
        "minutes_left": minutes_left(order.placed_at, now, order.eta_minutes, order.cancelled_at, _fast_sim()),
        "status_is_simulated": True,  # the status follows the demo clock in order_status.py
    }


def _detail(session: Session, order: Order, now: datetime) -> dict:
    items = session.scalars(select(OrderItem).where(OrderItem.order_id == order.id).order_by(OrderItem.id))
    status = _status(order, now)
    return {
        **_summary(session, order, now),
        "items": [
            {
                "dish_id": i.dish_id,
                "name": i.name,
                "unit_price": i.unit_price,
                "quantity": i.quantity,
                "line_total": i.unit_price * i.quantity,
            }
            for i in items
        ],
        "eta": {"prep_min": order.prep_minutes, "travel_min": order.travel_minutes, "eta_min": order.eta_minutes},
        "delivery_address": order.delivery_address,
        "cancelled_at": order.cancelled_at,
        "can_cancel": status in CAN_CANCEL,
        "timeline": timeline(order.placed_at, now, order.cancelled_at, _fast_sim()),
    }


def list_orders(session: Session, user: User) -> dict:
    now = datetime.now(timezone.utc)
    orders = session.scalars(select(Order).where(Order.user_id == user.id).order_by(Order.placed_at.desc(), Order.id.desc()))
    return {"orders": [_summary(session, o, now) for o in orders]}


def get_order(session: Session, user: User, order_id: int) -> dict:
    order = None
    if is_order_id(order_id):  # a huge number would crash the database, so it is simply "not found"
        order = session.scalar(select(Order).where(Order.id == order_id, Order.user_id == user.id))
    if order is None:
        raise AppError("NOT_FOUND", "Order not found")
    return _detail(session, order, datetime.now(timezone.utc))


def cancel_order(session: Session, user: User, order_id: int) -> dict:
    """Cancel while PLACED or ACCEPTED. The row is locked so a double cancel cannot both succeed."""
    order = None
    if is_order_id(order_id):
        order = session.scalar(select(Order).where(Order.id == order_id, Order.user_id == user.id).with_for_update())
    if order is None:
        raise AppError("NOT_FOUND", "Order not found")
    now = datetime.now(timezone.utc)
    status = _status(order, now)
    if status not in CAN_CANCEL:
        session.rollback()
        raise AppError("CANNOT_CANCEL", f"This order is {status} and can no longer be cancelled")
    order.cancelled_at = now
    session.commit()
    return _detail(session, order, now)
