"""Order endpoints (preview, place, read and cancel). The logged-in user always comes from the token."""
from typing import Any

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app import checkout, live
from app import orders as order_logic
from app.auth import current_user
from app.db import get_session
from app.models import User
from app.routes_chat import chat_user

router = APIRouter(prefix="/api")


@router.get("/orders")
def get_orders(user: User = Depends(current_user), session: Session = Depends(get_session)):
    return order_logic.list_orders(session, user)


@router.get("/orders/live")
async def live_orders(who: tuple[int, str] = Depends(chat_user)):
    """Live tracking: the server pushes each status change (SSE), so the page never has to ask."""
    live.check_free_line(who[0])
    return StreamingResponse(live.order_events(who[0]), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


@router.get("/orders/{order_id}")
def get_one_order(order_id: int, user: User = Depends(current_user), session: Session = Depends(get_session)):
    return order_logic.get_order(session, user, order_id)


@router.post("/orders/{order_id}/cancel")
def cancel_one_order(order_id: int, user: User = Depends(current_user), session: Session = Depends(get_session)):
    return order_logic.cancel_order(session, user, order_id)


# max_total and the two flags are accepted as any JSON value on purpose:
# checkout.py refuses wrong ones (like the text "true") with INVALID_INPUT.
class PreviewBody(BaseModel):
    max_total: Any = None


class PlaceOrderBody(BaseModel):
    confirmation_id: str = Field(max_length=200)
    budget_confirmed: Any = False
    high_value_confirmed: Any = False


@router.post("/orders/preview")
def preview(body: PreviewBody, user: User = Depends(current_user), session: Session = Depends(get_session)):
    return checkout.preview_order(session, user, body.max_total)


@router.post("/orders")
def place(body: PlaceOrderBody, user: User = Depends(current_user), session: Session = Depends(get_session)):
    return checkout.place_order(session, user, body.confirmation_id, body.budget_confirmed, body.high_value_confirmed)
