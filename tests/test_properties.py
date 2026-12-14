from datetime import timedelta
from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from payroll_testkit import FunctionSystem, PayLine, PayResult, ReferenceCalculator, compare
from payroll_testkit.properties import (
    check_all_invariants,
    check_deterministic,
    check_gross_equals_lines,
    check_matches_oracle,
    check_more_work_never_pays_less,
    check_net_equals_gross_minus_deductions,
)
from payroll_testkit.rules import WeeklyOvertime, israel_daily_overtime
from payroll_testkit.strategies import boundary_workweeks, shifts, workweeks

weekly = ReferenceCalculator(WeeklyOvertime())
daily = ReferenceCalculator(israel_daily_overtime())


@given(workweeks())
def test_reference_satisfies_invariants(ts):
    check_all_invariants(weekly, ts)
    check_all_invariants(daily, ts)
    check_deterministic(weekly, ts)


@given(workweeks(max_days=6), st.data())
def test_more_work_never_pays_less_for_reference(ts, data):
    # A new shift on Sunday, the only day workweeks(max_days=6) may leave free or reuse.
    sunday = ts.shifts[0].work_date + timedelta(days=6 - ts.shifts[0].work_date.weekday())
    extra = data.draw(shifts(day=sunday))
    # Rounding each line can move gross by up to one cent per line.
    check_more_work_never_pays_less(weekly, ts, extra, tolerance=Decimal("0.02"))


@given(boundary_workweeks())
def test_boundary_weeks_land_near_threshold(ts):
    assert abs(ts.total_minutes - 2400) <= 2


@given(workweeks())
def test_system_identical_to_oracle_passes(ts):
    check_matches_oracle(FunctionSystem(weekly.calculate), weekly, ts)


def test_inconsistent_results_are_reported():
    bad = PayResult(
        gross=Decimal("100.00"),
        net=Decimal("95.00"),
        lines=(PayLine("REG", Decimal(5), Decimal(20), Decimal("100.01")),),
        deductions={"tax": Decimal("4.00")},
    )
    with pytest.raises(AssertionError, match="sum of lines"):
        check_gross_equals_lines(bad)
    with pytest.raises(AssertionError, match="deductions"):
        check_net_equals_gross_minus_deductions(bad)


def test_compare_lists_line_gross_and_net():
    expected = PayResult(Decimal("10"), Decimal("10"), (PayLine("REG", Decimal(1), Decimal(10), Decimal("10")),))
    actual = PayResult(Decimal("9"), Decimal("9"), (PayLine("REG", Decimal(1), Decimal(10), Decimal("9")),))
    assert [d.field for d in compare(expected, actual)] == ["REG", "GROSS", "NET"]
    assert compare(expected, actual, tolerance=Decimal("1")) == []
