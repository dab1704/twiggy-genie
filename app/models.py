"""All database tables, one class per table."""
from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


# none_as_null=True: Python None is stored as a real SQL NULL ("missing"),
# while an empty list [] is stored as "[]" ("no allergens"). The two must stay different.
AllergenList = JSON(none_as_null=True)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str | None] = mapped_column(String, unique=True)  # eval users have no email
    password_hash: Mapped[str | None] = mapped_column(String)  # eval users have no password
    diet: Mapped[str] = mapped_column(String, default="nonveg")  # veg, eggetarian, jain, nonveg
    allergens: Mapped[list] = mapped_column(JSON, default=list)
    city: Mapped[str | None] = mapped_column(String)
    budget: Mapped[int | None] = mapped_column(Integer)  # None = no budget limit
    address: Mapped[str | None] = mapped_column(String)
    lat: Mapped[float | None] = mapped_column(Float)
    lng: Mapped[float | None] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class Token(Base):
    __tablename__ = "tokens"

    id: Mapped[int] = mapped_column(primary_key=True)
    token_hash: Mapped[str] = mapped_column(String, unique=True)  # never the token itself
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # created_at + 30 days


class Restaurant(Base):
    __tablename__ = "restaurants"

    id: Mapped[str] = mapped_column(String, primary_key=True)  # R001 ... R120
    name: Mapped[str] = mapped_column(String)
    city: Mapped[str] = mapped_column(String, index=True)
    cuisine: Mapped[str] = mapped_column(String)
    description: Mapped[str] = mapped_column(Text)
    description_flagged: Mapped[bool] = mapped_column(Boolean, default=False)
    lat: Mapped[float] = mapped_column(Float)
    lng: Mapped[float] = mapped_column(Float)
    rating: Mapped[float] = mapped_column(Float)
    open_hours: Mapped[str] = mapped_column(String)  # information only, not enforced
    is_open: Mapped[bool] = mapped_column(Boolean)  # the only thing that closes a restaurant
    price_band: Mapped[int] = mapped_column(Integer)


class Dish(Base):
    __tablename__ = "dishes"

    id: Mapped[str] = mapped_column(String, primary_key=True)  # D0001 ... D3000
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"), index=True)
    name: Mapped[str] = mapped_column(String)
    veg_type: Mapped[str] = mapped_column(String)  # veg, egg, nonveg
    jain_friendly: Mapped[bool] = mapped_column(Boolean)
    spice_level: Mapped[int] = mapped_column(Integer)  # 0 to 5
    allergens: Mapped[list | None] = mapped_column(AllergenList)  # [] = none, NULL = unknown
    price: Mapped[int] = mapped_column(Integer)  # rupees
    prep_minutes: Mapped[int] = mapped_column(Integer)
    rating: Mapped[float] = mapped_column(Float)


class Cart(Base):
    __tablename__ = "carts"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), unique=True)  # one cart per user
    restaurant_id: Mapped[str | None] = mapped_column(ForeignKey("restaurants.id"))  # one restaurant per cart
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class CartItem(Base):
    __tablename__ = "cart_items"
    __table_args__ = (UniqueConstraint("cart_id", "dish_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    cart_id: Mapped[int] = mapped_column(ForeignKey("carts.id"), index=True)
    dish_id: Mapped[str] = mapped_column(ForeignKey("dishes.id"))
    quantity: Mapped[int] = mapped_column(Integer)  # 1 to 10, checked in code


class Confirmation(Base):
    __tablename__ = "confirmations"

    id: Mapped[str] = mapped_column(String, primary_key=True)  # random, hard to guess
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    cart_hash: Mapped[str] = mapped_column(String)  # hash of the exact cart that was previewed
    total: Mapped[int] = mapped_column(Integer)
    budget_limit: Mapped[int | None] = mapped_column(Integer)  # lower of profile budget and max_total; None = no limit
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # created_at + 10 minutes
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # replaced by a newer preview
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # set when an order is made


class Order(Base):
    __tablename__ = "orders"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"))
    # unique: one confirmation can create only one order
    confirmation_id: Mapped[str] = mapped_column(ForeignKey("confirmations.id"), unique=True)
    total: Mapped[int] = mapped_column(Integer)
    placed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Snapshots: copied at order time so later profile changes do not rewrite history.
    delivery_address: Mapped[str] = mapped_column(String)
    delivery_lat: Mapped[float] = mapped_column(Float)
    delivery_lng: Mapped[float] = mapped_column(Float)
    prep_minutes: Mapped[int] = mapped_column(Integer)
    travel_minutes: Mapped[int] = mapped_column(Integer)
    eta_minutes: Mapped[int] = mapped_column(Integer)


class OrderItem(Base):
    __tablename__ = "order_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), index=True)
    dish_id: Mapped[str] = mapped_column(String)
    name: Mapped[str] = mapped_column(String)  # snapshot
    unit_price: Mapped[int] = mapped_column(Integer)  # snapshot
    quantity: Mapped[int] = mapped_column(Integer)


# ---------- Outside AI apps ----------

class AgentToken(Base):
    """A key for an outside AI app. It works on /mcp only, and it can never approve an order."""

    __tablename__ = "agent_tokens"

    id: Mapped[int] = mapped_column(primary_key=True)
    token_hash: Mapped[str] = mapped_column(String, unique=True)  # never the token itself
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Approval(Base):
    """One order an AI app asked for, waiting for the person's yes on our website."""

    __tablename__ = "approvals"

    id: Mapped[str] = mapped_column(String, primary_key=True)  # random, hard to guess
    confirmation_id: Mapped[str] = mapped_column(ForeignKey("confirmations.id"), unique=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    budget_confirmed: Mapped[bool] = mapped_column(Boolean, default=False)  # ticked by the person
    high_value_confirmed: Mapped[bool] = mapped_column(Boolean, default=False)  # ticked by the person
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# ---------- Order with friends ----------

class GroupLink(Base):
    """A link the host shares. Friends can only suggest dishes from one restaurant through it."""

    __tablename__ = "group_links"

    id: Mapped[int] = mapped_column(primary_key=True)
    code_hash: Mapped[str] = mapped_column(String, unique=True)  # never the code itself
    host_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # 2 hours after it was made
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class GroupSuggestion(Base):
    """One dish a friend asked for. It is not in the cart until the host presses Add."""

    __tablename__ = "group_suggestions"

    id: Mapped[int] = mapped_column(primary_key=True)
    link_id: Mapped[int] = mapped_column(ForeignKey("group_links.id"), index=True)
    name: Mapped[str] = mapped_column(String)  # what the friend typed, cleaned
    dish_id: Mapped[str] = mapped_column(ForeignKey("dishes.id"))
    status: Mapped[str] = mapped_column(String, default="waiting")  # waiting, added, removed


# ---------- Genie, the chat agent ----------

class ChatSession(Base):
    __tablename__ = "chat_sessions"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)  # one chat per user
    state: Mapped[str] = mapped_column(String, default="BROWSING")  # BROWSING, CART, AWAITING_CONFIRM, ORDERED
    data: Mapped[dict] = mapped_column(JSON, default=dict)  # pending confirmation id, last dishes seen, ...
    busy_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # set while a message is handled


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    role: Mapped[str] = mapped_column(String)  # user or assistant
    content: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class LLMCall(Base):
    """One row per call to a model, for the evals. No message text and no keys are stored."""

    __tablename__ = "llm_calls"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    model: Mapped[str] = mapped_column(String)
    status: Mapped[str] = mapped_column(String)  # HTTP status, "timeout" or "error"
    prompt_tokens: Mapped[int] = mapped_column(Integer)
    completion_tokens: Mapped[int] = mapped_column(Integer)
    latency_ms: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
