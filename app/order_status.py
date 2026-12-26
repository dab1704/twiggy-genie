"""Order status worked out from time alone. No timer, no background job: a restart loses nothing.

Everything here is a pure function: the same times in always give the same answer out.
"""
from datetime import datetime, timedelta

STAGES = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
CAN_CANCEL = ("PLACED", "ACCEPTED")

# The status clock is SIMULATED, so a whole order can be watched in a demo. It is not the ETA:
# the ETA shown to users stays the real prep + travel time. Seconds after placed_at:
STARTS = {"PLACED": 0, "ACCEPTED": 75, "PREPARING": 150, "OUT_FOR_DELIVERY": 210, "DELIVERED": 270}

# FAST_SIM=1: the whole lifecycle takes 20 seconds. For our own evals only.
FAST_STARTS = {"PLACED": 0, "ACCEPTED": 3, "PREPARING": 6, "OUT_FOR_DELIVERY": 12, "DELIVERED": 20}


def stage_starts(fast_sim: bool = False) -> dict[str, int]:
    """Seconds after placed_at at which each stage begins."""
    return dict(FAST_STARTS if fast_sim else STARTS)


def order_status(
    placed_at: datetime,
    now: datetime,
    cancelled_at: datetime | None = None,
    fast_sim: bool = False,
) -> str:
    """The status right now. A stage starts exactly at its start time (the boundary belongs to the new stage)."""
    if cancelled_at is not None:
        return "CANCELLED"
    elapsed = (now - placed_at).total_seconds()
    starts = stage_starts(fast_sim)
    status = "PLACED"
    for stage in STAGES:  # the last stage whose start has passed
        if elapsed >= starts[stage]:
            status = stage
    return status


def timeline(
    placed_at: datetime,
    now: datetime,
    cancelled_at: datetime | None = None,
    fast_sim: bool = False,
) -> list[dict]:
    """Every stage with the time it starts and whether it has been reached.

    A cancelled order shows only the stages reached before the cancel, then CANCELLED.
    """
    starts = stage_starts(fast_sim)
    end = cancelled_at if cancelled_at is not None else now
    entries = []
    for stage in STAGES:
        at = placed_at + timedelta(seconds=starts[stage])
        reached = end >= at
        if cancelled_at is not None and not reached:
            continue
        entries.append({"status": stage, "at": at, "reached": reached})
    if cancelled_at is not None:
        entries.append({"status": "CANCELLED", "at": cancelled_at, "reached": True})
    return entries
