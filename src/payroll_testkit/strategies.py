"""Hypothesis strategies that generate realistic — and nasty — payroll inputs.

Minute-level precision on purpose: many payroll bugs hide in 1-minute and 1-cent edges.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from decimal import Decimal

from hypothesis import strategies as st

from .model import Shift, Timesheet

DEFAULT_WEEK_START = date(2026, 1, 5)  # a Monday

hourly_rates = st.decimals(
    min_value=Decimal("7.25"), max_value=Decimal("150.00"), places=2, allow_nan=False, allow_infinity=False
)


@st.composite
def shifts(
    draw: st.DrawFn,
    day: date = DEFAULT_WEEK_START,
    min_minutes: int = 30,
    max_minutes: int = 14 * 60,
    allow_overnight: bool = True,
) -> Shift:
    """A shift starting on ``day``; may cross midnight (DST-free naive datetimes)."""
    start_minute = draw(st.integers(0, 24 * 60 - 1))
    start = datetime.combine(day, time()) + timedelta(minutes=start_minute)
    latest_end = max_minutes if allow_overnight else min(max_minutes, 24 * 60 - start_minute)
    if latest_end < min_minutes:
        start = datetime.combine(day, time())
        latest_end = max_minutes
    duration = draw(st.integers(min_minutes, latest_end))
    break_minutes = draw(st.integers(0, min(60, duration - 1)))
    return Shift(start, start + timedelta(minutes=duration), break_minutes)


@st.composite
def workweeks(
    draw: st.DrawFn,
    week_start: date = DEFAULT_WEEK_START,
    min_days: int = 1,
    max_days: int = 7,
    rate: st.SearchStrategy[Decimal] = hourly_rates,
) -> Timesheet:
    """One employee, one workweek, at most one shift per day."""
    days = draw(st.sets(st.integers(0, 6), min_size=min_days, max_size=max_days))
    week_shifts = tuple(draw(shifts(day=week_start + timedelta(days=d))) for d in sorted(days))
    return Timesheet(employee_id="E-1", hourly_rate=draw(rate), shifts=week_shifts)


@st.composite
def boundary_workweeks(
    draw: st.DrawFn,
    threshold_hours: int = 40,
    max_offset_minutes: int = 2,
    week_start: date = DEFAULT_WEEK_START,
    rate: st.SearchStrategy[Decimal] = hourly_rates,
) -> Timesheet:
    """Weeks whose total lands within a few minutes of an overtime threshold.

    Off-by-one-minute and ``>`` vs ``>=`` bugs live exactly here.
    """
    total = threshold_hours * 60 + draw(st.integers(-max_offset_minutes, max_offset_minutes))
    n_days = draw(st.integers(5, 6))
    base, extra = divmod(total, n_days)
    week_shifts = []
    for i in range(n_days):
        minutes = base + (1 if i < extra else 0)
        start = datetime.combine(week_start + timedelta(days=i), time(hour=draw(st.integers(5, 10))))
        week_shifts.append(Shift(start, start + timedelta(minutes=minutes)))
    return Timesheet(employee_id="E-1", hourly_rate=draw(rate), shifts=tuple(week_shifts))
