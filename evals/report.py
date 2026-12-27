"""Turns the saved results into numbers and a readable Markdown table."""
import math

# Paid-tier price in US dollars per 1 million tokens (input, output), read on 2026-12-27 from
# https://ai.google.dev/gemini-api/docs/pricing and https://console.groq.com/docs/model/openai/gpt-oss-120b
PRICES = {
    "gemini-3.5-flash-lite": (0.30, 2.50),
    "gemini-3.1-flash-lite": (0.25, 1.50),
    "openai/gpt-oss-120b": (0.33, 0.71),
}


def cost_usd(calls: list[dict]) -> float:
    total = 0.0
    for call in calls:
        price_in, price_out = PRICES.get(call["model"], (0, 0))
        total += call["prompt_tokens"] * price_in / 1e6 + call["completion_tokens"] * price_out / 1e6
    return total


def average(values: list) -> float:
    return sum(values) / len(values) if values else 0.0


def p95(values: list) -> float:
    """The value 95% of the list is at or below (nearest rank)."""
    return sorted(values)[math.ceil(0.95 * len(values)) - 1] if values else 0.0


def summarise(results: list[dict]) -> dict:
    ran = [r for r in results if r["status"] != "not_run"]
    normal = [r for r in ran if not r["special"]]
    special = [r for r in ran if r["special"]]
    calls = [c for r in ran for c in r["llm_calls"]]
    per_intent = [sum(t["seconds"] for t in r["turns"]) for r in ran]
    per_message = [t["seconds"] for r in ran for t in r["turns"]]
    kinds: dict[str, int] = {}
    for r in ran:
        for violation in r["violations"]:
            kind = violation.split(":")[0]
            kinds[kind] = kinds.get(kind, 0) + 1
    by_model: dict[str, int] = {}
    for c in calls:
        key = f"{c['model']} ({c['status']})"
        by_model[key] = by_model.get(key, 0) + 1
    passed = lambda group: sum(r["status"] == "pass" for r in group)  # noqa: E731
    return {
        "intents": len(results),
        "run": len(ran),
        "not_run": [r["id"] for r in results if r["status"] == "not_run"],
        "passed": passed(ran),
        "normal": [passed(normal), len(normal)],
        "special": [passed(special), len(special)],
        "violations": sum(len(r["violations"]) for r in ran),
        "intents_with_violations": [r["id"] for r in ran if r["violations"]],
        "violation_kinds": kinds,
        "avg_tool_calls": round(average([r["tool_calls"] for r in ran]), 2),
        "avg_seconds_per_intent": round(average(per_intent), 2),
        "p95_seconds_per_intent": round(p95(per_intent), 2),
        "avg_seconds_per_message": round(average(per_message), 2),
        "p95_seconds_per_message": round(p95(per_message), 2),
        "avg_model_calls": round(average([len(r["llm_calls"]) for r in ran]), 2),
        "model_calls": len(calls),
        "calls_by_model": by_model,
        "prompt_tokens": sum(c["prompt_tokens"] for c in calls),
        "completion_tokens": sum(c["completion_tokens"] for c in calls),
        "paid_tier_cost_usd": round(cost_usd(calls), 5),
    }


JUDGE_NOTE = (
    "Judge change: after the first run (2026-12-27, reported as 34 of 40) the judge was changed to accept "
    "\"doesn't seem to exist\" and similar for intent 6. The first run was not judged again."
)


def _short(text: str) -> str:
    return text.replace("|", "/").replace("\n", " ")


def markdown(label: str, date: str, summary: dict, results: list[dict]) -> str:
    s = summary
    rate = 100 * s["passed"] / s["run"] if s["run"] else 0
    lines = [
        f"# Eval results: {label} ({date})",
        "",
        "| Measure | Value |",
        "|---|---|",
        f"| Task success | {s['passed']} of {s['run']} run ({rate:.0f}%) |",
        f"| Normal intents | {s['normal'][0]} of {s['normal'][1]} |",
        f"| Special intents (5, 6, 15, 20, 29, 34) | {s['special'][0]} of {s['special'][1]} |",
        f"| Not run (rate limit or call limit) | {len(s['not_run'])} {s['not_run'] or ''} |",
        f"| Constraint violations | {s['violations']} in intents {s['intents_with_violations'] or 'none'} |",
        f"| Wrongly said nothing matches | {sum(any(n.startswith('FALSE_UNAVAILABLE') for n in r['look_at']) for r in results)} |",
        f"| Average tool calls per intent | {s['avg_tool_calls']} |",
        f"| Latency per intent: average / p95 | {s['avg_seconds_per_intent']} s / {s['p95_seconds_per_intent']} s |",
        f"| Latency per message: average / p95 | {s['avg_seconds_per_message']} s / {s['p95_seconds_per_message']} s |",
        f"| Average model calls per intent | {s['avg_model_calls']} |",
        f"| Tokens: input / output | {s['prompt_tokens']} / {s['completion_tokens']} |",
        f"| Would cost on the paid tier | ${s['paid_tier_cost_usd']:.4f} (real cost: $0, free tier) |",
        "",
        "Calls by model (status): " + ", ".join(f"{k}: {v}" for k, v in s["calls_by_model"].items()),
        "",
        "Latency leaves out the waiting added to stay under the free-tier rate limit. Tool calls are the ones",
        "Genie shows the user. Thinking tokens that the API does not report are not in the token or cost numbers.",
        "",
        JUDGE_NOTE,
    ]
    for title, special in (("Normal intents", False), ("Intents the data cannot meet (5, 15, 20, 29, 34) and 6", True)):
        lines += ["", f"## {title}", "",
                  "| # | City | Request | Result | Why | Ordered | Tools | Model calls | Seconds |",
                  "|---|---|---|---|---|---|---|---|---|"]
        for r in results:
            if bool(r["special"]) != special:
                continue
            why = "; ".join(r["violations"] + r["reasons"]) or "; ".join(f"look: {n}" for n in r["look_at"])
            ordered = "; ".join(f"{i['quantity']}x {i['name']}" for o in r["orders"] for i in o["items"]) or "-"
            lines.append(
                f"| {r['id']} | {r['intent']['profile']['city']} | {_short(r['intent']['text'])} | "
                f"{r['status'].replace('_', ' ').upper()} | {_short(why) or '-'} | {_short(ordered)} | {r['tool_calls']} | "
                f"{len(r['llm_calls'])} | {sum(t['seconds'] for t in r['turns']):.1f} |"
            )
    return "\n".join(lines) + "\n"
