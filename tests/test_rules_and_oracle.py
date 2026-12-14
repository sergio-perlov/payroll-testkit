from datetime import datetime, timedelta
from decimal import Decimal

import pytest

from payroll_testkit import ReferenceCalculator, Shift, Timesheet
from payroll_testkit.rules import DailyTieredOvertime, WeeklyOvertime, israel_daily_overtime


def week(daily_minutes, rate="20.00"):
    monday = datetime(2026, 1, 5, 8, 0)
    shifts = tuple(
        Shift(monday + timedelta(days=i), monday + timedelta(days=i, minutes=m)) for i, m in enumerate(daily_minutes)
    )
    return Timesheet("E-1", Decimal(rate), shifts)


@pytest.mark.parametrize(
    "total_minutes, reg, ot",
    [(0, 0, 0), (2399, 2399, 0), (2400, 2400, 0), (2401, 2400, 1), (3000, 2400, 600)],
)
def test_weekly_overtime_split(total_minutes, reg, ot):
    ts = week([total_minutes]) if total_minutes else Timesheet("E-1", Decimal("20"))
    assert WeeklyOvertime().split_minutes(ts) == {"REG": reg, "OT150": ot}


def test_oracle_weekly_amounts():
    result = ReferenceCalculator(WeeklyOvertime()).calculate(week([600] * 5))  # 50 hours
    assert result.line("REG").amount == Decimal("800.00")
    assert result.line("OT150").amount == Decimal("300.00")
    assert result.gross == result.net == Decimal("1100.00")


def test_oracle_rounds_each_line_half_up():
    # 45h at 17.33: 40 * 17.33 = 693.20; 5 * 25.995 = 129.975 -> 129.98
    result = ReferenceCalculator(WeeklyOvertime()).calculate(week([540] * 5, rate="17.33"))
    assert result.line("OT150").amount == Decimal("129.98")
    assert result.gross == Decimal("823.18")


def test_daily_tiers():
    rule = israel_daily_overtime(regular_hours_per_day=Decimal("8.6"), first_tier_hours=2)
    split = rule.split_minutes(week([516 + 120 + 30]))  # 8.6h regular, 2h at 125%, 30 min at 150%
    assert split == {"REG": 516, "OT125": 120, "OT150": 30}


def test_daily_tier_requires_open_last_tier():
    with pytest.raises(ValueError):
        DailyTieredOvertime(480, tiers=((120, "OT125", Decimal("1.25")),))
