"""Rule interface: a rule splits worked hours into pay codes with multipliers."""

from __future__ import annotations

from decimal import Decimal
from typing import Protocol

from ..model import Timesheet


class OvertimeRule(Protocol):
    """Splits a timesheet's minutes into pay codes, e.g. {"REG": 2400, "OT150": 120}."""

    #: Pay code -> rate multiplier, e.g. {"REG": Decimal("1"), "OT150": Decimal("1.5")}
    multipliers: dict[str, Decimal]

    def split_minutes(self, timesheet: Timesheet) -> dict[str, int]: ...
