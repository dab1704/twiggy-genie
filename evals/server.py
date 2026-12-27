"""Starts the real app for the evals, with one addition: model calls are paced.

It also writes each tool call's arguments to EVAL_TOOL_LOG.
No file in app/ is changed. Only the network layer under app/llm.py waits when needed, so that no more
than 11 model calls start in any 60 seconds (the free tier allows 15). Each wait is written to the file
in EVAL_WAIT_LOG, so run.py can take the waiting out of the latency numbers.

Started by run.py:  python evals/server.py PORT
"""
import asyncio
import os
import sys
import time
from collections import deque
from pathlib import Path

import httpx
import uvicorn

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import genie, llm  # noqa: E402
from app.main import app  # noqa: E402
from evals import record  # noqa: E402

MAX_PER_MINUTE = 11
_started: deque = deque()
_one_at_a_time = asyncio.Lock()


class PacedTransport(httpx.AsyncHTTPTransport):
    async def handle_async_request(self, request):
        async with _one_at_a_time:
            began = time.monotonic()
            while len(_started) >= MAX_PER_MINUTE:
                wait = 60.5 - (time.monotonic() - _started[0])
                if wait > 0:
                    await asyncio.sleep(wait)
                _started.popleft()
            _started.append(time.monotonic())
            waited = time.monotonic() - began
        if waited > 0.01:
            with open(os.environ["EVAL_WAIT_LOG"], "a", encoding="utf-8") as log:
                log.write(f"{waited:.3f}\n")
        return await super().handle_async_request(request)


llm.http_client = lambda: httpx.AsyncClient(timeout=llm.TIMEOUT_SECONDS, transport=PacedTransport())

genie.Chat.tool = record.wrap_tool(genie.Chat.tool, os.environ["EVAL_TOOL_LOG"])
llm.Turn.ask = record.wrap_ask(llm.Turn.ask, os.environ["EVAL_TOOL_LOG"])

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=int(sys.argv[1]))
