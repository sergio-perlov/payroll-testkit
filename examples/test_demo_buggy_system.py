"""Demo: payroll-testkit finds the bugs in examples/buggy_payroll.py.

The buggy tests are marked ``xfail(strict=True)``: CI stays green *because* the bugs are found.
Remove the marker to see Hypothesis shrink each bug to a minimal example.
"""

import pytest
from buggy_payroll import buggy_calculate
from hypothesis import given, settings

from payroll_testkit import FunctionSystem, ReferenceCalculator
from payroll_testkit.properties import check_all_invariants, check_matches_oracle
from payroll_testkit.rules import WeeklyOvertime
from payroll_testkit.strategies import boundary_workweeks, workweeks

oracle = ReferenceCalculator(WeeklyOvertime(threshold_hours=40))
buggy = FunctionSystem(buggy_calculate)


@pytest.mark.xfail(strict=True, reason="demo: overtime threshold ignores minutes")
@settings(max_examples=200)
@given(boundary_workweeks(threshold_hours=40))
def test_buggy_system_at_overtime_threshold(timesheet):
    check_matches_oracle(buggy, oracle, timesheet)


@pytest.mark.xfail(strict=True, reason="demo: float money loses cents")
@settings(max_examples=500)
@given(workweeks(max_days=4))
def test_buggy_system_on_regular_weeks(timesheet):
    check_matches_oracle(buggy, oracle, timesheet)


@given(workweeks())
def test_buggy_system_still_passes_simple_invariants(timesheet):
    # Invariants alone don't catch these bugs — that's why the oracle matters.
    check_all_invariants(buggy, timesheet)
