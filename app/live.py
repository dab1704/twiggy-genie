"""Things the server sends to the website little by little, as server-sent events (SSE).

1. A reply, word by word. Our code has already checked the FULL reply before the first word leaves,
   so a wrong claim is never shown and then taken back.
2. Live order tracking. The browser opens one line and the server speaks when a status changes.
"""
import asyncio
import json
import re
from collections import Counter
from datetime import datetime, timezone

from fastapi.encoders import jsonable_encoder
from starlette.concurrency import run_in_threadpool

from app import genie_store, orders
from app.errors import AppError
from app.models import User
from app.order_status import STAGES

WORD_SECONDS = 0.035  # the pause between two words
MOST_SECONDS = 1.2  # a long reply never takes longer than this

NEWEST = 3  # the page shows the last three orders
LOOK_AGAIN_SECONDS = 10  # an order can also be cancelled from another place, so we look at least this often
LONGEST_SECONDS = 600  # then the browser simply opens a new line
MAX_LINES = 5  # open lines per user (tabs)
OVER = ("DELIVERED", "CANCELLED")

wait = asyncio.sleep  # tests replace this
_open_lines: Counter = Counter()


def sse(event: str, data) -> str:
    return f"event: {event}\ndata: {json.dumps(jsonable_encoder(data), ensure_ascii=False)}\n\n"


async def reply_events(queue: asyncio.Queue):
    """Everything Genie does for one message. A reply goes out word by word, then once more as a whole.

    The order preview is not cut into words: the page shows it as a ticket.
    """
    after_preview = False
    while True:
        event, data = await queue.get()
        after_preview = after_preview or event == "preview"
        words = data.get("text") if event == "text" else data.get("question") if event == "question" else None
        if words and not after_preview:
            parts = re.findall(r"\S+\s*|\s+", words)
            for part in parts:
                yield sse("text_delta", {"text": part, "length": len(words)})
                await wait(min(WORD_SECONDS, MOST_SECONDS / len(parts)))
        yield sse(event, data)
        if event == "done":
            return


def check_free_line(user_id: int) -> None:
    if _open_lines[user_id] >= MAX_LINES:
        raise AppError("RATE_LIMITED", "Order tracking is already open in too many tabs.")


def _now_showing(order: dict) -> tuple[str, int]:
    return order["status"], order["minutes_left"]


def _changed_orders(user_id: int, seen: dict[int, tuple[str, int]]) -> tuple[list[dict], bool]:
    """(orders whose status or minutes changed since the last look, is anything still moving). One short database session."""
    with genie_store.open_session() as session:
        user = session.get(User, user_id)
        newest = orders.list_orders(session, user)["orders"][:NEWEST]
        changed = [orders.get_order(session, user, o["id"]) for o in newest if seen.get(o["id"]) != _now_showing(o)]
    return changed, any(o["status"] not in OVER for o in newest)


def _next_change(order: dict) -> datetime | None:
    """When this order reaches its next stage. The demo clock already knows."""
    return None if order["status"] in OVER else next((s["at"] for s in order["timeline"] if not s["reached"]), None)


async def order_events(user_id: int):
    """One "order" event for each order now, and one each time its status or its minutes change. Ends when nothing is moving."""
    seen: dict[int, tuple[str, int]] = {}
    next_at: dict[int, datetime | None] = {}
    waited = 0.0
    _open_lines[user_id] += 1
    try:
        while waited < LONGEST_SECONDS:
            changed, moving = await run_in_threadpool(_changed_orders, user_id, seen)
            for order in sorted(changed, key=lambda o: STAGES.index(o["status"]) if o["status"] in STAGES else 0):
                seen[order["id"]], next_at[order["id"]] = _now_showing(order), _next_change(order)
                yield sse("order", order)
            if not moving:
                break
            now = datetime.now(timezone.utc)
            until_next = [(at - now).total_seconds() + 0.05 for at in next_at.values() if at]
            pause = max(0.2, min([LOOK_AGAIN_SECONDS, *until_next]))
            await wait(pause)
            waited += pause
            yield ": still here\n\n"  # keeps the connection open
        yield sse("done", {"moving": moving})
    finally:
        _open_lines[user_id] -= 1
        if not _open_lines[user_id]:
            del _open_lines[user_id]
