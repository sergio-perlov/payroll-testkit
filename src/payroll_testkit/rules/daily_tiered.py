"""Daily tiered overtime, e.g. first 2 overtime hours at 125%, the rest at 150%.

``israel_daily_overtime()`` returns a simplified configuration in the spirit of Israeli
practice. Thresholds depend on the work arrangement (5- or 6-day week, night shifts, etc.),
so every number is a parameter. This is a testing oracle, not legal advice.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from ..model import Timesheet


@dataclass(frozen=True)
class DailyTieredOvertime:
    regular_minutes_per_day: int
    #: Overtime tiers in order: (length in minutes or None for "the rest", pay code, multiplier)
    tiers: tuple[tuple[int | None, str, Decimal], ...]
    multipliers: dict[str, Decimal] = field(init=False)

    def __post_init__(self) -> None:
        if not self.tiers or self.tiers[-1][0] is not None:
            raise ValueError("The last tier must be open-ended (length None)")
        codes = {"REG": Decimal("1")}
        codes.update({code: mult for _, code, mult in self.tiers})
        object.__setattr__(self, "multipliers", codes)

    def split_minutes(self, timesheet: Timesheet) -> dict[str, int]:
        result = {code: 0 for code in self.multipliers}
        for minutes in timesheet.minutes_by_day().values():
            regular = min(minutes, self.regular_minutes_per_day)
            result["REG"] += regular
            left = minutes - regular
            for length, code, _ in self.tiers:
                take = left if length is None else min(left, length)
                result[code] += take
                left -= take
        return result


def israel_daily_overtime(
    regular_hours_per_day: Decimal = Decimal("8.6"),
    first_tier_hours: int = 2,
) -> DailyTieredOvertime:
    """Simplified: regular day, then ``first_tier_hours`` at 125%, then 150%.

    Defaults assume a 5-day week; adjust for your arrangement.
    """
    regular_minutes = int(regular_hours_per_day * 60)
    return DailyTieredOvertime(
        regular_minutes_per_day=regular_minutes,
        tiers=(
            (first_tier_hours * 60, "OT125", Decimal("1.25")),
            (None, "OT150", Decimal("1.5")),
        ),
    )
