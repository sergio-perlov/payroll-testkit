"""API tests: Salary Slip proration and deductions through the HRMS REST API, by test technique.

Reference (see ``test_salary_slip.py``): basic = round(base x paid_days / days_in_month),
fund = round(basic x 10%), fixed fee 25.00, net = basic - fund - fee. Site rounding method respected.

Techniques:
  * Boundary values  - joining on *every* day of a 28/30/31-day month (and the day before it),
                       relieving on every day; join+leave pairs at the month edges.
  * Equivalence      - base salary classes (cent, small, typical, fractional, large, very large),
                       month-length classes (28 / 30 / 31 days).
  * Hypothesis       - generated (base, month, join, leave) with ``target()`` on the discrepancy.

Synthetic data only.
"""

from __future__ import annotations

import calendar
from datetime import date, timedelta
from decimal import Decimal

import pytest
from hypothesis import example, given, target
from hypothesis import strategies as st

from .system import FrappeHrmsOvertime
from .test_salary_slip import SlipLab

JAN, FEB, APR, JUN = date(2026, 1, 1), date(2026, 2, 1), date(2026, 4, 1), date(2026, 6, 1)
MONTHS = {"jan-31d": JAN, "feb-28d": FEB, "apr-30d": APR, "jun-30d": JUN}
BASE = Decimal("3100.00")


@pytest.fixture(scope="module")
def lab(hrms: FrappeHrmsOvertime) -> SlipLab:
    return SlipLab(hrms)


def last_day(month: date) -> date:
    return month.replace(day=calendar.monthrange(month.year, month.month)[1])


def every_day(month: date) -> list[date]:
    return [month + timedelta(days=d) for d in range(last_day(month).day)]


# --- boundary values: joining on every day of the month (+ the day before the month) -----------------
JOIN_CASES = [(name, d) for name, month in MONTHS.items() for d in [month - timedelta(days=1), *every_day(month)]]


@pytest.mark.parametrize(("month_name", "joined"), JOIN_CASES, ids=[f"{n}-{d}" for n, d in JOIN_CASES])
def test_joining_day(lab: SlipLab, month_name: str, joined: date) -> None:
    lab.check(BASE, MONTHS[month_name], joined)


# --- boundary values: relieving on every day of the month ---------------------------------------------
LEAVE_CASES = [(name, d) for name, month in MONTHS.items() if name != "jun-30d" for d in every_day(month)]


@pytest.mark.parametrize(("month_name", "relieved"), LEAVE_CASES, ids=[f"{n}-{d}" for n, d in LEAVE_CASES])
def test_relieving_day(lab: SlipLab, month_name: str, relieved: date) -> None:
    lab.check(BASE, MONTHS[month_name], date(2025, 6, 1), relieved)


# --- equivalence classes: base salary -----------------------------------------------------------------
BASES = {
    "cent": "0.01", "one": "1.00", "small": "99.99", "typical": "3100.00", "fraction-1/3": "3333.33",
    "round": "4800.00", "odd": "12345.67", "large": "99999.99", "very-large": "1000000.00", "prime-cents": "7919.13",
}


@pytest.mark.parametrize("joined", [date(2025, 6, 1), date(2026, 1, 16)], ids=["full-month", "joined-16th"])
@pytest.mark.parametrize("base", list(BASES.values()), ids=list(BASES))
def test_base_classes(lab: SlipLab, base: str, joined: date) -> None:
    lab.check(Decimal(base), JAN, joined)


# --- boundary values: join and leave in the same month ------------------------------------------------
SAME_MONTH = [(1, 1), (1, 2), (1, 28), (2, 27), (14, 14), (14, 15), (27, 28), (28, 28)]


@pytest.mark.parametrize(("join_day", "leave_day"), SAME_MONTH, ids=[f"{a}-{b}" for a, b in SAME_MONTH])
def test_join_and_leave_same_month(lab: SlipLab, join_day: int, leave_day: int) -> None:
    lab.check(Decimal("2800.00"), FEB, FEB.replace(day=join_day), FEB.replace(day=leave_day))


# --- Hypothesis --------------------------------------------------------------------------------------
@given(base=st.decimals(min_value=Decimal("0.01"), max_value=Decimal("250000.00"), places=2),
       month=st.sampled_from(list(MONTHS.values())), join_day=st.integers(0, 31),
       leave_offset=st.one_of(st.none(), st.integers(0, 30)))
@example(base=Decimal("0.01"), month=FEB, join_day=28, leave_offset=0)
@example(base=Decimal("3333.33"), month=JAN, join_day=31, leave_offset=None)
def test_generated_slips(lab: SlipLab, base: Decimal, month: date, join_day: int, leave_offset: int | None) -> None:
    days = last_day(month).day
    joined = month - timedelta(days=1) if join_day == 0 else month.replace(day=min(join_day, days))
    relieved = None if leave_offset is None else min(max(joined, month) + timedelta(days=leave_offset),
                                                     last_day(month))
    expected, _ = lab.expected(base, month, joined, relieved)
    target(float(expected.gross), label="gross (bigger amounts expose rounding)")
    lab.check(base, month, joined, relieved)
