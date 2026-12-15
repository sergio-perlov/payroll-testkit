"""API tests: hourly pay via Timesheet -> Salary Slip through the HRMS REST API, by test technique.

Expected: wages = hour_rate x minutes logged in the month / 60, rounded once (site rounding method).

Techniques:
  * Boundary values  - logged minutes around 1 / 30 / 60 / 2h / 4h / 8h / 10h / 12h,
                       joining on every day of the month (known proration bug marked strict-xfail).
  * Equivalence      - hour-rate classes, number of logs in a timesheet.
  * Hypothesis       - generated months of logs with ``target()`` on the discrepancy.

Synthetic data only.
"""

from __future__ import annotations

from datetime import date, time, timedelta
from decimal import Decimal

import pytest
from hypothesis import example, given, target
from hypothesis import strategies as st

from payroll_testkit.money import round_money

from .system import FrappeHrmsOvertime
from .test_timesheet import JAN, TimesheetLab, log

HOURS_PRECISION = ("HRMS stores timesheet hours with 6 decimals (2 min = 0.033333h) and pays from the rounded "
                   "hours, so pay is off by a cent (docs/bugs-found.md #5)")
JOINER_BUG = "HRMS prorates timesheet wages by payment days for a mid-month joiner (docs/bugs-found.md #1)"
LONG_AGO = date(2025, 6, 1)


@pytest.fixture(scope="module")
def lab(hrms: FrappeHrmsOvertime) -> TimesheetLab:
    return TimesheetLab(hrms)


def check(lab: TimesheetLab, rate: Decimal, sheets: list, joined: date = LONG_AGO, month: date = JAN) -> Decimal:
    got, info = lab.pay(rate, month, joined, sheets)
    want = lab.expected(rate, sheets, month)
    assert got == want, f"rate {rate}, joined {joined}: expected {want}, HRMS {got}\n  {info}"
    return got


# --- boundary values: logged minutes -----------------------------------------------------------------
MINUTES = [1, 2, 29, 30, 31, 59, 60, 61, 89, 90, 91, 119, 120, 121, 239, 240, 241,
           479, 480, 481, 599, 600, 601, 719, 720]
RATES = {"cent": "0.01", "min-wage": "7.25", "typical": "40.00", "fraction": "33.33"}


@pytest.mark.parametrize("minutes", MINUTES, ids=lambda m: f"{m}min")
@pytest.mark.parametrize("rate", list(RATES.values()), ids=list(RATES))
def test_logged_minutes(lab: TimesheetLab, rate: str, minutes: int) -> None:
    check(lab, Decimal(rate), [[log(date(2026, 1, 6), time(8), minutes)]])


# --- equivalence classes: hour rate --------------------------------------------------------------------
HOUR_RATES = {"cent": "0.01", "one": "1.00", "min-wage": "7.25", "odd-cents": "15.37", "fraction": "33.33",
              "typical": "40.00", "high": "99.99", "very-high": "250.00", "max-class": "999.99", "prime": "61.03"}


@pytest.mark.parametrize("rate", list(HOUR_RATES.values()), ids=list(HOUR_RATES))
def test_hour_rate_classes(lab: TimesheetLab, rate: str) -> None:
    check(lab, Decimal(rate), [[log(date(2026, 1, 6), time(9), 8 * 60 + 7)]])


# --- equivalence classes: number of logs in one timesheet -------------------------------------------
@pytest.mark.parametrize("n", range(1, 11), ids=lambda n: f"{n}logs")
def test_number_of_logs(lab: TimesheetLab, n: int) -> None:
    check(lab, Decimal("40.00"), [[log(date(2026, 1, 5 + d), time(9), 7 * 60 + 13) for d in range(n)]])


# --- boundary values: joining on every day of the month ---------------------------------------------
def joiner(d: date) -> object:
    return d if d.day == 1 or d < JAN else pytest.param(d, marks=pytest.mark.xfail(strict=True, reason=JOINER_BUG))


@pytest.mark.parametrize("joined", [joiner(JAN - timedelta(days=1))] + [joiner(JAN + timedelta(days=i))
                                                                         for i in range(31)], ids=str)
def test_joining_day(lab: TimesheetLab, joined: date) -> None:
    day = max(joined, JAN)
    check(lab, Decimal("40.00"), [[log(day, time(9), 8 * 60)]], joined=joined)


# --- the cent lost to 6-decimal hours (found by Hypothesis: 2 minutes at 20.25/h) --------------------
@pytest.mark.xfail(strict=True, reason=HOURS_PRECISION)
@pytest.mark.parametrize(("rate", "minutes"), [("20.25", 2), ("20.25", 22), ("99.99", 10)],
                         ids=["2min@20.25", "22min@20.25", "10min@99.99"])
def test_hours_precision_does_not_lose_a_cent(lab: TimesheetLab, rate: str, minutes: int) -> None:
    check(lab, Decimal(rate), [[log(date(2026, 1, 6), time(8), minutes)]])


def with_known_precision_bug(lab: TimesheetLab, rate: Decimal, sheets: list) -> Decimal:
    """What HRMS pays given its 6-decimal hours: lets the generated test hunt for *new* discrepancies."""
    hours = sum((round(Decimal((b - a) // timedelta(minutes=1)) / 60, 6) for logs in sheets for a, b in logs),
                Decimal(0))
    return round_money(rate * hours, lab.rounding)


# --- Hypothesis --------------------------------------------------------------------------------------
@given(rate=st.decimals(min_value=Decimal("0.01"), max_value=Decimal("500.00"), places=2),
       days=st.lists(st.tuples(st.integers(1, 31), st.integers(1, 12 * 60)), min_size=1, max_size=8,
                     unique_by=lambda t: t[0]))
@example(rate=Decimal("33.33"), days=[(1, 1)])
@example(rate=Decimal("0.01"), days=[(31, 719)])
def test_generated_months(lab: TimesheetLab, rate: Decimal, days: list[tuple[int, int]]) -> None:
    sheets = [[log(date(2026, 1, d), time(8), minutes) for d, minutes in sorted(days)]]
    got, info = lab.pay(rate, JAN, LONG_AGO, sheets)
    want = with_known_precision_bug(lab, rate, sheets)
    target(float(abs(got - lab.expected(rate, sheets, JAN))), label="|wage discrepancy vs exact|")
    assert got == want, f"{len(days)} logs at {rate}/h: expected {want} (6-decimal hours), HRMS {got}\n  {info}"
