"""Orders from outside AI apps wait here until the person approves them on our website.

The problem: place_order asks "did the user agree?", and an outside AI app answers that question itself.
The fix: such an app gets its own kind of key (an agent token). With that key it can search and fill the
cart, but place_order stops and gives it a link. Only the logged-in user can open the link, see the exact
cart, and press Approve. After that, the same place_order call works.

Website logins and test tokens never come through this file. They work exactly as before.
"""
import hmac
import secrets
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import cart as cart_logic
from app import checkout
from app.auth import hash_token
from app.errors import AppError
from app.ids import is_order_id, is_text_id
from app.models import AgentToken, Approval, Confirmation, User, now_utc

AGENT_TOKEN_LIFETIME = timedelta(days=30)
MAX_AGENT_TOKENS = 5  # keys that work at the same time, per user


# ---------- keys for AI apps ----------

def _live_tokens(user_id: int):
    return select(AgentToken).where(
        AgentToken.user_id == user_id, AgentToken.revoked_at.is_(None), AgentToken.expires_at > now_utc()
    )


def create_agent_token(session: Session, user: User) -> dict:
    """Make a key for one AI app. The key is returned once. Only its hash is stored."""
    session.scalar(select(User.id).where(User.id == user.id).with_for_update())  # one at a time, so the limit holds
    if session.scalar(select(func.count()).select_from(_live_tokens(user.id).subquery())) >= MAX_AGENT_TOKENS:
        session.rollback()
        raise AppError("INVALID_INPUT", f"You already have {MAX_AGENT_TOKENS} keys. Remove one first.")
    raw_token = "agent_" + secrets.token_urlsafe(32)
    row = AgentToken(token_hash=hash_token(raw_token), user_id=user.id, expires_at=now_utc() + AGENT_TOKEN_LIFETIME)
    session.add(row)
    session.commit()
    return {"id": row.id, "token": raw_token, "expires_at": row.expires_at}


def list_agent_tokens(session: Session, user: User) -> list[dict]:
    rows = session.scalars(_live_tokens(user.id).order_by(AgentToken.id))
    return [{"id": r.id, "created_at": r.created_at, "expires_at": r.expires_at} for r in rows]


def revoke_agent_token(session: Session, user: User, token_id: int) -> None:
    row = session.scalar(_live_tokens(user.id).where(AgentToken.id == token_id)) if is_order_id(token_id) else None
    if row is None:
        raise AppError("NOT_FOUND", "Key not found")
    row.revoked_at = now_utc()
    session.commit()


def user_from_agent_token(session: Session, raw_token: str) -> User | None:
    """Only the MCP server calls this. The REST API does not know agent tokens, so an AI app gets 401 there."""
    if not raw_token:
        return None
    return session.scalar(
        select(User).join(AgentToken, AgentToken.user_id == User.id).where(
            AgentToken.token_hash == hash_token(raw_token),
            AgentToken.revoked_at.is_(None), AgentToken.expires_at > now_utc(),
        )
    )


# ---------- is this confirmation still good? ----------

def _check_still_good(session: Session, user: User, confirmation: Confirmation) -> dict:
    """The same checks place_order makes: not expired, not replaced, exactly the same cart, still safe. Returns the cart."""
    if confirmation.expires_at <= now_utc():
        raise AppError("CONFIRMATION_EXPIRED", "This confirmation expired after 10 minutes. Preview the order again.")
    if confirmation.cancelled_at is not None:
        raise AppError("CONFIRMATION_INVALID", "A newer preview replaced this confirmation. Use the id from the latest preview.")
    view = cart_logic.view_cart(session, user)
    if not hmac.compare_digest(checkout.cart_hash(user, view), confirmation.cart_hash):
        raise AppError("CONFIRMATION_INVALID", "The cart, a price or the address changed after the preview. Preview the order again.")
    checkout._refuse_if_problem(view)
    return view


# ---------- the AI app tries to order ----------

def place_order_for_agent(session: Session, user: User, confirmation_id, website: str) -> dict:
    """place_order for an outside AI app. Any "the user agreed" flag it sent is ignored: only the person's ticks count."""
    try:
        cart_logic.lock_cart(session, user)
        confirmation = checkout._find_confirmation(session, user, confirmation_id)  # unknown or someone else's: refused
        approval = session.scalar(select(Approval).where(Approval.confirmation_id == confirmation.id))
        if confirmation.used_at is None and (approval is None or approval.approved_at is None):
            _check_still_good(session, user, confirmation)
            if approval is None:
                approval = Approval(id=secrets.token_urlsafe(24), confirmation_id=confirmation.id, user_id=user.id)
                session.add(approval)
            link = f"{website}/#approve/{approval.id}"
            session.commit()  # saved before we refuse, so the link works
            raise AppError(
                "APPROVAL_REQUIRED",
                f"The user must approve this order. Ask them to open {link} and press Approve. "
                "Then call place_order again with the same confirmation_id. You cannot approve it yourself.",
            )
        budget_ok = bool(approval and approval.budget_confirmed)
        high_value_ok = bool(approval and approval.high_value_confirmed)
        session.commit()  # lets go of the locks; checkout.place_order takes them again and repeats every check
    except BaseException:
        session.rollback()
        raise
    return checkout.place_order(session, user, confirmation_id, budget_ok, high_value_ok)


# ---------- the person looks at it, and approves ----------

def _find(session: Session, user: User, approval_id) -> tuple[Approval, Confirmation]:
    """Unknown ids and other users' ids give the same answer."""
    approval = None
    if is_text_id(approval_id):
        approval = session.scalar(select(Approval).where(Approval.id == approval_id, Approval.user_id == user.id))
    if approval is None:
        raise AppError("NOT_FOUND", "We could not find this request. Log in with the account that is connected to your AI app.")
    return approval, session.get(Confirmation, approval.confirmation_id)


def get_approval(session: Session, user: User, approval_id) -> dict:
    """What the approval page shows. Everything comes from our database, nothing from the AI app."""
    approval, confirmation = _find(session, user, approval_id)
    view = None
    if confirmation.used_at is not None:
        status = "used"
    else:
        try:
            view = _check_still_good(session, user, confirmation)
            status = "approved" if approval.approved_at else "waiting"
        except AppError:
            status = "expired"  # too late, or the cart is not the same any more
    limit = checkout._lower_limit(confirmation.budget_limit, user.budget)
    return {
        "id": approval.id,
        "status": status,
        "restaurant": view["restaurant"] if view else None,
        "items": view["items"] if view else [],
        "total": confirmation.total,
        "delivery_address": user.address,
        "eta": view["eta"] if view else None,
        "budget_limit": limit,
        "needs_budget_confirmation": limit is not None and confirmation.total > limit,
        "needs_high_value_confirmation": confirmation.total > checkout.HIGH_VALUE_LIMIT,
        "expires_at": confirmation.expires_at,
    }


def approve(session: Session, user: User, approval_id, budget_confirmed: bool, high_value_confirmed: bool) -> dict:
    """The person says yes to exactly this cart. This does not place the order: the AI app's next call does."""
    try:
        cart_logic.lock_cart(session, user)
        approval, confirmation = _find(session, user, approval_id)
        if confirmation.used_at is not None:
            raise AppError("CONFIRMATION_INVALID", "This order was already placed.")
        view = _check_still_good(session, user, confirmation)
        limit = checkout._lower_limit(confirmation.budget_limit, user.budget)
        checkout._confirm_flags(view["total"], limit, budget_confirmed, high_value_confirmed)
        approval.approved_at = now_utc()
        approval.budget_confirmed, approval.high_value_confirmed = budget_confirmed, high_value_confirmed
        session.commit()
    except BaseException:
        session.rollback()
        raise
    return get_approval(session, user, approval_id)
