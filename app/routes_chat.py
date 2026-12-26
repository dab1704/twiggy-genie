"""Chat endpoints. POST streams what Genie does as server-sent events (SSE).

Events: text, tool_start, tool_end, question, cart, preview, order, error, done.
"""
import asyncio
import json

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from app import genie, genie_store
from app.auth import user_from_token
from app.errors import AppError
from app.rate_limit import RateLimiter
from app.text_checks import SafeText

router = APIRouter(prefix="/api")

# One user cannot use up the free AI quota. Kept in memory, so a restart starts the count again.
chat_limiter = RateLimiter(limit=60, window_seconds=3600)

_bearer = HTTPBearer(auto_error=False)
_running: set[asyncio.Task] = set()  # keeps a reference, so a running message is not thrown away


def chat_user(credentials: HTTPAuthorizationCredentials | None = Depends(_bearer)) -> tuple[int, str]:
    """(user id, raw token). Like auth.current_user, but it closes its database session at once,
    and Genie needs the token to call the MCP server as this user."""
    with genie_store.open_session() as session:
        user = user_from_token(session, credentials.credentials) if credentials else None
        if user is None:
            raise AppError("UNAUTHORIZED", "Missing, invalid or expired token")
        return user.id, credentials.credentials


class ChatBody(BaseModel):
    message: SafeText = Field(min_length=1, max_length=1000)


async def _claim(user_id: int) -> None:
    if not await genie_store.claim(user_id):
        raise AppError("BUSY", "Genie is still answering your last message. Please wait.")


@router.post("/chat")
async def chat(body: ChatBody, who: tuple[int, str] = Depends(chat_user)):
    user_id, token = who
    message = body.message.strip()
    if not message:
        raise AppError("INVALID_INPUT", "message: cannot be empty")
    await _claim(user_id)
    if not chat_limiter.allow(str(user_id)):  # counted after the claim, so a BUSY refusal costs nothing
        await genie_store.release(user_id)
        raise AppError("RATE_LIMITED", "You have sent 60 messages in the last hour. Please try again later.")

    # Genie runs as its own task and puts events in a queue. If the browser goes away,
    # the message is still finished and saved.
    queue: asyncio.Queue = asyncio.Queue()
    task = asyncio.create_task(genie.handle_message(user_id, token, message, lambda e, d: queue.put_nowait((e, d))))
    _running.add(task)
    task.add_done_callback(_running.discard)

    async def stream():
        while True:
            event, data = await queue.get()
            yield f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
            if event == "done":
                return

    return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


@router.get("/chat")
async def chat_history(who: tuple[int, str] = Depends(chat_user)):
    state, _ = await genie_store.load(who[0])  # the data holds the confirmation id, so it is never returned
    return {"state": state, "messages": await genie_store.messages(who[0])}


@router.delete("/chat")
async def chat_reset(who: tuple[int, str] = Depends(chat_user)):
    user_id = who[0]
    await _claim(user_id)
    try:
        await genie_store.reset(user_id)
    finally:
        await genie_store.release(user_id)
    return {"state": "BROWSING", "messages": []}
