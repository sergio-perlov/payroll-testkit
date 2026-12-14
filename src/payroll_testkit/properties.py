"""Properties every payroll system should satisfy, whatever its country or rules.

Each check raises ``AssertionError`` with a readable explanation, so it works inside any
pytest test — with or without Hypothesis.
"""

from __future__ import annotations

from decimal import Decimal

from .adapters.base import PayrollSystem
from .diff import compare, format_report
from .model import PayResult, Shift, Timesheet
from .money import ZERO


def check_gross_equals_lines(result: PayResult, tolerance: Decimal = ZERO) -> None:
    """Reported gross equals the sum of the payslip lines."""
    if result.lines and abs(result.gross - result.lines_total) > tolerance:
        raise AssertionError(f"Gross {result.gross} != sum of lines {result.lines_total}")


def check_net_equals_gross_minus_deductions(result: PayResult, tolerance: Decimal = ZERO) -> None:
    """Net equals gross minus all deductions, to the cent."""
    expected = result.gross - result.deductions_total
    if abs(result.net - expected) > tolerance:
        raise AssertionError(
            f"Net {result.net} != gross {result.gross} - deductions {result.deductions_total} = {expected}"
        )


def check_non_negative(result: PayResult) -> None:
    """No negative hours, amounts or gross."""
    if result.gross < 0:
        raise AssertionError(f"Negative gross: {result.gross}")
    for line in result.lines:
        if line.hours < 0 or line.amount < 0:
            raise AssertionError(f"Negative line: {line}")


def check_deterministic(system: PayrollSystem, timesheet: Timesheet) -> None:
    """The same input gives the same output."""
    first, second = system.calculate(timesheet), system.calculate(timesheet)
    if first != second:
        raise AssertionError(f"Recalculation changed the result:\n  first:  {first}\n  second: {second}")


def check_more_work_never_pays_less(
    system: PayrollSystem, timesheet: Timesheet, extra: Shift, tolerance: Decimal = ZERO
) -> None:
    """Adding a shift can never reduce gross pay."""
    before = system.calculate(timesheet).gross
    after = system.calculate(timesheet.with_shift(extra)).gross
    if after + tolerance < before:
        raise AssertionError(f"Adding {extra.hours}h reduced gross pay: {before} -> {after}")


def check_matches_oracle(
    system: PayrollSystem, oracle: PayrollSystem, timesheet: Timesheet, tolerance: Decimal = ZERO
) -> None:
    """Differential test: the system agrees with the reference calculator line by line."""
    expected = oracle.calculate(timesheet)
    actual = system.calculate(timesheet)
    found = compare(expected, actual, tolerance)
    if found:
        context = f"{len(timesheet.shifts)} shifts, {timesheet.total_hours:.4f}h at {timesheet.hourly_rate}/h"
        raise AssertionError(format_report(found, context))


def check_all_invariants(system: PayrollSystem, timesheet: Timesheet, tolerance: Decimal = ZERO) -> PayResult:
    """Run every single-result invariant. Returns the result for further checks."""
    result = system.calculate(timesheet)
    check_non_negative(result)
    check_gross_equals_lines(result, tolerance)
    check_net_equals_gross_minus_deductions(result, tolerance)
    return result
