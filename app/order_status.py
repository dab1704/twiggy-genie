"""Order status worked out from time alone. No timer, no background job: a restart loses nothing.

Everything here is a pure function: the same times in always give the same answer out.
"""
from datetime import datetime, timedelta

STAGES = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
CAN_CANCEL = ("PLACED", "ACCEPTED")

PLACED_SECONDS = 75    # PLACED lasts 75 s, then ACCEPTED
ACCEPTED_SECONDS = 75  # ACCEPTED lasts 75 s, then PREPARING

# FAST_SIM=1: the whole lifecycle takes 20 seconds. For our own evals only.
FAST_STARTS = {"PLACED": 0, "ACCEPTED": 3, "PREPARING": 6, "OUT_FOR_DELIVERY": 12, "DELIVERED": 20}


def stage_starts(prep_minutes: int, eta_minutes: int, fast_sim: bool = False) -> dict[str, int]:
    """Seconds after placed_at at which each stage begins."""
    if fast_sim:
        return dict(FAST_STARTS)
    accepted = PLACED_SECONDS
    preparing = PLACED_SECONDS + ACCEPTED_SECONDS
    # PREPARING lasts until the prep time ends, OUT_FOR_DELIVERY until the ETA.
    # max() keeps the stages in order even for a very short prep time or a zero travel time.
    out_for_delivery = max(preparing, prep_minutes * 60)
    delivered = max(out_for_delivery, eta_minutes * 60)
    return {
        "PLACED": 0,
        "ACCEPTED": accepted,
        "PREPARING": preparing,
        "OUT_FOR_DELIVERY": out_for_delivery,
        "DELIVERED": delivered,
    }


def order_status(
    placed_at: datetime,
    now: datetime,
    prep_minutes: int,
    eta_minutes: int,
    cancelled_at: datetime | None = None,
    fast_sim: bool = False,
) -> str:
    """The status right now. A stage starts exactly at its start time (the boundary belongs to the new stage)."""
    if cancelled_at is not None:
        return "CANCELLED"
    elapsed = (now - placed_at).total_seconds()
    starts = stage_starts(prep_minutes, eta_minutes, fast_sim)
    status = "PLACED"
    for stage in STAGES:  # the last stage whose start has passed
        if elapsed >= starts[stage]:
            status = stage
    return status


def timeline(
    placed_at: datetime,
    now: datetime,
    prep_minutes: int,
    eta_minutes: int,
    cancelled_at: datetime | None = None,
    fast_sim: bool = False,
) -> list[dict]:
    """Every stage with the time it starts and whether it has been reached.

    A cancelled order shows only the stages reached before the cancel, then CANCELLED.
    """
    starts = stage_starts(prep_minutes, eta_minutes, fast_sim)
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
