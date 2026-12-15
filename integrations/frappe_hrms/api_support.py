"""Shared helpers for the API test modules (``test_api_*.py``): oracles, systems per config, known-bug marks.

Known bugs are encoded as ``xfail(strict=True)`` on exactly the cases they affect, so:
  * the suite stays readable (a red test is a *new* finding),
  * a fix upstream turns the case into an XPASS -> strict failure -> we notice and drop the mark.
"""

from __future__ import annotations

from collections.abc import Iterable
from decimal import ROUND_HALF_EVEN, Decimal
from typing import Any

import pytest

from payroll_testkit import properties
from payroll_testkit.diff import compare, format_report
from payroll_testkit.model import PayLine, PayResult, Timesheet
from payroll_testkit.money import round_money
from payroll_testkit.oracle import ReferenceCalculator
from payroll_testkit.rules.daily_tiered import DailyTieredOvertime

from .system import FrappeHrmsOvertime, HrmsConfig

STANDARD_MINUTES = 8 * 60

# Bug 2 in docs/bugs-found.md: HRMS rounds overtime *hours* to 0.01 before multiplying by the rate.
# n minutes are exact in 0.01h only when n * 100 / 60 is an integer, i.e. n is a multiple of 3.
OT_ROUNDING = "HRMS rounds overtime hours to 0.01h before paying them (docs/bugs-found.md #2)"


#: Rounding of money on the lab site (System Settings -> rounding method). The lab uses Banker's rounding;
#: a site policy is not a bug, so every oracle rounds the way the site is configured to.
SITE_ROUNDING = ROUND_HALF_EVEN


def known_rounding_bug(paid: int, rate: Decimal = Decimal("40.00"), multiplier: Decimal = Decimal("1.5")) -> bool:
    """True when the 0.01h rounding changes the *paid amount* of a one-day case (not just the hours)."""
    over = max(0, paid - STANDARD_MINUTES)
    exact = round_money(Decimal(over) / 60 * rate * multiplier, SITE_ROUNDING)
    buggy = round_money(round_money(Decimal(over) / 60) * rate * multiplier, SITE_ROUNDING)
    return exact != buggy


def overtime_case(paid_values: Iterable[int], rate: Decimal = Decimal("40.00"),
                  multiplier: Decimal = Decimal("1.5")) -> list[Any]:
    """Parametrize values for one-day cases, with the known rounding bug marked exactly where it shows."""
    return [pytest.param(v, marks=pytest.mark.xfail(strict=True, reason=OT_ROUNDING))
            if known_rounding_bug(v, rate, multiplier) else v for v in paid_values]


_systems: dict[tuple[tuple[str, Any], ...], FrappeHrmsOvertime] = {}


def overtime_system(hrms: FrappeHrmsOvertime, **config: Any) -> FrappeHrmsOvertime:
    """One HRMS adapter per configuration (each config gets its own Overtime Type / Shift Type)."""
    key = tuple(sorted(config.items()))
    if key not in _systems:
        _systems[key] = FrappeHrmsOvertime(hrms.client, hrms.lab, HrmsConfig(**config))
    return _systems[key]


def overtime_oracle(timesheet: Timesheet, multiplier: Decimal, model_known_bugs: bool = False) -> PayResult:
    """Every paid minute above 8h a day at ``multiplier x rate``; HRMS pays regular hours elsewhere.

    ``model_known_bugs`` reproduces the known 0.01h rounding, so generated (Hypothesis) runs hunt for *new*
    discrepancies instead of rediscovering a filed one on every example.
    """
    if model_known_bugs:
        per_day: dict[Any, int] = {}
        for s in timesheet.shifts:
            per_day[s.work_date] = per_day.get(s.work_date, 0) + s.paid_minutes
        hours = sum((round_money(Decimal(max(0, m - STANDARD_MINUTES)) / 60) for m in per_day.values()), Decimal(0))
        amount = round_money(hours * timesheet.hourly_rate * multiplier, SITE_ROUNDING)
        lines = (PayLine("OT150", hours, timesheet.hourly_rate * multiplier, amount),) if amount else ()
        return PayResult(gross=amount, net=amount, lines=lines)
    rule = DailyTieredOvertime(regular_minutes_per_day=STANDARD_MINUTES, tiers=((None, "OT150", multiplier),))
    full = ReferenceCalculator(rule, rounding=SITE_ROUNDING).calculate(timesheet)
    lines = tuple(line for line in full.lines if line.code != "REG")
    total = sum((line.amount for line in lines), Decimal("0"))
    return PayResult(gross=total, net=total, lines=lines)


class _Verify:
    last_report: str = ""

    def __call__(self, system: FrappeHrmsOvertime, timesheet: Timesheet, multiplier: Decimal = Decimal("1.5"),
                 raise_on_mismatch: bool = True, model_known_bugs: bool = False) -> Decimal:
        """Run ``timesheet`` through HRMS; return ``actual gross - expected gross`` (0 when correct)."""
        expected = overtime_oracle(timesheet, multiplier, model_known_bugs)
        actual = system.calculate(timesheet)
        found = compare(expected, actual)
        ctx = f"{len(timesheet.shifts)} shifts, {timesheet.total_hours:.4f}h at {timesheet.hourly_rate}/h x{multiplier}"
        self.last_report = f"{format_report(found, ctx)}\n{system.last_trace}" if found else ""
        if found and raise_on_mismatch:
            raise AssertionError(self.last_report)
        properties.check_non_negative(actual)
        properties.check_gross_equals_lines(actual)
        properties.check_net_equals_gross_minus_deductions(actual)
        return actual.gross - expected.gross


verify_overtime = _Verify()
