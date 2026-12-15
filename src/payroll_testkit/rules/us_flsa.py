"""US federal (FLSA-style) weekly overtime.

Simplified reference rule: hours above the weekly threshold are paid at 1.5x.
State rules (e.g. daily overtime in California) are not included.
This is a testing oracle, not legal advice — verify against current law for your case.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from ..model import Timesheet


@dataclass(frozen=True)
class WeeklyOvertime:
    threshold_hours: int = 40
    multiplier: Decimal = Decimal("1.5")
    multipliers: dict[str, Decimal] = field(init=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "multipliers", {"REG": Decimal("1"), "OT150": self.multiplier})

    def split_minutes(self, timesheet: Timesheet) -> dict[str, int]:
        """Expects one workweek per timesheet."""
        threshold = self.threshold_hours * 60
        total = timesheet.total_minutes
        return {"REG": min(total, threshold), "OT150": max(total - threshold, 0)}


def us_flsa(threshold_hours: int = 40) -> WeeklyOvertime:
    """US federal pack: 1.5x above ``threshold_hours`` per workweek."""
    return WeeklyOvertime(threshold_hours=threshold_hours)
