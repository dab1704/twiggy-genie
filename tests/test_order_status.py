"""Order status is a pure function of times, so these tests need no database.

Example order: prep 10 minutes, ETA 25 minutes. Stage starts (seconds after placed_at):
PLACED 0, ACCEPTED 75, PREPARING 150, OUT_FOR_DELIVERY 600 (prep ends), DELIVERED 1500 (ETA).
"""
from datetime import datetime, timedelta, timezone

import pytest

from app.order_status import order_status, stage_starts, timeline

PLACED = datetime(2026, 12, 25, 12, 0, 0, tzinfo=timezone.utc)


def status_after(seconds, prep=10, eta=25, cancelled_after=None, fast=False):
    cancelled_at = None if cancelled_after is None else PLACED + timedelta(seconds=cancelled_after)
    return order_status(PLACED, PLACED + timedelta(seconds=seconds), prep, eta, cancelled_at, fast)


@pytest.mark.parametrize(
    "seconds, expected",
    [
        (0, "PLACED"),
        (74.999, "PLACED"),
        (75, "ACCEPTED"),          # the boundary belongs to the new stage
        (149.999, "ACCEPTED"),
        (150, "PREPARING"),
        (599.999, "PREPARING"),
        (600, "OUT_FOR_DELIVERY"),  # prep time (10 min) ends
        (1499.999, "OUT_FOR_DELIVERY"),
        (1500, "DELIVERED"),        # ETA (25 min) reached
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


def test_short_prep_time_keeps_the_stages_in_order():
    # Prep (2 min = 120 s) ends before PREPARING even starts (150 s): OUT_FOR_DELIVERY then starts at 150 s.
    starts = stage_starts(prep_minutes=2, eta_minutes=10)
    assert starts["PREPARING"] == 150 and starts["OUT_FOR_DELIVERY"] == 150 and starts["DELIVERED"] == 600
    assert status_after(149, prep=2, eta=10) == "ACCEPTED"
    assert status_after(150, prep=2, eta=10) == "OUT_FOR_DELIVERY"


def test_zero_travel_time_goes_straight_to_delivered():
    assert status_after(599, prep=10, eta=10) == "PREPARING"
    assert status_after(600, prep=10, eta=10) == "DELIVERED"


@pytest.mark.parametrize(
    "seconds, expected",
    [(0, "PLACED"), (2.999, "PLACED"), (3, "ACCEPTED"), (6, "PREPARING"), (12, "OUT_FOR_DELIVERY"),
     (19.999, "OUT_FOR_DELIVERY"), (20, "DELIVERED")],
)
def test_fast_sim_runs_the_whole_lifecycle_in_20_seconds(seconds, expected):
    assert status_after(seconds, fast=True) == expected


def test_fast_sim_ignores_the_real_prep_and_eta():
    assert status_after(20, prep=30, eta=90, fast=True) == "DELIVERED"


def test_timeline_marks_reached_stages():
    steps = timeline(PLACED, PLACED + timedelta(seconds=160), 10, 25)
    assert [s["status"] for s in steps] == ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
    assert [s["reached"] for s in steps] == [True, True, True, False, False]
    assert steps[1]["at"] == PLACED + timedelta(seconds=75)


def test_timeline_of_a_cancelled_order_stops_at_the_cancel():
    steps = timeline(PLACED, PLACED + timedelta(seconds=9999), 10, 25, cancelled_at=PLACED + timedelta(seconds=80))
    assert [s["status"] for s in steps] == ["PLACED", "ACCEPTED", "CANCELLED"]
    assert all(s["reached"] for s in steps)
