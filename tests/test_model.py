from datetime import date, datetime
from decimal import Decimal

import pytest

from payroll_testkit import Shift, Timesheet
from payroll_testkit.money import money_close, round_money, to_decimal


def test_shift_hours_are_exact():
    s = Shift(datetime(2026, 1, 5, 9, 0), datetime(2026, 1, 5, 17, 20), unpaid_break_minutes=30)
    assert s.paid_minutes == 470
    assert s.hours * 60 == Decimal(470)


def test_overnight_shift_belongs_to_start_day():
    s = Shift(datetime(2026, 1, 5, 22, 0), datetime(2026, 1, 6, 6, 0))
    assert s.work_date == date(2026, 1, 5)
    assert s.paid_minutes == 480


@pytest.mark.parametrize(
    "start, end, brk",
    [
        (datetime(2026, 1, 5, 9), datetime(2026, 1, 5, 9), 0),
        (datetime(2026, 1, 5, 9), datetime(2026, 1, 5, 8), 0),
        (datetime(2026, 1, 5, 9), datetime(2026, 1, 5, 10), 60),
        (datetime(2026, 1, 5, 9), datetime(2026, 1, 5, 10), -1),
    ],
)
def test_invalid_shifts_are_rejected(start, end, brk):
    with pytest.raises(ValueError):
        Shift(start, end, brk)


def test_timesheet_groups_minutes_by_day():
    ts = Timesheet(
        "E-1",
        Decimal("20"),
        (
            Shift(datetime(2026, 1, 5, 8), datetime(2026, 1, 5, 12)),
            Shift(datetime(2026, 1, 5, 13), datetime(2026, 1, 5, 17)),
            Shift(datetime(2026, 1, 6, 8), datetime(2026, 1, 6, 10)),
        ),
    )
    assert ts.minutes_by_day() == {date(2026, 1, 5): 480, date(2026, 1, 6): 120}
    assert ts.total_hours == Decimal(10)


def test_money_rejects_float_and_rounds_half_up():
    with pytest.raises(TypeError):
        to_decimal(19.99)
    assert round_money(Decimal("2.675")) == Decimal("2.68")
    assert money_close(Decimal("1.00"), Decimal("1.01"), Decimal("0.01"))
    assert not money_close(Decimal("1.00"), Decimal("1.02"), Decimal("0.01"))
