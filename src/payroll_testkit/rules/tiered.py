"""Generic overtime building blocks. Jurisdiction packs (``us_flsa``, ``israel``) are assembled from these.

* ``Ladder``         - overtime minutes climb tiers: e.g. 2h at 125%, then 150%.
* ``FixedNorm``      - the same regular-minutes norm every day.
* ``NightAwareNorm`` - a shorter norm on days with enough minutes in a night window.
* ``RestDays``       - weekly rest days and holidays, paid by their own ladder.
* ``TieredOvertime`` - combines them, with an optional weekly cap on regular minutes.

Each rule only *splits minutes into pay codes*; ``ReferenceCalculator`` prices them. A minute is counted
once: never both as weekly and daily overtime. Simplified reference models, not legal advice.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Protocol

from ..model import MINUTE, Shift, Timesheet

Step = tuple[int | None, str, Decimal]  # (length in minutes, None = the rest; pay code; multiplier)


class Ladder:
    """Tiers climbed in order. The last tier is open-ended."""

    def __init__(self, *steps: Step) -> None:
        if not steps or steps[-1][0] is not None:
            raise ValueError("The last step of a ladder must be open-ended (length None)")
        self.steps: tuple[Step, ...] = steps

    @property
    def multipliers(self) -> dict[str, Decimal]:
        return {code: mult for _, code, mult in self.steps}

    def split(self, minutes: int) -> dict[str, int]:
        result = dict.fromkeys(self.multipliers, 0)
        for length, code, _ in self.steps:
            take = minutes if length is None else min(minutes, length)
            result[code] += take
            minutes -= take
        return result

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Ladder) and other.steps == self.steps

    def __hash__(self) -> int:
        return hash(self.steps)

    def __repr__(self) -> str:
        return f"Ladder{self.steps!r}"


class DailyNorm(Protocol):
    def regular_minutes(self, day: date, shifts: Sequence[Shift]) -> int: ...


@dataclass(frozen=True)
class FixedNorm:
    minutes: int

    def regular_minutes(self, day: date, shifts: Sequence[Shift]) -> int:
        return self.minutes


@dataclass(frozen=True)
class NightAwareNorm:
    """``night_minutes`` norm when the day's shifts have at least ``min_night`` clock minutes in the window
    (default 22:00-06:00), otherwise ``day_minutes`` - or ``by_weekday[day.weekday()]`` for days listed there
    (e.g. one shorter day in a 5-day week). The night norm wins. Night minutes are clock time; breaks are not
    subtracted."""

    day_minutes: int
    night_minutes: int
    min_night: int = 120
    window: tuple[time, time] = (time(22), time(6))
    by_weekday: dict[int, int] = field(default_factory=dict)

    def night_minutes_of(self, shift: Shift) -> int:
        total = 0
        first = shift.start.date() - timedelta(days=1)
        for offset in range((shift.end.date() - first).days + 1):
            begin = datetime.combine(first + timedelta(days=offset), self.window[0])
            end = datetime.combine(first + timedelta(days=offset + 1), self.window[1])
            overlap = min(end, shift.end) - max(begin, shift.start)
            total += max(overlap // MINUTE, 0)
        return total

    def minutes_at_night(self, shifts: Sequence[Shift]) -> int:
        return sum(self.night_minutes_of(s) for s in shifts)

    def is_night(self, shifts: Sequence[Shift]) -> bool:
        return self.minutes_at_night(shifts) >= self.min_night

    def regular_minutes(self, day: date, shifts: Sequence[Shift]) -> int:
        if self.is_night(shifts):
            return self.night_minutes
        return self.by_weekday.get(day.weekday(), self.day_minutes)


@dataclass(frozen=True)
class RestDays:
    """Weekly rest days (``date.weekday()``: Monday 0 ... Sunday 6) and holidays, paid by ``ladder``."""

    weekdays: frozenset[int]
    ladder: Ladder
    holidays: frozenset[date] = frozenset()

    def is_rest_day(self, day: date) -> bool:
        return day.weekday() in self.weekdays or day in self.holidays


@dataclass(frozen=True)
class TieredOvertime:
    """Daily norm -> regular; the rest climbs ``ladder``. Optional weekly cap on regular minutes
    (weeks start on ``week_starts``, a ``date.weekday()`` value). Rest days use their own ladder and
    do not count toward the weekly cap."""

    norm: DailyNorm
    ladder: Ladder
    rest_days: RestDays | None = None
    weekly_regular_cap: int | None = None
    week_starts: int = 0
    multipliers: dict[str, Decimal] = field(init=False)

    def __post_init__(self) -> None:
        codes = {"REG": Decimal("1"), **self.ladder.multipliers}
        if self.rest_days:
            codes.update(self.rest_days.ladder.multipliers)
        object.__setattr__(self, "multipliers", codes)

    def _week(self, day: date) -> date:
        return day - timedelta(days=(day.weekday() - self.week_starts) % 7)

    def split_minutes(self, timesheet: Timesheet) -> dict[str, int]:
        result = dict.fromkeys(self.multipliers, 0)
        shifts_by_day: dict[date, list[Shift]] = {}
        for s in timesheet.shifts:
            shifts_by_day.setdefault(s.work_date, []).append(s)
        regular_in_week: dict[date, int] = {}
        for day, minutes in timesheet.minutes_by_day().items():
            if self.rest_days and self.rest_days.is_rest_day(day):
                parts = self.rest_days.ladder.split(minutes)
            else:
                regular = min(minutes, self.norm.regular_minutes(day, shifts_by_day[day]))
                if self.weekly_regular_cap is not None:
                    used = regular_in_week.get(self._week(day), 0)
                    regular = min(regular, max(self.weekly_regular_cap - used, 0))
                    regular_in_week[self._week(day)] = used + regular
                parts = {"REG": regular, **self.ladder.split(minutes - regular)}
            for code, value in parts.items():
                result[code] += value
        return result
