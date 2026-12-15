"""Hourly pay through Timesheets (ERPNext Projects) -> Salary Slip "based on timesheet".

Expected: wages = hour_rate x hours logged in the month's timesheets, minute-exact, rounded once to
cents. Hours are what the employee actually logged, so nothing else (like payment days) should
scale them.

Hypotheses from the code (HRMS v16, salary_slip.py):
  A. hours keep minute precision (Timesheet Detail ``hours`` = to_time - from_time).
  B. ``get_amount_based_on_payment_days`` prorates the timesheet component when the employee joined
     (or left) inside the period, *on top of* the hours already reflecting that.
     The component setting ``depends_on_payment_days`` defaults to 1.
  C. ``set_time_sheet`` picks timesheets by ``start_date`` only: a timesheet that starts on the
     31st is paid in full in that month, including hours logged in the next month.
"""

from __future__ import annotations

import calendar
import os
import uuid
from datetime import date, datetime, time, timedelta
from decimal import ROUND_HALF_EVEN, ROUND_HALF_UP, Decimal

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from payroll_testkit.money import round_money

from . import models as m
from .system import FrappeHrmsOvertime

COMPONENT = "PTK Hourly Wage"
ACTIVITY = "PTK Work"
EXAMPLES = int(os.environ.get("HRMS_EXAMPLES", "15"))
Log = tuple[datetime, datetime]


class TimesheetLab:
    def __init__(self, hrms: FrappeHrmsOvertime) -> None:
        self.hrms, self.client, self.lab = hrms, hrms.client, hrms.lab
        method = self.client.get("System Settings", "System Settings").get("rounding_method") or ""
        self.rounding = ROUND_HALF_EVEN if "Banker" in method else ROUND_HALF_UP
        if not self.client.exists("Salary Component", COMPONENT):
            # Created like a user would in the form: depends_on_payment_days left at its default (1).
            self.client.insert({"doctype": "Salary Component", "salary_component": COMPONENT,
                                "salary_component_abbr": "PTKHW", "type": "Earning"})
        if not self.client.exists("Activity Type", ACTIVITY):
            self.client.insert({"doctype": "Activity Type", "activity_type": ACTIVITY})
        self.structures: dict[Decimal, str] = {}

    def structure(self, rate: Decimal) -> str:
        name = f"PTK Timesheet {rate}"
        if rate not in self.structures and not self.client.exists("Salary Structure", name):
            self.client.insert_and_submit({
                "doctype": "Salary Structure", "__newname": name, "company": self.lab.company,
                "currency": self.lab.currency, "payroll_frequency": "Monthly", "is_active": "Yes",
                "salary_slip_based_on_timesheet": 1, "salary_component": COMPONENT, "hour_rate": float(rate),
            })
        self.structures[rate] = name
        return name

    def pay(self, rate: Decimal, month: date, joined: date, sheets: list[list[Log]]) -> tuple[Decimal, str]:
        employee = self.client.insert(m.Employee(
            first_name="Synthetic", last_name=f"PTK-{uuid.uuid4().hex[:8]}", gender="Prefer not to say",
            date_of_birth=date(1990, 1, 1), date_of_joining=joined, company=self.lab.company,
            holiday_list=self.lab.holiday_list, default_shift=self.hrms._shift_type(Decimal("1.00")),
        ).wire())["name"]
        self.client.insert_and_submit(m.SalaryStructureAssignment(
            employee=employee, salary_structure=self.structure(rate), company=self.lab.company, from_date=joined,
            base=Decimal(0), currency=self.lab.currency, payroll_payable_account=self.lab.payroll_payable_account,
        ).wire())
        for logs in sheets:
            self.client.insert_and_submit({
                "doctype": "Timesheet", "employee": employee, "company": self.lab.company,
                "time_logs": [{"activity_type": ACTIVITY, "from_time": a.strftime("%Y-%m-%d %H:%M:%S"),
                               "to_time": b.strftime("%Y-%m-%d %H:%M:%S"),
                               "hours": float((b - a) / timedelta(hours=1))} for a, b in logs],
            })
        start = month.replace(day=1)
        end = start.replace(day=calendar.monthrange(start.year, start.month)[1])
        name = self.client.insert(m.SalarySlip(employee=employee, company=self.lab.company, posting_date=end,
                                               start_date=start, end_date=end).wire())["name"]
        doc = self.client.get("Salary Slip", name)
        wages = sum((m.SalaryDetail.model_validate(e).amount for e in doc.get("earnings", [])
                     if e["salary_component"] == COMPONENT), Decimal(0))
        info = (f"slip {name}: total_working_hours {doc.get('total_working_hours')}, hour_rate {doc.get('hour_rate')}, "
                f"payment_days {doc.get('payment_days')}/{doc.get('total_working_days')}, wages {wages}")
        return wages, info

    def expected(self, rate: Decimal, sheets: list[list[Log]], month: date | None = None) -> Decimal:
        minutes = sum((b - a) // timedelta(minutes=1) for logs in sheets for a, b in logs
                      if month is None or a.month == month.month)
        return round_money(rate * Decimal(minutes) / 60, self.rounding)


@pytest.fixture(scope="module")
def ts(hrms: FrappeHrmsOvertime) -> TimesheetLab:
    return TimesheetLab(hrms)


def log(on: date, start: time, minutes: int) -> Log:
    a = datetime.combine(on, start)
    return a, a + timedelta(minutes=minutes)


JAN = date(2026, 1, 1)


@pytest.mark.parametrize("minutes", [60, 61, 67, 89, 479, 481], ids=lambda x: f"{x}min")
def test_minute_precision(ts: TimesheetLab, minutes: int) -> None:
    sheets = [[log(date(2026, 1, 6), time(9), minutes)]]
    got, info = ts.pay(Decimal("40.00"), JAN, date(2025, 6, 1), sheets)
    want = ts.expected(Decimal("40.00"), sheets)
    assert got == want, f"{minutes} min at 40.00/h: expected {want}, HRMS {got}\n  {info}"


@pytest.mark.parametrize("joined", [date(2026, 1, 2), date(2026, 1, 16), date(2026, 1, 26)], ids=str)
def test_mid_month_joiner_is_paid_for_every_logged_hour(ts: TimesheetLab, joined: date) -> None:
    sheets = [[log(joined + timedelta(days=d), time(9), 8 * 60) for d in range(3)]]  # 24h after joining
    got, info = ts.pay(Decimal("40.00"), JAN, joined, sheets)
    want = ts.expected(Decimal("40.00"), sheets)
    assert got == want, (
        f"Joined {joined}, logged 24h at 40.00/h after joining: expected {want}, HRMS {got}\n  {info}"
    )


def test_timesheet_crossing_month_end(ts: TimesheetLab) -> None:
    """One timesheet: 8h on Jan 31 + 8h on Feb 1. January's slip should pay January's hours only."""
    sheets = [[log(date(2026, 1, 31), time(9), 8 * 60), log(date(2026, 2, 1), time(9), 8 * 60)]]
    got, info = ts.pay(Decimal("40.00"), JAN, date(2025, 6, 1), sheets)
    want = ts.expected(Decimal("40.00"), sheets, month=JAN)
    assert got == want, f"Jan 31 + Feb 1 in one timesheet: January expected {want}, HRMS {got}\n  {info}"


@settings(max_examples=EXAMPLES, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(rate=st.decimals(min_value=Decimal("7.25"), max_value=Decimal("150.00"), places=2),
       days=st.lists(st.tuples(st.integers(1, 28), st.integers(30, 12 * 60)), min_size=1, max_size=6,
                     unique_by=lambda t: t[0]))
def test_generated_month(ts: TimesheetLab, rate: Decimal, days: list[tuple[int, int]]) -> None:
    sheets = [[log(date(2026, 1, d), time(8), minutes) for d, minutes in sorted(days)]]
    got, info = ts.pay(rate, JAN, date(2025, 6, 1), sheets)
    want = ts.expected(rate, sheets)
    assert got == want, f"{len(days)} logs at {rate}/h: expected {want}, HRMS {got}\n  {info}"
