"""Hypotheses from reading HRMS v16 code, each checked against a running site.

1. OvertimeSlip has ``on_submit`` (creates Additional Salary) but no ``on_cancel``:
   cancelling the slip may leave the overtime payment in place.
2. Weekend multiplier: overtime on a weekly off must use ``weekend_multiplier``.
3. Night shift (22:00-06:00) crossing midnight: standard hours and attendance date.
4. "Salary Component Based" rate = monthly component / payment days / standard hours, so the same
   salary may give a different overtime rate in a 31-day and a 28-day month.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from decimal import Decimal

import pytest

from payroll_testkit.model import Shift, Timesheet
from payroll_testkit.money import round_money

from .system import FrappeHrmsOvertime, HrmsConfig

MON = date(2026, 1, 5)
SAT = date(2026, 1, 10)


def _shift(on: date, start: time, minutes: int) -> Shift:
    begin = datetime.combine(on, start)
    return Shift(begin, begin + timedelta(minutes=minutes))


def _with(hrms: FrappeHrmsOvertime, **config: object) -> FrappeHrmsOvertime:
    return FrappeHrmsOvertime(hrms.client, hrms.lab, HrmsConfig(**config))  # type: ignore[arg-type]


def test_cancelling_overtime_slip_cancels_the_payment(hrms: FrappeHrmsOvertime) -> None:
    hrms.calculate(Timesheet("E-1", Decimal("40.00"), (_shift(MON, time(9), 9 * 60),)))
    slip = hrms.last_trace.overtime_slip
    client = hrms.client

    def payments() -> list[dict]:
        return client.get_list("Additional Salary", [["ref_docname", "=", slip]], ["name", "docstatus", "amount"])

    assert [p["docstatus"] for p in payments()] == [1], "precondition: one submitted overtime payment"
    try:
        client.call("frappe.client.cancel", doctype="Overtime Slip", name=slip)
    except Exception as exc:  # HRMS may block the cancel because of the linked payment: that is fine
        pytest.skip(f"cancel blocked by HRMS (acceptable): {exc}")
    slip_status = client.get("Overtime Slip", slip)["docstatus"]
    still_paid = [p for p in payments() if p["docstatus"] == 1]
    assert not (slip_status == 2 and still_paid), (
        f"Overtime Slip {slip} is cancelled but its Additional Salary {still_paid[0]['name']} "
        f"({still_paid[0]['amount']}) is still submitted and will be paid"
    )


def test_weekend_overtime_uses_weekend_multiplier(hrms: FrappeHrmsOvertime) -> None:
    system = _with(hrms, weekend_multiplier=Decimal("2"), tag="Weekend")
    result = system.calculate(Timesheet("E-1", Decimal("40.00"), (_shift(SAT, time(9), 9 * 60),)))
    expected = round_money(Decimal(1) * Decimal("40.00") * 2)  # 1h above the 8h shift, x2 on a weekly off
    assert result.gross == expected, f"Saturday 9h: expected {expected}, HRMS {result.gross}\n{system.last_trace}"


def test_night_shift_overtime(hrms: FrappeHrmsOvertime) -> None:
    system = _with(hrms, shift_start=time(22), shift_end=time(6), check_in_before_minutes=120,
                   check_out_after_minutes=480, tag="Night")
    result = system.calculate(Timesheet("E-1", Decimal("40.00"), (_shift(MON, time(22), 9 * 60),)))
    expected = round_money(Decimal(1) * Decimal("40.00") * Decimal("1.5"))  # 22:00 -> 07:00 = 9h, 1h overtime
    assert result.gross == expected, f"Night 22:00-07:00: expected {expected}, HRMS {result.gross}\n{system.last_trace}"
    assert [d.date for d in system.last_trace.days] == [str(MON)], system.last_trace


def test_component_based_rate_does_not_depend_on_month_length(hrms: FrappeHrmsOvertime) -> None:
    system = _with(hrms, method="Salary Component Based", monthly_base=Decimal("4800"), tag="Monthly")
    paid = {}
    for label, on in (("January (31 days)", MON), ("February (28 days)", date(2026, 2, 2))):
        result = system.calculate(Timesheet("E-1", Decimal("1.00"), (_shift(on, time(9), 9 * 60),)))
        paid[label] = next(line.amount for line in result.lines if line.code == "OT150")
    jan, feb = paid.values()
    assert jan == feb, (
        f"Same 4800/month salary, same 1h overtime: {paid}. HRMS divides the monthly amount by the "
        f"month's payment days, so the overtime hourly rate changes with the calendar."
    )
