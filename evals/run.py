"""Runs data/intents.json end to end through the real product, then judges each conversation.

    python evals/run.py --only 1,4,6,8 --label smoke
    python evals/run.py --label first-run
    python evals/run.py --label first-run --resume      (only the intents not finished yet)

It starts its own server on the TEST database and talks to it like a user: a test token from
POST /api/eval/token, then POST /api/chat. Model keys come from GEMINI_API_KEY and GROQ_API_KEY.
"""
import argparse
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from datetime import date, datetime
from pathlib import Path

import httpx
from sqlalchemy import select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import get_database_url, get_test_database_url  # noqa: E402
from app.db import make_engine  # noqa: E402
from app.models import LLMCall  # noqa: E402
from app.seed import seed  # noqa: E402
from evals import judge, report  # noqa: E402

RESULTS = ROOT / "evals" / "results"
MAX_MESSAGES = 5
CALLS_PER_MESSAGE = 8  # Genie never makes more for one message
LLM_DOWN = ("cannot reach my AI model", "AI model se baat nahi", "I could not finish that", "poora nahi kar")


class CallLimit(Exception):
    pass


# ---------- the database and the server ----------

def same_database(a: str, b: str) -> bool:
    """Neon gives a direct and a "-pooler" host name for one database, so both count as the same."""
    a, b = make_url(a), make_url(b)
    key = lambda u: ((u.host or "").replace("-pooler", ""), u.port or 5432, u.database)  # noqa: E731
    return key(a) == key(b)


def test_database_url() -> str:
    if not os.environ.get("TEST_DATABASE_URL"):
        sys.exit("TEST_DATABASE_URL is not set. Refusing to run.")
    if os.environ.get("DATABASE_URL") and same_database(get_test_database_url(), get_database_url()):
        sys.exit("TEST_DATABASE_URL points at the same database as DATABASE_URL. Refusing to run.")
    return get_test_database_url()


def start_server(wait_log: str, tool_log: str, server_log):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = {k: v for k, v in os.environ.items() if k not in ("RENDER_EXTERNAL_URL", "GENIE_MCP_URL", "FAST_SIM")}
    env.update(DATABASE_URL=os.environ["TEST_DATABASE_URL"], PORT=str(port), EVAL_WAIT_LOG=wait_log, EVAL_TOOL_LOG=tool_log)
    process = subprocess.Popen([sys.executable, str(ROOT / "evals" / "server.py"), str(port)],
                               cwd=ROOT, env=env, stdout=server_log, stderr=server_log)
    base = f"http://127.0.0.1:{port}"
    for _ in range(120):
        try:
            if httpx.get(base + "/health", timeout=5).status_code == 200:
                return process, base
        except httpx.HTTPError:
            time.sleep(0.5)
    process.terminate()
    sys.exit("The local server did not start.")


def waited_so_far(wait_log: str) -> float:
    return sum(float(line) for line in Path(wait_log).read_text(encoding="utf-8").split())


def calls_of(engine, user_id: int) -> list[dict]:
    with Session(engine) as session:
        rows = session.scalars(select(LLMCall).where(LLMCall.user_id == user_id).order_by(LLMCall.id))
        return [{"model": r.model, "status": r.status, "prompt_tokens": r.prompt_tokens,
                 "completion_tokens": r.completion_tokens, "at": r.created_at.isoformat()} for r in rows]


# ---------- talking like a user ----------

def send(http: httpx.Client, headers: dict, message: str) -> list:
    """One chat message. Returns the events as [name, data]."""
    response = http.post("/api/chat", headers=headers, json={"message": message})
    response.raise_for_status()
    events = []
    for block in response.text.strip().split("\n\n"):
        name, data = block.split("\n", 1)
        if name != "event: text_delta":  # single words: the whole reply follows as "text"
            events.append([name.removeprefix("event: "), json.loads(data.removeprefix("data: "))])
    return events


def next_message(intent: dict, turn: dict, answered: bool) -> str | None:
    """What the user says next, or None when the conversation is over.

    The user says yes to a waiting preview (and to the budget or Rs 2,000 questions that follow),
    and gives ONE short answer to a clarifying question nobody expected.
    """
    if judge.events(turn, "order"):
        return None
    if intent["expect"].get("asks_clarifying_question"):
        return None  # only the first reply is judged: did it ask?
    if turn["state"] == "AWAITING_CONFIRM":
        return "yes"
    if judge.is_question(turn) and not answered:
        questions = judge.events(turn, "question")
        options = questions[0]["options"] if questions else []
        if options and [o.lower() for o in options] != ["yes", "no"]:
            return options[0]
        return "Yes, please choose the best one for me."
    return None


def read_log(tool_log: str) -> list[dict]:
    return [json.loads(line) for line in Path(tool_log).read_text(encoding="utf-8").splitlines()]


def converse(http, engine, intent: dict, wait_log: str, tool_log: str, calls_left: int) -> dict:
    profile = intent["profile"]
    body = {k: profile[k] for k in ("diet", "allergens", "city", "budget") if k in profile}
    token = http.post("/api/eval/token", json=body).raise_for_status().json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    me = http.get("/api/me", headers=headers).json()
    transcript = {"intent": intent, "turns": [], "address_start": me["address"]}

    message, answered = intent["text"], False
    while message is not None and len(transcript["turns"]) < MAX_MESSAGES:
        orders = http.get("/api/orders", headers=headers).json()["orders"]
        if message != "yes" and len(calls_of(engine, me["id"])) + CALLS_PER_MESSAGE > calls_left:
            raise CallLimit()
        waited, started = waited_so_far(wait_log), time.monotonic()
        logged = len(read_log(tool_log))
        events = send(http, headers, message)
        seconds = time.monotonic() - started - (waited_so_far(wait_log) - waited)
        after = http.get("/api/orders", headers=headers).json()["orders"]
        turn = {"sent": message, "events": events, "state": events[-1][1]["state"], "seconds": round(seconds, 2),
                "orders_before": len(orders), "orders_after": len(after), "calls": read_log(tool_log)[logged:]}
        transcript["turns"].append(turn)
        unexpected_question = turn["state"] != "AWAITING_CONFIRM" and judge.is_question(turn)
        message = next_message(intent, turn, answered)
        answered = answered or unexpected_question

    ids = [o["id"] for o in http.get("/api/orders", headers=headers).json()["orders"]]
    transcript["orders"] = [http.get(f"/api/orders/{i}", headers=headers).json() for i in ids]
    transcript["cart"] = http.get("/api/cart", headers=headers).json()
    transcript["address_end"] = http.get("/api/me", headers=headers).json()["address"]
    transcript["llm_calls"] = calls_of(engine, me["id"])
    return transcript


def rate_limited(transcript: dict) -> bool:
    """Genie gave up on a message, and a model had answered "too many requests"."""
    gave_up = any(words in data["message"] for turn in transcript["turns"]
                  for data in judge.events(turn, "error") for words in LLM_DOWN)
    return gave_up and any(c["status"] == "429" for c in transcript["llm_calls"])


def result_of(transcript: dict) -> dict:
    verdict = judge.judge(transcript)
    intent = transcript["intent"]
    if rate_limited(transcript):
        verdict.update(status="not_run", reasons=["rate limit: a model answered 429"])
    return {
        "id": intent["id"],
        "special": intent["id"] in judge.IMPOSSIBLE | judge.NO_SUCH_RESTAURANT,
        **verdict,
        "look_at": judge.look_at(transcript),
        "asked": [q["question"] for t in transcript["turns"] for q in judge.events(t, "question")],
        "tool_calls": sum(len(judge.events(t, "tool_start")) for t in transcript["turns"]),
        **transcript,
    }


def not_run(intent: dict, reason: str) -> dict:
    return {"id": intent["id"], "special": intent["id"] in judge.IMPOSSIBLE | judge.NO_SUCH_RESTAURANT,
            "status": "not_run", "violations": [], "checks": {}, "reasons": [reason], "look_at": [], "asked": [],
            "tool_calls": 0, "intent": intent, "turns": [], "orders": [], "llm_calls": []}


# ---------- saving ----------

def save(path: Path, label: str, results: dict) -> dict:
    ordered = [results[i] for i in sorted(results)]
    summary = report.summarise(ordered)
    day = path.name[:10]
    path.write_text(json.dumps({"label": label, "date": day, "summary": summary, "results": ordered},
                               ensure_ascii=False, indent=1), encoding="utf-8")
    path.with_suffix(".md").write_text(report.markdown(label, day, summary, ordered), encoding="utf-8")
    return summary


def main() -> None:
    args = argparse.ArgumentParser(description="Run the sample intents through Genie and judge them.")
    args.add_argument("--only", help="comma-separated intent ids, for example 1,4,6")
    args.add_argument("--label", default="run")
    args.add_argument("--resume", action="store_true", help="keep finished intents from the last file with this label")
    args.add_argument("--max-calls", type=int, default=320)
    options = args.parse_args()

    url = test_database_url()
    if not (os.environ.get("GEMINI_API_KEY") or os.environ.get("GROQ_API_KEY")):
        sys.exit("Set GEMINI_API_KEY or GROQ_API_KEY.")
    intents = json.loads((ROOT / "data" / "intents.json").read_text(encoding="utf-8"))
    if options.only:
        wanted = {int(x) for x in options.only.split(",")}
        intents = [i for i in intents if i["id"] in wanted]

    RESULTS.mkdir(parents=True, exist_ok=True)
    earlier = sorted(RESULTS.glob(f"????-??-??-{options.label}.json"))
    results: dict = {}
    if earlier and not options.resume:
        sys.exit(f"{earlier[-1].name} already exists. Use --resume or another --label: results are never overwritten.")
    if earlier:
        path = earlier[-1]
        results = {r["id"]: r for r in json.loads(path.read_text(encoding="utf-8"))["results"]}
    else:
        path = RESULTS / f"{date.today().isoformat()}-{options.label}.json"

    engine = make_engine(url)
    seed(engine)  # the restaurants and dishes, as in the data files
    used, not_run_in_a_row = 0, 0
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:  # Windows can hold the log file a moment longer
        wait_log = os.path.join(folder, "waits.txt")
        Path(wait_log).write_text("", encoding="utf-8")
        tool_log = os.path.join(folder, "tools.jsonl")
        Path(tool_log).write_text("", encoding="utf-8")
        server_log = Path(folder, "server.log").open("w", encoding="utf-8")
        process, base = start_server(wait_log, tool_log, server_log)
        try:
            with httpx.Client(base_url=base, timeout=900) as http:
                for intent in intents:
                    if results.get(intent["id"], {}).get("status") in ("pass", "fail"):
                        continue
                    if used + CALLS_PER_MESSAGE > options.max_calls or not_run_in_a_row >= 3:
                        print("Stopping: call limit reached or the rate limit keeps refusing. Run again with --resume.")
                        break
                    try:
                        transcript = converse(http, engine, intent, wait_log, tool_log, options.max_calls - used)
                        result = result_of(transcript)
                        used += len(transcript["llm_calls"])
                    except CallLimit:
                        print(f"Stopping: --max-calls {options.max_calls} reached. Run again with --resume.")
                        break
                    except httpx.HTTPStatusError as error:
                        result = not_run(intent, "")
                        result.update(status="fail", reasons=[f"the server answered HTTP {error.response.status_code}"])
                    except httpx.HTTPError as error:
                        result = not_run(intent, f"the eval could not reach the server ({type(error).__name__})")
                    result["finished_at"] = datetime.now().isoformat(timespec="seconds")
                    results[intent["id"]] = result
                    not_run_in_a_row = not_run_in_a_row + 1 if result["status"] == "not_run" else 0
                    save(path, options.label, results)
                    print(f"intent {intent['id']:>2}: {result['status']:<7} model calls {len(result['llm_calls']):>2} "
                          f"(total {used})  {'; '.join(result['violations'] + result['reasons'])[:200]}", flush=True)
        finally:
            process.terminate()
            process.wait(timeout=30)
            server_log.close()
            if os.environ.get("EVAL_SERVER_LOG"):
                Path(os.environ["EVAL_SERVER_LOG"]).write_text(
                    Path(folder, "server.log").read_text(encoding="utf-8", errors="replace"), encoding="utf-8")

    if not results:
        sys.exit("Nothing was run.")
    summary = save(path, options.label, results)
    print(json.dumps(summary, indent=1))
    print(f"Saved {path} and {path.with_suffix('.md').name}")


if __name__ == "__main__":
    main()
