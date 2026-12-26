"""Order status is a pure function of times, so these tests need no database.

The status clock is simulated and the same for every order. Stage starts (seconds after placed_at):
PLACED 0, ACCEPTED 75, PREPARING 150, OUT_FOR_DELIVERY 210, DELIVERED 270.
"""
from datetime import datetime, timedelta, timezone

import pytest

from app.order_status import order_status, stage_starts, timeline

PLACED = datetime(2026, 12, 25, 12, 0, 0, tzinfo=timezone.utc)


def status_after(seconds, cancelled_after=None, fast=False):
    cancelled_at = None if cancelled_after is None else PLACED + timedelta(seconds=cancelled_after)
    return order_status(PLACED, PLACED + timedelta(seconds=seconds), cancelled_at, fast)


@pytest.mark.parametrize(
    "seconds, expected",
    [
        (0, "PLACED"),
        (74.999, "PLACED"),
        (75, "ACCEPTED"),  # the boundary belongs to the new stage
        (149.999, "ACCEPTED"),
        (150, "PREPARING"),
        (209.999, "PREPARING"),
        (210, "OUT_FOR_DELIVERY"),
        (269.999, "OUT_FOR_DELIVERY"),
        (270, "DELIVERED"),  # 4.5 minutes after placing
        (10_000_000, "DELIVERED"),
    ],
)
def test_every_status_at_its_exact_boundary(seconds, expected):
    assert status_after(seconds) == expected


def test_before_placed_at_is_still_placed():
    assert status_after(-5) == "PLACED"  # a small clock difference must not break anything


def test_cancelled_is_always_cancelled():
    assert status_after(10, cancelled_after=10) == "CANCELLED"
    assert status_after(100_000, cancelled_after=10) == "CANCELLED"  # even after the ETA has passed


def test_the_stage_lengths():
    starts = list(stage_starts().values())
    assert [later - earlier for earlier, later in zip(starts, starts[1:])] == [75, 75, 60, 60]


@pytest.mark.parametrize(
    "seconds, expected",
    [(0, "PLACED"), (2.999, "PLACED"), (3, "ACCEPTED"), (6, "PREPARING"), (12, "OUT_FOR_DELIVERY"),
     (19.999, "OUT_FOR_DELIVERY"), (20, "DELIVERED")],
)
def test_fast_sim_runs_the_whole_lifecycle_in_20_seconds(seconds, expected):
    assert status_after(seconds, fast=True) == expected


def test_timeline_marks_reached_stages():
    steps = timeline(PLACED, PLACED + timedelta(seconds=160))
    assert [s["status"] for s in steps] == ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
    assert [s["reached"] for s in steps] == [True, True, True, False, False]
    assert steps[1]["at"] == PLACED + timedelta(seconds=75)


def test_timeline_of_a_cancelled_order_stops_at_the_cancel():
    steps = timeline(PLACED, PLACED + timedelta(seconds=9999), cancelled_at=PLACED + timedelta(seconds=80))
    assert [s["status"] for s in steps] == ["PLACED", "ACCEPTED", "CANCELLED"]
    assert all(s["reached"] for s in steps)
