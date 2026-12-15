"""Israel: Hours of Work and Rest Law, simplified reference pack assembled from the generic blocks.

Defaults (every number is a parameter, adjust to the employment arrangement or collective agreement):
  * weekly regular cap 42h; 5-day week: 8.6h a day and one shorter 7.6h day (Thursday by default),
    4 x 8.6 + 7.6 = 42h; 6-day week: 8h a day;
  * night shift (>= 2h between 22:00 and 06:00): norm 7h;
  * overtime: first 2h at 125%, then 150%;
  * weekly rest day (Saturday by default) and listed holidays: 150%, then 175% for 2h, then 200%.

Public source: Hours of Work and Rest Law, 5711-1951, and the 2018 extension order (42-hour week).
A testing oracle, not legal advice. Holiday dates are supplied by the user (no bundled calendars, VISION §5).
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date
from decimal import Decimal

from .tiered import Ladder, NightAwareNorm, RestDays, TieredOvertime

DAILY_NORM = {5: 516, 6: 480}  # minutes
SHORT_DAY_MINUTES = 456  # 7.6h: the shorter day of a 5-day week
THURSDAY, SATURDAY, SUNDAY = 3, 5, 6


def israel_hours_of_work(
    days_per_week: int = 5,
    *,
    weekly_hours: int = 42,
    short_weekday: int = THURSDAY,
    night_norm_minutes: int = 420,
    rest_weekdays: Iterable[int] = (SATURDAY,),
    holidays: Iterable[date] = (),
) -> TieredOvertime:
    if days_per_week not in DAILY_NORM:
        raise ValueError(f"days_per_week must be 5 or 6, not {days_per_week}")
    daily = DAILY_NORM[days_per_week]
    return TieredOvertime(
        norm=NightAwareNorm(day_minutes=daily, night_minutes=night_norm_minutes,
                            by_weekday={short_weekday: SHORT_DAY_MINUTES} if days_per_week == 5 else {}),
        ladder=Ladder((120, "OT125", Decimal("1.25")), (None, "OT150", Decimal("1.5"))),
        rest_days=RestDays(
            weekdays=frozenset(rest_weekdays),
            holidays=frozenset(holidays),
            ladder=Ladder((daily, "REST150", Decimal("1.5")), (120, "REST175", Decimal("1.75")),
                          (None, "REST200", Decimal("2"))),
        ),
        weekly_regular_cap=weekly_hours * 60,
        week_starts=SUNDAY,
    )
