"""API tests: overtime pay through the HRMS REST API, designed by test technique.

Every case drives the real pipeline (Employee Checkin -> Attendance -> Overtime Slip -> Salary Slip) and
compares the paid overtime with the payroll-testkit oracle: every paid minute above the 8h shift is
paid at ``multiplier x rate``, rounded once to the cent.

Techniques:
  * Boundary values  - paid minutes 6h..10h minute by minute (threshold 480 and its neighbours),
                       break lengths around 0/30/60, check-in at shift start.
  * Equivalence      - hourly rate classes (cent, sub-dollar, minimum wage, fractional, typical, large),
                       multiplier classes, start-time classes, days-per-week classes.
  * Hypothesis       - (known 0.01h rounding modelled in the oracle, so it hunts for *new* bugs)
                       generated weeks with ``target()`` steering towards the biggest discrepancy,
                       plus ``@example`` boundary seeds; shrinking gives the minimal failing week.

Synthetic data only.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from decimal import Decimal

import pytest
from hypothesis import example, given, target
from hypothesis import strategies as st

from payroll_testkit.model import Shift, Timesheet

from .api_support import overtime_case, overtime_system, verify_overtime
from .system import FrappeHrmsOvertime

MON = date(2026, 1, 5)
SAT, SUN = date(2026, 1, 10), date(2026, 1, 11)


def shift(minutes: int, on: date = MON, start: time = time(9), brk: int = 0) -> Shift:
    begin = datetime.combine(on, start)
    return Shift(begin, begin + timedelta(minutes=minutes + brk), brk)


def hm(m: int) -> str:
    return f"{m // 60}h{m % 60:02d}m"


# --- boundary values: every paid minute from 6h to 10h -----------------------------------------------
@pytest.mark.parametrize("paid", overtime_case(range(360, 601)), ids=hm)
def test_paid_minutes_boundaries(hrms: FrappeHrmsOvertime, paid: int) -> None:
    verify_overtime(hrms, Timesheet("E-1", Decimal("40.00"), (shift(paid),)))


# --- equivalence classes: hourly rate x duration -----------------------------------------------------
RATES = {
    "cent": "0.01", "sub-dollar": "0.99", "one": "1.00", "min-wage": "7.25", "fraction-1/3": "33.33",
    "typical": "40.00", "odd-cents": "57.77", "high": "99.99", "very-high": "250.00", "max-class": "999.99",
}
DURATIONS = [479, 480, 481, 483, 540, 600]


RATE_CASES = [pytest.param(Decimal(r), *p.values, id=f"{name}-{hm(p.values[0])}", marks=p.marks)
              for name, r in RATES.items()
              for p in map(lambda v: v if hasattr(v, "values") else pytest.param(v),
                           overtime_case(DURATIONS, Decimal(r)))]


@pytest.mark.parametrize(("rate", "paid"), RATE_CASES)
def test_rate_classes(hrms: FrappeHrmsOvertime, rate: Decimal, paid: int) -> None:
    verify_overtime(hrms, Timesheet("E-1", rate, (shift(paid),)))


# --- equivalence classes: overtime multiplier --------------------------------------------------------
MULTIPLIERS = ["1", "1.25", "1.333", "1.5", "1.75", "2", "2.5", "3"]


MULT_CASES = [pytest.param(x, *p.values, id=f"x{x}-{hm(p.values[0])}", marks=p.marks)
              for x in MULTIPLIERS
              for p in map(lambda v: v if hasattr(v, "values") else pytest.param(v),
                           overtime_case([481, 483, 540], multiplier=Decimal(x)))]


@pytest.mark.parametrize(("multiplier", "paid"), MULT_CASES)
def test_multiplier_classes(hrms: FrappeHrmsOvertime, multiplier: str, paid: int) -> None:
    system = overtime_system(hrms, multiplier=Decimal(multiplier), tag=f"M{multiplier}")
    verify_overtime(system, Timesheet("E-1", Decimal("40.00"), (shift(paid),)), Decimal(multiplier))


# --- boundary values: unpaid break (OUT/IN punches inside the shift) ---------------------------------
BREAKS = [0, 1, 14, 15, 16, 29, 30, 31, 59, 60, 61, 120]


@pytest.mark.parametrize("paid", overtime_case([480, 483, 540]), ids=hm)
@pytest.mark.parametrize("brk", BREAKS, ids=lambda b: f"break{b}")
def test_unpaid_break(hrms: FrappeHrmsOvertime, brk: int, paid: int) -> None:
    verify_overtime(hrms, Timesheet("E-1", Decimal("40.00"), (shift(paid, brk=brk),)))


# --- equivalence classes: number of working days in the week -----------------------------------------
@pytest.mark.parametrize("paid", overtime_case([483, 540]), ids=hm)
@pytest.mark.parametrize("days", range(1, 8), ids=lambda d: f"{d}days")
def test_days_per_week(hrms: FrappeHrmsOvertime, days: int, paid: int) -> None:
    shifts = tuple(shift(paid, on=MON + timedelta(days=d)) for d in range(days))
    verify_overtime(hrms, Timesheet("E-1", Decimal("40.00"), shifts))


# --- equivalence classes: weekly off vs working day, with a x2 weekend multiplier --------------------
@pytest.mark.parametrize("paid", [480, 483, 540, 600], ids=hm)
@pytest.mark.parametrize("on", [MON, SAT, SUN], ids=["weekday", "saturday", "sunday"])
def test_weekend_multiplier(hrms: FrappeHrmsOvertime, on: date, paid: int) -> None:
    system = overtime_system(hrms, weekend_multiplier=Decimal("2"), tag="Weekend")
    multiplier = Decimal("2") if on in (SAT, SUN) else Decimal("1.5")
    verify_overtime(system, Timesheet("E-1", Decimal("40.00"), (shift(paid, on=on),)), multiplier)


# --- equivalence classes: when the shift starts (inside the 3h check-in window and later) ------------
STARTS = [time(6), time(6, 1), time(7), time(8, 59), time(9), time(9, 1), time(10), time(12), time(14)]


@pytest.mark.parametrize("paid", [480, 540], ids=hm)
@pytest.mark.parametrize("start", STARTS, ids=lambda t: t.strftime("%H%M"))
def test_start_time_classes(hrms: FrappeHrmsOvertime, start: time, paid: int) -> None:
    verify_overtime(hrms, Timesheet("E-1", Decimal("40.00"), (shift(paid, start=start),)))


# --- Hypothesis at full power: generated weeks, steered towards the largest discrepancy ---------------
@st.composite
def weeks(draw: st.DrawFn) -> Timesheet:
    days = draw(st.sets(st.integers(0, 6), min_size=1, max_size=6))
    shifts = []
    for d in sorted(days):
        on = MON + timedelta(days=d)
        start = datetime.combine(on, time(6)) + timedelta(minutes=draw(st.integers(0, 5 * 60)))
        paid = draw(st.one_of(st.integers(470, 490), st.integers(60, 12 * 60)))  # near the threshold, or anywhere
        brk = draw(st.sampled_from([0, 0, 0, 15, 30, 45]))
        shifts.append(Shift(start, start + timedelta(minutes=paid + brk), brk))
    rate = draw(st.decimals(min_value=Decimal("1.00"), max_value=Decimal("300.00"), places=2))
    return Timesheet("E-1", rate, tuple(shifts))


@given(timesheet=weeks())
@example(timesheet=Timesheet("E-1", Decimal("40.00"), (shift(481),)))
@example(timesheet=Timesheet("E-1", Decimal("7.25"), (shift(480),)))
@example(timesheet=Timesheet("E-1", Decimal("33.33"), tuple(shift(483, on=MON + timedelta(days=d)) for d in range(5))))
def test_generated_weeks(hrms: FrappeHrmsOvertime, timesheet: Timesheet) -> None:
    gap = verify_overtime(hrms, timesheet, raise_on_mismatch=False, model_known_bugs=True)
    target(float(abs(gap)), label="|overtime discrepancy|")
    assert gap == 0, verify_overtime.last_report


@given(paid=st.integers(360, 720), rate=st.sampled_from(list(RATES.values())),
       multiplier=st.sampled_from(MULTIPLIERS))
def test_generated_single_day(hrms: FrappeHrmsOvertime, paid: int, rate: str, multiplier: str) -> None:
    system = overtime_system(hrms, multiplier=Decimal(multiplier), tag=f"M{multiplier}")
    gap = verify_overtime(system, Timesheet("E-1", Decimal(rate), (shift(paid),)), Decimal(multiplier),
                          raise_on_mismatch=False, model_known_bugs=True)
    target(float(abs(gap)), label="|overtime discrepancy|")
    assert gap == 0, verify_overtime.last_report
