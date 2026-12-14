"""Core data model: shifts, timesheets and pay results."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from decimal import Decimal

from .money import ZERO, to_decimal

MINUTE = timedelta(minutes=1)


@dataclass(frozen=True)
class Shift:
    """One worked shift. A shift that crosses midnight belongs to the day it started."""

    start: datetime
    end: datetime
    unpaid_break_minutes: int = 0

    def __post_init__(self) -> None:
        if self.end <= self.start:
            raise ValueError(f"Shift must end after it starts: {self.start} -> {self.end}")
        if self.unpaid_break_minutes < 0:
            raise ValueError("Break cannot be negative")
        if self.unpaid_break_minutes >= self.duration_minutes:
            raise ValueError("Break must be shorter than the shift")

    @property
    def duration_minutes(self) -> int:
        return (self.end - self.start) // MINUTE

    @property
    def paid_minutes(self) -> int:
        return self.duration_minutes - self.unpaid_break_minutes

    @property
    def hours(self) -> Decimal:
        """Paid hours as an exact Decimal (minutes / 60)."""
        return Decimal(self.paid_minutes) / Decimal(60)

    @property
    def work_date(self) -> date:
        return self.start.date()


@dataclass(frozen=True)
class Timesheet:
    """Shifts of one employee for one pay period (for weekly rules: one workweek)."""

    employee_id: str
    hourly_rate: Decimal
    shifts: tuple[Shift, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "hourly_rate", to_decimal(self.hourly_rate))
        if self.hourly_rate < 0:
            raise ValueError("Hourly rate cannot be negative")

    @property
    def total_minutes(self) -> int:
        return sum(s.paid_minutes for s in self.shifts)

    @property
    def total_hours(self) -> Decimal:
        return Decimal(self.total_minutes) / Decimal(60)

    def minutes_by_day(self) -> dict[date, int]:
        days: dict[date, int] = defaultdict(int)
        for s in self.shifts:
            days[s.work_date] += s.paid_minutes
        return dict(sorted(days.items()))

    def with_shift(self, shift: Shift) -> Timesheet:
        return replace(self, shifts=self.shifts + (shift,))


@dataclass(frozen=True)
class PayLine:
    """One line of a payslip, e.g. regular hours or overtime at 150%."""

    code: str
    hours: Decimal
    rate: Decimal
    amount: Decimal


@dataclass(frozen=True)
class PayResult:
    """What a payroll system reports. ``gross`` and ``net`` are as reported, not recomputed."""

    gross: Decimal
    net: Decimal
    lines: tuple[PayLine, ...] = ()
    deductions: dict[str, Decimal] = field(default_factory=dict)

    @property
    def lines_total(self) -> Decimal:
        return sum((line.amount for line in self.lines), ZERO)

    @property
    def deductions_total(self) -> Decimal:
        return sum(self.deductions.values(), ZERO)

    def line(self, code: str) -> PayLine | None:
        return next((line for line in self.lines if line.code == code), None)
