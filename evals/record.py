"""Writes down the arguments of every tool call during an eval, one JSON line each.

"model" lines are what the model asked for. "mcp" lines are what reached the MCP server,
including the calls that Genie's code makes by itself. evals/server.py wraps app/ with these.
"""
import json

HIDDEN = "confirmation_id"  # it can place an order, so it is never written to a result file


def _write(path: str, by: str, tool: str, args) -> None:
    if isinstance(args, str):
        try:
            args = json.loads(args or "{}")
        except ValueError:
            pass  # keep the text the model sent
    if isinstance(args, dict) and HIDDEN in args:
        args = {**args, HIDDEN: "[hidden]"}
    with open(path, "a", encoding="utf-8") as log:
        log.write(json.dumps({"by": by, "tool": tool, "args": args}, ensure_ascii=False) + "\n")


def wrap_tool(original, path: str):
    """For genie.Chat.tool."""
    async def tool(chat, name, args, show=True):
        _write(path, "mcp", name, args)
        return await original(chat, name, args, show)

    return tool


def wrap_ask(original, path: str):
    """For llm.Turn.ask."""
    async def ask(turn, messages, tools):
        reply = await original(turn, messages, tools)
        for call in reply.get("tool_calls") or []:
            _write(path, "model", call["function"]["name"], call["function"].get("arguments"))
        return reply

    return ask
