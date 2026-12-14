"""A deliberately buggy payroll calculator, used to show what payroll-testkit catches.

Bug 1: the overtime check drops minutes (``int(total) > 40``), so 40h59m earns no overtime.
Bug 2: money is computed in float and rounded with ``round()``, which can lose cents.
"""

from __future__ import annotations

from decimal import Decimal

from payroll_testkit import PayLine, PayResult, Timesheet


def buggy_calculate(timesheet: Timesheet) -> PayResult:
    total = sum(float(s.hours) for s in timesheet.shifts)
    rate = float(timesheet.hourly_rate)

    overtime = total - 40 if int(total) > 40 else 0.0  # BUG 1
    regular = total - overtime

    def line(code: str, hours: float, line_rate: float) -> PayLine:
        amount = round(hours * line_rate, 2)  # BUG 2: float math + round()
        return PayLine(code, Decimal(str(hours)), Decimal(str(line_rate)), Decimal(str(amount)))

    lines = []
    if regular:
        lines.append(line("REG", regular, rate))
    if overtime:
        lines.append(line("OT150", overtime, rate * 1.5))
    gross = sum((line.amount for line in lines), Decimal("0"))
    return PayResult(gross=gross, net=gross, lines=tuple(lines))
