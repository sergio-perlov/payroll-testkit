"""Generic overtime building blocks and the jurisdiction packs built from them (US, Israel).

Boundaries first (VISION §6.10, §11.3): 1 minute below / at / above every threshold.
"""

from datetime import date, datetime, time, timedelta
from decimal import Decimal

import pytest
from hypothesis import assume, given
from hypothesis import strategies as st

from payroll_testkit import ReferenceCalculator, Shift, Timesheet
from payroll_testkit.rules import (
    FixedNorm,
    Ladder,
    NightAwareNorm,
    RestDays,
    TieredOvertime,
    WeeklyOvertime,
    israel_hours_of_work,
    us_flsa,
)
from payroll_testkit.strategies import workweeks

SUN = date(2026, 1, 4)  # an Israeli workweek starts on Sunday
SAT = date(2026, 1, 10)
LADDER = Ladder((120, "OT125", Decimal("1.25")), (None, "OT150", Decimal("1.5")))


def day(on: date, minutes: int, start: time = time(8)) -> Shift:
    begin = datetime.combine(on, start)
    return Shift(begin, begin + timedelta(minutes=minutes))


def sheet(*shifts: Shift, rate: str = "40.00") -> Timesheet:
    return Timesheet("E-1", Decimal(rate), shifts)


# --- Ladder -----------------------------------------------------------------------------------------------
@pytest.mark.parametrize(("over", "expected"), [
    (0, {"OT125": 0, "OT150": 0}), (1, {"OT125": 1, "OT150": 0}), (119, {"OT125": 119, "OT150": 0}),
    (120, {"OT125": 120, "OT150": 0}), (121, {"OT125": 120, "OT150": 1}), (600, {"OT125": 120, "OT150": 480}),
])
def test_ladder_climbs_tier_by_tier(over: int, expected: dict[str, int]) -> None:
    assert LADDER.split(over) == expected


def test_ladder_needs_an_open_last_step() -> None:
    with pytest.raises(ValueError):
        Ladder((120, "OT125", Decimal("1.25")))


# --- daily norm -------------------------------------------------------------------------------------------
@pytest.mark.parametrize(("minutes", "reg", "ot125", "ot150"), [
    (515, 515, 0, 0), (516, 516, 0, 0), (517, 516, 1, 0),
    (635, 516, 119, 0), (636, 516, 120, 0), (637, 516, 120, 1),
])
def test_daily_norm_boundaries(minutes: int, reg: int, ot125: int, ot150: int) -> None:
    rule = TieredOvertime(norm=FixedNorm(516), ladder=LADDER)
    assert rule.split_minutes(sheet(day(SUN, minutes))) == {"REG": reg, "OT125": ot125, "OT150": ot150}


# --- night-aware norm: a shift with >= 2h between 22:00 and 06:00 gets the shorter norm ---------------------
NIGHT = NightAwareNorm(day_minutes=516, night_minutes=420)


@pytest.mark.parametrize(("minutes", "night"), [(119, False), (120, True)], ids=["119min", "120min"])
def test_night_shift_needs_two_night_hours(minutes: int, night: bool) -> None:
    assert NIGHT.is_night([day(SUN, minutes, time(22))]) is night


@pytest.mark.parametrize(("start", "night_minutes"), [
    (time(14), 0), (time(20), 0), (time(21), 60), (time(21, 59), 119), (time(22), 120), (time(23), 120),
    (time(3, 59), 120), (time(4), 120), (time(4, 1), 119), (time(5), 60), (time(6), 0),
])
def test_night_minutes_boundaries(start: time, night_minutes: int) -> None:
    assert NIGHT.minutes_at_night([day(SUN, 120, start)]) == night_minutes


@pytest.mark.parametrize(("minutes", "reg", "ot"), [(419, 419, 0), (420, 420, 0), (421, 420, 1)])
def test_night_shift_uses_the_shorter_norm(minutes: int, reg: int, ot: int) -> None:
    rule = TieredOvertime(norm=NIGHT, ladder=LADDER)
    split = rule.split_minutes(sheet(day(SUN, minutes, time(22))))
    assert (split["REG"], split["OT125"] + split["OT150"]) == (reg, ot)


# --- weekly cap: regular minutes beyond the weekly cap become overtime (no double counting) -----------------
def test_weekly_cap_turns_excess_regular_into_overtime() -> None:
    rule = TieredOvertime(norm=FixedNorm(516), ladder=LADDER, weekly_regular_cap=42 * 60, week_starts=6)
    five = sheet(*(day(SUN + timedelta(days=i), 516) for i in range(5)))  # 43h of regular days
    assert rule.split_minutes(five) == {"REG": 2520, "OT125": 60, "OT150": 0}


@pytest.mark.parametrize(("extra", "reg", "ot"), [(-1, 2519, 0), (0, 2520, 0), (1, 2520, 1)])
def test_weekly_cap_boundaries(extra: int, reg: int, ot: int) -> None:
    rule = TieredOvertime(norm=FixedNorm(600), ladder=LADDER, weekly_regular_cap=2520, week_starts=6)
    days = [day(SUN + timedelta(days=i), 504) for i in range(4)] + [day(SUN + timedelta(days=4), 504 + extra)]
    split = rule.split_minutes(sheet(*days))
    assert (split["REG"], split["OT125"] + split["OT150"]) == (reg, ot)


def test_weekly_cap_resets_each_week() -> None:
    rule = TieredOvertime(norm=FixedNorm(600), ladder=LADDER, weekly_regular_cap=600, week_starts=6)
    split = rule.split_minutes(sheet(day(SAT, 600), day(SAT + timedelta(days=1), 600)))  # Sat, then next Sunday
    assert split["REG"] == 1200


# --- rest days and holidays ---------------------------------------------------------------------------------
REST = RestDays(weekdays=frozenset({5}), holidays=frozenset({date(2026, 1, 6)}),
                ladder=Ladder((516, "REST150", Decimal("1.5")), (120, "REST175", Decimal("1.75")),
                              (None, "REST200", Decimal("2"))))


@pytest.mark.parametrize(("on", "rest"), [(SAT, True), (date(2026, 1, 6), True), (SUN, False),
                                          (date(2026, 1, 9), False)], ids=["saturday", "holiday", "sunday", "friday"])
def test_rest_day_calendar(on: date, rest: bool) -> None:
    assert REST.is_rest_day(on) is rest


@pytest.mark.parametrize(("minutes", "r150", "r175", "r200"), [
    (516, 516, 0, 0), (517, 516, 1, 0), (636, 516, 120, 0), (637, 516, 120, 1),
])
def test_rest_day_ladder(minutes: int, r150: int, r175: int, r200: int) -> None:
    rule = TieredOvertime(norm=FixedNorm(516), ladder=LADDER, rest_days=REST)
    split = rule.split_minutes(sheet(day(SAT, minutes)))
    assert (split["REG"], split["REST150"], split["REST175"], split["REST200"]) == (0, r150, r175, r200)


def test_rest_day_minutes_do_not_use_the_weekly_regular_cap() -> None:
    rule = TieredOvertime(norm=FixedNorm(600), ladder=LADDER, rest_days=REST, weekly_regular_cap=600, week_starts=6)
    split = rule.split_minutes(sheet(day(SAT, 300), day(SAT - timedelta(days=1), 600)))
    assert split["REG"] == 600 and split["REST150"] == 300


# --- jurisdiction packs -------------------------------------------------------------------------------------
def test_israel_five_day_week_defaults() -> None:
    rule = israel_hours_of_work()
    result = ReferenceCalculator(rule).calculate(sheet(day(SUN, 516 + 120 + 60)))
    assert {line.code: line.amount for line in result.lines} == {
        "REG": Decimal("344.00"), "OT125": Decimal("100.00"), "OT150": Decimal("60.00")}


@pytest.mark.parametrize(("days", "norm"), [(5, 516), (6, 480)])
def test_israel_norm_depends_on_the_week(days: int, norm: int) -> None:
    split = israel_hours_of_work(days_per_week=days).split_minutes(sheet(day(SUN, norm + 1)))
    assert (split["REG"], split["OT125"]) == (norm, 1)


def test_israel_shabbat_is_paid_at_150() -> None:
    result = ReferenceCalculator(israel_hours_of_work()).calculate(sheet(day(SAT, 60)))
    assert [(line.code, line.amount) for line in result.lines] == [("REST150", Decimal("60.00"))]


def test_israel_rejects_unknown_week() -> None:
    with pytest.raises(ValueError):
        israel_hours_of_work(days_per_week=4)


def test_us_pack_is_the_weekly_rule() -> None:
    assert us_flsa() == WeeklyOvertime()


# --- invariant for every rule (VISION §8 Phase 1): the split loses and invents no minute --------------------
RULES = {
    "israel-5": israel_hours_of_work(), "israel-6": israel_hours_of_work(days_per_week=6),
    "us": us_flsa(), "night+weekly": TieredOvertime(norm=NIGHT, ladder=LADDER, weekly_regular_cap=2520),
}


@pytest.mark.parametrize("rule", list(RULES.values()), ids=list(RULES))
@given(ts=workweeks())
def test_split_minutes_sum_to_total(rule, ts: Timesheet) -> None:
    split = rule.split_minutes(ts)
    assert sum(split.values()) == ts.total_minutes
    assert set(split) == set(rule.multipliers)


@given(ts=workweeks(), extra=st.integers(1, 120))
def test_israel_more_work_never_pays_less(ts: Timesheet, extra: int) -> None:
    assume(ts.shifts)
    calc = ReferenceCalculator(israel_hours_of_work())
    last = ts.shifts[-1]
    longer = Timesheet(ts.employee_id, ts.hourly_rate, ts.shifts[:-1] + (
        Shift(last.start, last.end + timedelta(minutes=extra), last.unpaid_break_minutes),))
    assert calc.calculate(longer).gross >= calc.calculate(ts).gross


# --- per-weekday norm: Israel 5-day week = 4 x 8.6h + one 7.6h day (Thursday) = 42h --------------------------
THU = date(2026, 1, 8)


@pytest.mark.parametrize(("minutes", "reg", "ot"), [(455, 455, 0), (456, 456, 0), (457, 456, 1)])
def test_israel_fifth_day_is_7_6_hours(minutes: int, reg: int, ot: int) -> None:
    split = israel_hours_of_work().split_minutes(sheet(day(THU, minutes)))
    assert (split["REG"], split["OT125"]) == (reg, ot)


def test_israel_full_five_day_week_has_no_overtime() -> None:
    week = [day(SUN + timedelta(days=i), 516) for i in range(4)] + [day(THU, 456)]
    assert israel_hours_of_work().split_minutes(sheet(*week)) == {
        "REG": 2520, "OT125": 0, "OT150": 0, "REST150": 0, "REST175": 0, "REST200": 0}


def test_israel_short_day_is_configurable() -> None:
    split = israel_hours_of_work(short_weekday=6).split_minutes(sheet(day(SUN, 457)))  # Sunday as the short day
    assert (split["REG"], split["OT125"]) == (456, 1)


def test_israel_six_day_week_has_no_short_day() -> None:
    split = israel_hours_of_work(days_per_week=6).split_minutes(sheet(day(THU, 480)))
    assert (split["REG"], split["OT125"]) == (480, 0)


def test_night_norm_wins_over_the_short_day() -> None:
    split = israel_hours_of_work().split_minutes(sheet(day(THU, 421, time(22))))
    assert (split["REG"], split["OT125"]) == (420, 1)


@pytest.mark.parametrize(("weekday", "norm"), [(0, 516), (3, 456)])
def test_night_aware_norm_by_weekday(weekday: int, norm: int) -> None:
    rule = NightAwareNorm(day_minutes=516, night_minutes=420, by_weekday={3: 456})
    on = SUN + timedelta(days=(weekday - SUN.weekday()) % 7)
    assert rule.regular_minutes(on, [day(on, 60)]) == norm
