"""How payroll-testkit talks to the system under test."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from ..model import PayResult, Timesheet


class PayrollSystem(Protocol):
    """Anything that turns a timesheet into a pay result: a Python function, an API, a UI flow."""

    def calculate(self, timesheet: Timesheet) -> PayResult: ...


@dataclass(frozen=True)
class FunctionSystem:
    """Wrap a plain function as a PayrollSystem."""

    func: Callable[[Timesheet], PayResult]

    def calculate(self, timesheet: Timesheet) -> PayResult:
        return self.func(timesheet)
