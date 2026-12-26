"""Preview and place order. The REST routes call these, and the MCP tools will too.

The AI is never trusted: place_order only works with a confirmation id that preview_order made
in code, for this user, for this exact cart, within 10 minutes.
All food-safety, closed-restaurant and area rules come from cart.view_cart (which uses policy.py).
Nothing is copied here.
"""
import hashlib
import hmac
import json
import secrets
from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app import cart as cart_logic
from app import orders as order_logic
from app.catalog import require_location
from app.errors import AppError
from app.ids import is_text_id
from app.models import Confirmation, Order, OrderItem, User, now_utc

CONFIRMATION_LIFETIME = timedelta(minutes=10)
HIGH_VALUE_LIMIT = 2000  # rupees: a total ABOVE this needs high_value_confirmed
MAX_TOTAL = 2**31 - 1  # the largest number the database column holds

# What to tell the user to do next, for each problem that view_cart can report.
NEXT_STEP = {
    "RESTAURANT_CLOSED": "Clear your cart and choose a restaurant that is open.",
    "OUT_OF_AREA": "Clear your cart and choose a restaurant in your city.",
    "NO_ADDRESS": "Save your city and delivery address in your profile, then preview again.",
    "DIET_CONFLICT": "Remove that dish from your cart, then preview again.",
    "ALLERGEN_CONFLICT": "Remove that dish from your cart, then preview again.",
}
UNKNOWN_ID = "We do not recognise this confirmation id. Preview your order again to get a new one."


# ---------- small helpers ----------

def _need_bool(name: str, value) -> bool:
    """Flags must be real true/false. The text "true" or the number 1 is refused."""
    if not isinstance(value, bool):
        raise AppError("INVALID_INPUT", f"{name} must be true or false (a real boolean, not text or a number)")
    return value


def _check_max_total(max_total) -> int | None:
    if max_total is None:
        return None
    if isinstance(max_total, float) and max_total.is_integer():
        max_total = int(max_total)
    if isinstance(max_total, bool) or not isinstance(max_total, int) or not 1 <= max_total <= MAX_TOTAL:
        raise AppError("INVALID_INPUT", "max_total must be a whole number of rupees, from 1 to 2147483647. Send it again, or leave it out.")
    return max_total


def _lower_limit(*limits: int | None) -> int | None:
    """The lowest limit that exists. A missing limit (None) is ignored. None if there is no limit at all."""
    present = [limit for limit in limits if limit is not None]
    return min(present) if present else None


def cart_hash(user: User, view: dict) -> str:
    """A fingerprint of everything the user was shown: restaurant, dishes, quantities, prices, address."""
    exact = {
        "restaurant": view["restaurant"]["id"] if view["restaurant"] else None,
        "items": sorted([i["dish_id"], i["quantity"], i["unit_price"]] for i in view["items"]),
        "address": [user.address, user.lat, user.lng],
    }
    return hashlib.sha256(json.dumps(exact, sort_keys=True).encode()).hexdigest()


def _refuse_if_problem(view: dict) -> None:
    """Re-check every rule, using the same check the cart uses. Raises the first problem found."""
    if not view["items"]:
        raise AppError("NOT_FOUND", "Your cart is empty. Add a dish to your cart first.")
    if view["problems"]:
        problem = view["problems"][0]
        raise AppError(problem["code"], f"{problem['message']} {NEXT_STEP[problem['code']]}")


def _refresh(session: Session) -> None:
    """After taking the lock, forget cached rows so everything below is read fresh from the database."""
    session.expire_all()


# ---------- preview ----------

def preview_order(session: Session, user: User, max_total=None) -> dict:
    max_total = _check_max_total(max_total)
    try:
        require_location(user)
        cart = cart_logic.lock_cart(session, user)
        _refresh(session)
        view = cart_logic.view_cart(session, user)
        _refuse_if_problem(view)

        total = view["total"]
        limit = _lower_limit(user.budget, max_total)
        now = now_utc()

        # A new preview cancels this user's older unused ids.
        session.execute(
            update(Confirmation)
            .where(Confirmation.user_id == user.id, Confirmation.used_at.is_(None), Confirmation.cancelled_at.is_(None))
            .values(cancelled_at=now)
        )
        confirmation = Confirmation(
            id=secrets.token_urlsafe(32),
            user_id=user.id,
            cart_hash=cart_hash(user, view),
            total=total,
            budget_limit=limit,
            created_at=now,
            expires_at=now + CONFIRMATION_LIFETIME,
        )
        session.add(confirmation)
        session.commit()
    except BaseException:
        session.rollback()
        raise

    return {
        "restaurant": view["restaurant"],
        "items": view["items"],
        "total": total,
        "delivery_address": user.address,
        "eta": view["eta"],
        "budget_limit": limit,
        "needs_budget_confirmation": limit is not None and total > limit,
        "needs_high_value_confirmation": total > HIGH_VALUE_LIMIT,
        "confirmation_id": confirmation.id,
        "expires_at": confirmation.expires_at,
    }


# ---------- place order ----------

def _find_confirmation(session: Session, user: User, confirmation_id) -> Confirmation:
    """Lock the confirmation row. Unknown ids and other users' ids give the same answer."""
    found = None
    if is_text_id(confirmation_id):
        found = session.scalar(
            select(Confirmation).where(Confirmation.id == confirmation_id, Confirmation.user_id == user.id).with_for_update()
        )
    if found is None:
        raise AppError("CONFIRMATION_INVALID", UNKNOWN_ID)
    return found


def _confirm_flags(total: int, limit: int | None, budget_confirmed: bool, high_value_confirmed: bool) -> None:
    """Both flags can be needed at once. Then both must be true."""
    needs = []
    if limit is not None and total > limit and not budget_confirmed:
        needs.append(f"budget_confirmed=true (the total Rs {total} is over your limit of Rs {limit})")
    if total > HIGH_VALUE_LIMIT and not high_value_confirmed:
        needs.append(f"high_value_confirmed=true (the total Rs {total} is above Rs {HIGH_VALUE_LIMIT})")
    if not needs:
        return
    code = "OVER_BUDGET" if needs[0].startswith("budget") else "HIGH_VALUE_NEEDS_CONFIRMATION"
    raise AppError(code, "Ask the user to confirm, then send again with " + " and ".join(needs) + ".")


def _save_order(session: Session, user: User, confirmation: Confirmation, view: dict) -> Order:
    """Copy names and prices into a new order. Nothing is committed here."""
    eta = view["eta"]
    order = Order(
        user_id=user.id,
        restaurant_id=view["restaurant"]["id"],
        confirmation_id=confirmation.id,
        total=view["total"],
        placed_at=now_utc(),
        delivery_address=user.address,
        delivery_lat=user.lat,
        delivery_lng=user.lng,
        prep_minutes=eta["prep_min"],
        travel_minutes=eta["travel_min"],
        eta_minutes=eta["eta_min"],
    )
    session.add(order)
    session.flush()  # gives the order its id
    for item in view["items"]:
        session.add(OrderItem(
            order_id=order.id, dish_id=item["dish_id"], name=item["name"],
            unit_price=item["unit_price"], quantity=item["quantity"],
        ))
    return order


def place_order(session: Session, user: User, confirmation_id, budget_confirmed=False, high_value_confirmed=False) -> dict:
    budget_confirmed = _need_bool("budget_confirmed", budget_confirmed)
    high_value_confirmed = _need_bool("high_value_confirmed", high_value_confirmed)
    try:
        order_id, already_placed = _place(session, user, confirmation_id, budget_confirmed, high_value_confirmed)
    except BaseException:
        session.rollback()  # a refusal or a crash leaves nothing behind
        raise
    return {**order_logic.get_order(session, user, order_id), "already_placed": already_placed}


def _place(session: Session, user: User, confirmation_id, budget_confirmed: bool, high_value_confirmed: bool):
    """Everything below is ONE transaction. Returns (order id, True if it was placed earlier)."""
    # 1. Lock the cart row, then the confirmation row. Always in this order, so two requests cannot deadlock.
    cart = cart_logic.lock_cart(session, user)
    _refresh(session)
    # 2. Unknown id or another user's id: the same error.
    confirmation = _find_confirmation(session, user, confirmation_id)

    # 3. Already used: return the same order, even if it has expired or the cart is empty now.
    if confirmation.used_at is not None:
        order = session.scalar(select(Order).where(Order.confirmation_id == confirmation.id, Order.user_id == user.id))
        session.commit()  # nothing changed; this only lets go of the locks
        return order.id, True

    # 4. Expired or cancelled (replaced by a newer preview).
    if confirmation.expires_at <= now_utc():
        raise AppError("CONFIRMATION_EXPIRED", "This confirmation expired after 10 minutes. Preview your order again.")
    if confirmation.cancelled_at is not None:
        raise AppError("CONFIRMATION_INVALID", "A newer preview replaced this confirmation. Use the id from your latest preview.")

    # 5. The cart (or price, or address) must be exactly what was previewed.
    view = cart_logic.view_cart(session, user)
    if not hmac.compare_digest(cart_hash(user, view), confirmation.cart_hash):
        raise AppError("CONFIRMATION_INVALID", "Your cart, a price or your address changed after the preview. Preview your order again.")

    # 6. Re-check every rule against the data as it is now.
    _refuse_if_problem(view)

    # 7. Over the limit, and above Rs 2,000, each need the user's explicit yes.
    #    The limit is the lower of the one stored at preview and the profile budget now.
    limit = _lower_limit(confirmation.budget_limit, user.budget)
    _confirm_flags(view["total"], limit, budget_confirmed, high_value_confirmed)

    # 8. Save the order, mark the id used, cancel the other unused ids, empty the cart.
    order = _save_order(session, user, confirmation, view)
    confirmation.used_at = now_utc()
    session.execute(
        update(Confirmation)
        .where(Confirmation.user_id == user.id, Confirmation.used_at.is_(None),
               Confirmation.cancelled_at.is_(None), Confirmation.id != confirmation.id)
        .values(cancelled_at=now_utc())
    )
    cart_logic.empty_cart(session, cart)
    order_id = order.id
    session.commit()  # all or nothing
    return order_id, False
