"""Frappe HRMS (v16) overtime pipeline as a payroll-testkit ``PayrollSystem``.

What runs inside HRMS for every timesheet — nothing is recomputed by the adapter:

    Employee Checkin (IN/OUT punches)
      -> Shift Type "process auto attendance"   (working hours, overtime per day)
      -> Overtime Slip                           (overtime hours x hourly rate x multiplier)
      -> Additional Salary                       (one amount per overtime component)
      -> Salary Slip                             (gross / net as the employee would see them)

Mapping to payroll-testkit:
  * One ``Shift`` becomes punches IN at ``start``, OUT at ``end``. An unpaid break becomes
    OUT/IN punches in the middle of the shift (HRMS has no separate break field).
  * HRMS's "standard working hours" are the Shift Type length (default 09:00-17:00 = 8h); every
    paid minute above that is overtime at ``multiplier`` x the hourly rate.
    Matching oracle rule: ``DailyTieredOvertime(480, ((None, "OT150", 1.5),))``.
  * HRMS pays regular hours through the salary structure, so this adapter reports the overtime
    line plus whatever the salary slip shows (gross / net as reported).

Every document goes through the strict models in ``models.py`` first.
Synthetic data only: every employee is a generated "Synthetic PTK-xxxx" record in a lab company.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any

from payroll_testkit.model import PayLine, PayResult, Shift, Timesheet

from . import models as m
from .client import FrappeClient
from .lab import Lab


@dataclass(frozen=True)
class HrmsConfig:
    """How the lab configures HRMS for one family of tests."""

    shift_start: time = time(9, 0)
    shift_end: time = time(17, 0)
    check_in_before_minutes: int = 180
    check_out_after_minutes: int = 600
    multiplier: Decimal = Decimal("1.5")
    weekend_multiplier: Decimal | None = None  # set -> Sat/Sun are weekly offs paid at this multiplier
    #: "Fixed Hourly Rate" uses the timesheet rate; "Salary Component Based" derives it from ``base``
    method: str = "Fixed Hourly Rate"
    monthly_base: Decimal = Decimal("0")
    tag: str = "Day"


@dataclass
class DayTrace:
    date: str
    status: str
    working_hours: Decimal
    overtime_hours: Decimal


@dataclass
class Trace:
    employee: str = ""
    punches: list[str] = field(default_factory=list)
    days: list[DayTrace] = field(default_factory=list)
    overtime_slip: str = ""
    salary_slip: str = ""

    def __str__(self) -> str:
        days = "\n".join(
            f"    {d.date}  {d.status:<8} worked {d.working_hours}h  overtime {d.overtime_hours}h" for d in self.days
        )
        return (
            f"  HRMS employee {self.employee}, overtime slip {self.overtime_slip or '-'}, "
            f"salary slip {self.salary_slip or '-'}\n  punches: {', '.join(self.punches)}\n{days}"
        )


class FrappeHrmsOvertime:
    """``calculate(timesheet) -> PayResult`` through the real HRMS overtime pipeline."""

    def __init__(self, client: FrappeClient, lab: Lab, config: HrmsConfig | None = None) -> None:
        self.client = client
        self.lab = lab
        self.config = config or HrmsConfig()
        self.last_trace = Trace()
        self._shift_for_rate: dict[Decimal, str] = {}

    def insert(self, doc: m.Outgoing) -> dict[str, Any]:
        return self.client.insert(doc.wire())

    # ------------------------------------------------------------------------------------
    def calculate(self, timesheet: Timesheet) -> PayResult:
        if not timesheet.shifts:
            return PayResult(gross=Decimal("0"), net=Decimal("0"))
        trace = self.last_trace = Trace()
        shift_type = self._shift_type(timesheet.hourly_rate)
        first_day = min(s.work_date for s in timesheet.shifts)
        last_day = max(s.work_date for s in timesheet.shifts)
        employee = trace.employee = self.new_employee(shift_type, joined=first_day.replace(day=1) - timedelta(days=31))

        for shift in sorted(timesheet.shifts, key=lambda s: s.start):
            for log_type, when in punches(shift):
                trace.punches.append(f"{log_type} {when:%a %H:%M}")
                self.insert(m.EmployeeCheckin(employee=employee, log_type=log_type, time=when))

        self.process_attendance(shift_type, first_day, max(s.end for s in timesheet.shifts))
        rows = self.attendance(employee, first_day, last_day)
        trace.days = [DayTrace(str(r.attendance_date), r.status, r.working_hours, r.actual_overtime_duration)
                      for r in rows]
        hours = Decimal("0")
        overtime_rows = [r for r in rows if r.status == "Present" and r.overtime_type
                         and r.actual_overtime_duration > 0]
        if overtime_rows:
            hours = self.overtime_slip(employee, first_day, last_day, overtime_rows).total_overtime_duration
        return self.salary_slip(employee, last_day, timesheet.hourly_rate, hours)

    # --- pipeline steps (public so bug-hunt tests can drive them one by one) --------------
    def process_attendance(self, shift_type: str, first_day: date, last_end: datetime) -> None:
        self.client.update("Shift Type", shift_type, {
            "process_attendance_after": first_day.isoformat(),
            "last_sync_of_checkin": (last_end + timedelta(days=1)).strftime("%Y-%m-%d %H:%M:%S"),
        })
        self.client.run_doc_method("Shift Type", shift_type, "process_auto_attendance")

    def attendance(self, employee: str, first: date, last: date) -> list[m.AttendanceRow]:
        rows = self.client.get_list(
            "Attendance",
            [["employee", "=", employee], ["docstatus", "=", 1],
             ["attendance_date", "between", [first.isoformat(), last.isoformat()]]],
            ["name", "attendance_date", "status", "working_hours", "overtime_type",
             "actual_overtime_duration", "standard_working_hours"],
        )
        return sorted((m.AttendanceRow.model_validate(r) for r in rows), key=lambda r: r.attendance_date)

    def overtime_slip(self, employee: str, start: date, end: date,
                      rows: list[m.AttendanceRow], submit: bool = True) -> m.SavedOvertimeSlip:
        """Insert with rows from attendance, let HRMS rebuild them ("Get Overtime Details"), submit."""
        draft = m.OvertimeSlip(
            employee=employee, company=self.lab.company, posting_date=end, start_date=start, end_date=end,
            overtime_details=[
                m.OvertimeDetail(reference_document=r.name, date=r.attendance_date, overtime_type=r.overtime_type or "",
                                 overtime_duration=r.actual_overtime_duration,
                                 standard_working_hours=r.standard_working_hours)
                for r in rows
            ],
        )
        name = self.insert(draft)["name"]
        self.last_trace.overtime_slip = name
        self.client.run_doc_method("Overtime Slip", name, "get_emp_and_overtime_details")
        saved = m.SavedOvertimeSlip.model_validate(self.client.get("Overtime Slip", name))
        if submit:
            self.client.submit("Overtime Slip", name)
        return saved

    def salary_slip(self, employee: str, payroll_date: date, rate: Decimal, hours: Decimal) -> PayResult:
        month_start = payroll_date.replace(day=1)
        month_end = (month_start + timedelta(days=32)).replace(day=1) - timedelta(days=1)
        created = self.insert(m.SalarySlip(employee=employee, company=self.lab.company, posting_date=month_end,
                                           start_date=month_start, end_date=month_end))
        slip = m.SavedSalarySlip.model_validate(created)
        self.last_trace.salary_slip = slip.name
        lines = []
        for row in slip.earnings:
            if row.salary_component == self.lab.overtime_component:
                lines.append(PayLine("OT150", hours, rate * self.config.multiplier, row.amount))
            elif row.amount:
                lines.append(PayLine(row.salary_component.upper(), Decimal("0"), Decimal("0"), row.amount))
        return PayResult(gross=slip.gross_pay, net=slip.net_pay, lines=tuple(lines),
                         deductions={d.salary_component: d.amount for d in slip.deductions})

    def new_employee(self, shift_type: str, joined: date) -> str:
        employee = self.insert(m.Employee(
            first_name="Synthetic", last_name=f"PTK-{uuid.uuid4().hex[:8]}", gender="Prefer not to say",
            date_of_birth=date(1990, 1, 1), date_of_joining=joined, company=self.lab.company,
            holiday_list=self._holiday_list(), default_shift=shift_type,
        ))["name"]
        if self._holiday_list() != self.lab.holiday_list:
            # v16 resolves holidays through Holiday List Assignment; Employee.holiday_list is not consulted.
            self.client.insert_and_submit(m.HolidayListAssignment(
                assigned_to=employee, holiday_list=self._holiday_list(), from_date=joined).wire())
        ssa = m.SalaryStructureAssignment(
            employee=employee, salary_structure=self.lab.salary_structure, company=self.lab.company,
            from_date=joined, base=self.config.monthly_base, currency=self.lab.currency,
            payroll_payable_account=self.lab.payroll_payable_account,
        )
        self.client.insert_and_submit(ssa.wire())
        return employee

    def _holiday_list(self) -> str:
        return self.lab.weekend_holiday_list if self.config.weekend_multiplier else self.lab.holiday_list

    def _shift_type(self, rate: Decimal) -> str:
        if rate in self._shift_for_rate:
            return self._shift_for_rate[rate]
        c = self.config
        suffix = f"{c.tag} {rate}"
        overtime_type = f"PTK OT {suffix}"
        if not self.client.exists("Overtime Type", overtime_type):
            component_based = c.method == "Salary Component Based"
            self.insert(m.OvertimeType(
                name=overtime_type, overtime_calculation_method=c.method,  # type: ignore[arg-type]
                overtime_salary_component=self.lab.overtime_component, standard_multiplier=c.multiplier,
                hourly_rate=None if component_based else rate,
                applicable_for_weekend=1 if c.weekend_multiplier else 0, weekend_multiplier=c.weekend_multiplier,
                applicable_salary_component=[{"salary_component": self.lab.basic_component}]
                if component_based else None,
            ))
        shift_type = f"PTK Shift {suffix}"
        if not self.client.exists("Shift Type", shift_type):
            self.insert(m.ShiftType(
                name=shift_type, start_time=c.shift_start, end_time=c.shift_end, holiday_list=self._holiday_list(),
                overtime_type=overtime_type, begin_check_in_before_shift_start_time=c.check_in_before_minutes,
                allow_check_out_after_shift_end_time=c.check_out_after_minutes,
            ))
        self._shift_for_rate[rate] = shift_type
        return shift_type


def punches(shift: Shift) -> list[tuple[str, datetime]]:
    """IN/OUT punches for a shift; an unpaid break splits it into two worked segments."""
    if not shift.unpaid_break_minutes:
        return [("IN", shift.start), ("OUT", shift.end)]
    first = max(1, shift.paid_minutes // 2)
    if shift.paid_minutes - first < 1:
        raise ValueError("A shift with a break needs at least 2 paid minutes to be punched in HRMS")
    out_at = shift.start + timedelta(minutes=first)
    back_at = out_at + timedelta(minutes=shift.unpaid_break_minutes)
    return [("IN", shift.start), ("OUT", out_at), ("IN", back_at), ("OUT", shift.end)]
