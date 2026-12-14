"""Compare an actual pay result with the expected one and explain every difference."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from .model import PayResult
from .money import ZERO


@dataclass(frozen=True)
class Discrepancy:
    field: str
    expected: Decimal
    actual: Decimal

    @property
    def delta(self) -> Decimal:
        return self.actual - self.expected

    def __str__(self) -> str:
        sign = "+" if self.delta > 0 else ""
        return f"{self.field:<10} expected {self.expected:>10}  actual {self.actual:>10}  diff {sign}{self.delta}"


def compare(expected: PayResult, actual: PayResult, tolerance: Decimal = ZERO) -> list[Discrepancy]:
    """Line-by-line comparison (by pay code), then gross and net."""
    found: list[Discrepancy] = []
    codes = [line.code for line in expected.lines]
    codes += [line.code for line in actual.lines if line.code not in codes]
    for code in codes:
        exp = expected.line(code)
        act = actual.line(code)
        exp_amount = exp.amount if exp else ZERO
        act_amount = act.amount if act else ZERO
        if abs(exp_amount - act_amount) > tolerance:
            found.append(Discrepancy(code, exp_amount, act_amount))
    for name in ("gross", "net"):
        exp_value, act_value = getattr(expected, name), getattr(actual, name)
        if abs(exp_value - act_value) > tolerance:
            found.append(Discrepancy(name.upper(), exp_value, act_value))
    return found


def format_report(discrepancies: list[Discrepancy], context: str = "") -> str:
    if not discrepancies:
        return "No discrepancies."
    header = "Payroll discrepancies" + (f" for {context}" if context else "") + ":"
    return "\n".join([header, *(f"  {d}" for d in discrepancies)])
