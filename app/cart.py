"""Cart logic. The REST routes call these functions, and the MCP tools will too.

Every query filters by the user. The user comes from the token, never from an argument.
A cart has one row per user. We lock that row while changing it, so two requests at once stay correct.
"""
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.catalog import require_location
from app.errors import AppError
from app.eta import eta_breakdown, haversine_km
from app.ids import is_text_id
from app.models import Cart, CartItem, Dish, Restaurant, User
from app.policy import check_dish

MAX_QUANTITY = 10  # per line, in total


def _whole_quantity(value) -> int:
    """A whole number, or QUANTITY_INVALID. True/False, text and 1.5 are all refused."""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, bool) or not isinstance(value, int):
        raise AppError("QUANTITY_INVALID", "Quantity must be a whole number")
    return value


def lock_cart(session: Session, user: User) -> Cart:
    """Get the user's cart (making it if needed) and lock its row until commit or rollback."""
    cart = session.scalar(select(Cart).where(Cart.user_id == user.id).with_for_update())
    if cart is None:
        try:
            with session.begin_nested():  # a savepoint, so a lost race does not spoil the transaction
                session.add(Cart(user_id=user.id))
        except IntegrityError:
            pass  # another request made the cart first
        cart = session.scalar(select(Cart).where(Cart.user_id == user.id).with_for_update())
    return cart


def _line(session: Session, cart: Cart, dish_id: str) -> CartItem | None:
    return session.scalar(select(CartItem).where(CartItem.cart_id == cart.id, CartItem.dish_id == dish_id))


def _touch(cart: Cart) -> None:
    cart.updated_at = datetime.now(timezone.utc)


def _forget_restaurant_if_empty(session: Session, cart: Cart) -> None:
    if session.scalar(select(CartItem.id).where(CartItem.cart_id == cart.id).limit(1)) is None:
        cart.restaurant_id = None


def _check_can_order(session: Session, user: User, dish: Dish) -> Restaurant:
    """The checks for putting more of a dish in the cart. add_item and set_quantity both use this.

    In this order: NO_ADDRESS, OUT_OF_AREA, RESTAURANT_CLOSED, check_dish (diet and allergens).
    """
    require_location(user)
    restaurant = session.get(Restaurant, dish.restaurant_id)
    if restaurant.city != user.city:
        raise AppError("OUT_OF_AREA", f"{restaurant.name} does not deliver to {user.city}")
    if not restaurant.is_open:
        raise AppError("RESTAURANT_CLOSED", f"{restaurant.name} is closed right now")
    problem = check_dish(user, dish)
    if problem:
        raise AppError(problem[0], problem[1])
    return restaurant


def add_item(session: Session, user: User, dish_id: str, quantity=1) -> dict:
    """Add a dish. Adding the same dish again increases its quantity.

    Checks, in this order: NOT_FOUND, OUT_OF_AREA, RESTAURANT_CLOSED, check_dish (diet and allergens),
    DIFFERENT_RESTAURANT, QUANTITY_INVALID. (NO_ADDRESS comes first, because without a saved
    location we cannot tell which city the user is in.)
    """
    require_location(user)
    dish = session.get(Dish, dish_id) if is_text_id(dish_id) else None
    if dish is None:
        raise AppError("NOT_FOUND", "Dish not found")
    restaurant = _check_can_order(session, user, dish)

    cart = lock_cart(session, user)
    if cart.restaurant_id is not None and cart.restaurant_id != restaurant.id:
        session.rollback()
        raise AppError(
            "DIFFERENT_RESTAURANT",
            "Your cart has dishes from another restaurant. Clear the cart first to order from here",
        )

    line = _line(session, cart, dish.id)
    try:
        wanted = _whole_quantity(quantity)
        if wanted < 1 or (line.quantity if line else 0) + wanted > MAX_QUANTITY:
            raise AppError("QUANTITY_INVALID", f"Each dish can be ordered 1 to {MAX_QUANTITY} times in total")
    except AppError:
        session.rollback()
        raise

    if line:
        line.quantity += wanted
    else:
        session.add(CartItem(cart_id=cart.id, dish_id=dish.id, quantity=wanted))
    cart.restaurant_id = restaurant.id
    _touch(cart)
    session.commit()
    return view_cart(session, user)


def set_quantity(session: Session, user: User, dish_id: str, quantity) -> dict:
    """Set a line to exactly this quantity. 0 removes the line.

    Raising a quantity is the same as adding, so location, city, restaurant open and food safety
    are all checked again for it. Lowering or removing always works.
    """
    wanted = _whole_quantity(quantity)
    if wanted < 0 or wanted > MAX_QUANTITY:
        raise AppError("QUANTITY_INVALID", f"Quantity must be 0 (remove) or 1 to {MAX_QUANTITY}")

    cart = lock_cart(session, user)
    line = _line(session, cart, dish_id) if is_text_id(dish_id) else None
    if line is None:
        session.rollback()
        raise AppError("NOT_FOUND", "That dish is not in your cart")

    if wanted > line.quantity:
        try:
            _check_can_order(session, user, session.get(Dish, line.dish_id))
        except AppError:
            session.rollback()
            raise

    if wanted == 0:
        session.delete(line)
        session.flush()
        _forget_restaurant_if_empty(session, cart)  # an empty cart forgets its restaurant
    else:
        line.quantity = wanted
    _touch(cart)
    session.commit()
    return view_cart(session, user)


def empty_cart(session: Session, cart: Cart) -> None:
    """Remove every line and forget the restaurant. Does not commit: the caller decides when."""
    for line in session.scalars(select(CartItem).where(CartItem.cart_id == cart.id)):
        session.delete(line)
    cart.restaurant_id = None
    _touch(cart)
    session.flush()


def clear_cart(session: Session, user: User) -> dict:
    empty_cart(session, lock_cart(session, user))
    session.commit()
    return view_cart(session, user)


def view_cart(session: Session, user: User) -> dict:
    """The cart with prices, ETA, and a list of anything that is wrong with it right now.

    Prices come from the dishes table. Safety is checked against the user's CURRENT profile,
    so a diet, allergen or city change after adding shows up as a problem.
    """
    cart = session.scalar(select(Cart).where(Cart.user_id == user.id))
    rows = []
    if cart is not None:
        rows = session.execute(
            select(CartItem, Dish).join(Dish, Dish.id == CartItem.dish_id)
            .where(CartItem.cart_id == cart.id).order_by(CartItem.id)
        ).all()

    items = [
        {
            "dish_id": dish.id,
            "name": dish.name,
            "unit_price": dish.price,
            "quantity": line.quantity,
            "line_total": dish.price * line.quantity,
        }
        for line, dish in rows
    ]
    total = sum(item["line_total"] for item in items)

    # No lines means an empty cart, even if the cart row still names a restaurant
    # (another request may have cleared the cart between our two queries).
    restaurant = session.get(Restaurant, cart.restaurant_id) if cart is not None and cart.restaurant_id and rows else None
    problems = []
    eta = None
    if restaurant is not None:
        in_area = user.city is not None and restaurant.city == user.city
        has_location = bool(user.address) and user.lat is not None and user.lng is not None
        if not restaurant.is_open:
            problems.append({"dish_id": None, "code": "RESTAURANT_CLOSED", "message": f"{restaurant.name} is closed right now"})
        if not in_area:
            problems.append({"dish_id": None, "code": "OUT_OF_AREA", "message": f"{restaurant.name} does not deliver to your city"})
        elif not has_location:
            problems.append({"dish_id": None, "code": "NO_ADDRESS", "message": "Save your delivery address in your profile"})
        else:
            slowest_prep = max(dish.prep_minutes for _, dish in rows)  # the order is ready when the slowest dish is
            distance = haversine_km(user.lat, user.lng, restaurant.lat, restaurant.lng)
            eta = eta_breakdown(distance, slowest_prep)
        for line, dish in rows:
            problem = check_dish(user, dish)
            if problem:
                problems.append({"dish_id": dish.id, "code": problem[0], "message": f"{dish.name}: {problem[1]}"})

    return {
        "restaurant": {"id": restaurant.id, "name": restaurant.name} if restaurant else None,
        "items": items,
        "total": total,
        "eta": eta,
        "budget": user.budget,
        "over_budget": user.budget is not None and total > user.budget,  # information only
        "problems": problems,
    }
