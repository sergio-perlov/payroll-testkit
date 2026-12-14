"""Reference calculator: a small, readable implementation to compare real systems against."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from .model import PayLine, PayResult, Timesheet
from .money import round_money
from .rules.base import OvertimeRule


@dataclass(frozen=True)
class ReferenceCalculator:
    """Computes expected pay: hours x rate x multiplier per pay code, each line rounded to cents."""

    rule: OvertimeRule
    rounding: str = ROUND_HALF_UP

    def calculate(self, timesheet: Timesheet) -> PayResult:
        lines = []
        for code, minutes in self.rule.split_minutes(timesheet).items():
            if minutes == 0:
                continue
            hours = Decimal(minutes) / Decimal(60)
            rate = timesheet.hourly_rate * self.rule.multipliers[code]
            amount = round_money(hours * rate, self.rounding)
            lines.append(PayLine(code=code, hours=hours, rate=rate, amount=amount))
        gross = sum((line.amount for line in lines), Decimal("0"))
        return PayResult(gross=gross, net=gross, lines=tuple(lines))
