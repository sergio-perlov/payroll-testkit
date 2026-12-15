"""Frappe HRMS overtime vs. the payroll-testkit oracle.

HRMS setup under test (see system.py): a 09:00-17:00 shift, "Fixed Hourly Rate" overtime type with
the employee's hourly rate and a 1.5 multiplier. Expected behaviour: every paid minute above 8h a
day is paid at 1.5 x rate, to the cent (payroll-testkit principle 2: minute-level precision).
"""

from __future__ import annotations

import os
from datetime import date, datetime, time, timedelta
from decimal import Decimal

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from payroll_testkit import properties
from payroll_testkit.adapters import FunctionSystem
from payroll_testkit.diff import compare, format_report
from payroll_testkit.model import PayResult, Shift, Timesheet
from payroll_testkit.oracle import ReferenceCalculator
from payroll_testkit.rules.daily_tiered import DailyTieredOvertime
from payroll_testkit.strategies import DEFAULT_WEEK_START, hourly_rates

from .system import FrappeHrmsOvertime

STANDARD_MINUTES = 8 * 60
RULE = DailyTieredOvertime(regular_minutes_per_day=STANDARD_MINUTES, tiers=((None, "OT150", Decimal("1.5")),))
REFERENCE = ReferenceCalculator(RULE)
EXAMPLES = int(os.environ.get("HRMS_EXAMPLES", "15"))


def _overtime_only(timesheet: Timesheet) -> PayResult:
    """HRMS pays regular hours elsewhere, so compare the overtime part of the reference result."""
    full = REFERENCE.calculate(timesheet)
    lines = tuple(line for line in full.lines if line.code != "REG")
    total = sum((line.amount for line in lines), Decimal("0"))
    return PayResult(gross=total, net=total, lines=lines)


ORACLE = FunctionSystem(_overtime_only)


def check(hrms: FrappeHrmsOvertime, timesheet: Timesheet) -> None:
    """Oracle match + invariants on one HRMS run; on failure, show what HRMS decided day by day."""
    actual = hrms.calculate(timesheet)
    try:
        found = compare(ORACLE.calculate(timesheet), actual)
        if found:
            context = f"{len(timesheet.shifts)} shifts, {timesheet.total_hours:.4f}h at {timesheet.hourly_rate}/h"
            raise AssertionError(format_report(found, context))
        properties.check_non_negative(actual)
        properties.check_gross_equals_lines(actual)
        properties.check_net_equals_gross_minus_deductions(actual)
    except AssertionError as exc:
        raise AssertionError(f"{exc}\n{hrms.last_trace}") from None


def day(minutes: int, start: time = time(9, 0), on: date = DEFAULT_WEEK_START, brk: int = 0) -> Shift:
    begin = datetime.combine(on, start)
    return Shift(begin, begin + timedelta(minutes=minutes + brk), brk)


# --- explicit boundaries: just below, at and just above the 8h standard day (principle 10) ---------
@pytest.mark.parametrize(
    "paid_minutes",
    [479, 480, 481, 487, 490, 500, 541],
    ids=lambda m: f"{m // 60}h{m % 60:02d}m",
)
def test_daily_threshold_boundaries(hrms: FrappeHrmsOvertime, paid_minutes: int) -> None:
    timesheet = Timesheet("E-1", Decimal("40.00"), (day(paid_minutes),))
    check(hrms, timesheet)


def test_unpaid_break_splits_the_day(hrms: FrappeHrmsOvertime) -> None:
    """9h paid with a 30-minute break in the middle: two punched segments, 1h overtime."""
    timesheet = Timesheet("E-1", Decimal("40.00"), (day(9 * 60 + 1, brk=30),))
    check(hrms, timesheet)


def test_shift_past_midnight_stays_on_start_day(hrms: FrappeHrmsOvertime) -> None:
    """16:00 -> 02:00: 10h paid, belongs to the start day, 2h overtime."""
    timesheet = Timesheet("E-1", Decimal("40.00"), (day(10 * 60, start=time(16, 0)),))
    check(hrms, timesheet)


# --- generated weeks ------------------------------------------------------------------------------
@st.composite
def hrms_shift(draw: st.DrawFn, on: date) -> Shift:
    """A shift HRMS can attribute to the 09:00-17:00 shift window (punches 06:00 .. 03:00 next day)."""
    start = datetime.combine(on, time(6, 0)) + timedelta(minutes=draw(st.integers(0, 6 * 60)))
    latest_end = datetime.combine(on + timedelta(days=1), time(3, 0))
    longest = min(14 * 60, (latest_end - start) // timedelta(minutes=1))
    duration = draw(st.integers(60, longest))
    brk = draw(st.one_of(st.just(0), st.integers(15, 45)))
    return Shift(start, start + timedelta(minutes=duration), brk)


@st.composite
def hrms_weeks(draw: st.DrawFn) -> Timesheet:
    days = draw(st.sets(st.integers(0, 6), min_size=1, max_size=5))
    shifts = tuple(draw(hrms_shift(DEFAULT_WEEK_START + timedelta(days=d))) for d in sorted(days))
    return Timesheet("E-1", draw(hourly_rates), shifts)


@settings(max_examples=EXAMPLES, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(timesheet=hrms_weeks())
def test_generated_weeks_match_oracle(hrms: FrappeHrmsOvertime, timesheet: Timesheet) -> None:
    check(hrms, timesheet)
