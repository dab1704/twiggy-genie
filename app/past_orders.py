"""Genie's memory of past orders: "my usual" and "repeat my last order". Code only, no AI.

It only remembers WHAT the user ordered. Whether they can have it today is checked again from the start:
the dishes go through the normal add_to_cart tool (open? diet? allergies?), then a normal preview, then their yes.
"""
import re
from collections import Counter

from sqlalchemy import select

from app import genie_store
from app.models import Order, OrderItem

LOOK_BACK = 30  # orders
_START = r"(?:(?:please|bhai|genie|hi|hey) )*(?:(?:i want|i will have|ill have|get me|give me|order|add|can i get|can i have) )?"
_END = r"(?: (?:please|order karo|order kar do|kar do|de do|chahiye|mangao|mangwa do|again))*"
_USUAL = re.compile(rf"{_START}(?:(?:my|the|mera|meri|apna) )?usual(?: (?:order|one|dish|food|wala))?{_END}")
_REPEAT = re.compile(
    r"(?:please )?(?:(?:repeat|reorder|re-order) (?:my |the )?(?:last|previous|past) order|(?:order )?(?:the )?same as (?:last time|before)"
    r"|order (?:the )?same (?:thing )?(?:again|as last time)|reorder|order again|same again|(?:mera )?(?:pichla|last) (?:wala )?order (?:phir se|dobara)(?: kar do| karo)?)(?: please)?"
)


def wants(message: str) -> str | None:
    """"usual", "repeat" or None. The WHOLE message must match, so "where is my last order" is not a repeat."""
    text = " ".join(re.sub(r"[.,!?'’₹]", "", message.lower()).split())
    if _USUAL.fullmatch(text):
        return "usual"
    return "repeat" if _REPEAT.fullmatch(text) else None


@genie_store.in_worker_thread
def remember(user_id: int, which: str) -> list[dict]:
    """The dishes to offer again: [{dish_id, name, quantity, price, times}]. Cancelled orders do not count."""
    with genie_store.open_session() as session:
        orders = session.scalars(
            select(Order.id).where(Order.user_id == user_id, Order.cancelled_at.is_(None)).order_by(Order.id.desc()).limit(LOOK_BACK)
        ).all()
        if not orders:
            return []
        lines = session.scalars(select(OrderItem).where(OrderItem.order_id.in_(orders)).order_by(OrderItem.order_id.desc(), OrderItem.id)).all()
    times = Counter(line.dish_id for line in lines)  # a dish is in an order at most once
    if which == "repeat":
        chosen = [line for line in lines if line.order_id == orders[0]]
    else:  # the dish that is in the most orders; if two are equal, the one ordered most recently
        chosen = [max(lines, key=lambda line: (times[line.dish_id], line.order_id, -line.id))]
    return [{"dish_id": c.dish_id, "name": c.name, "quantity": c.quantity, "price": c.unit_price, "times": times[c.dish_id]} for c in chosen]
