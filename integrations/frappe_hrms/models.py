"""Strict pydantic models for every HRMS document the adapter sends or reads.

Why: two adapter bugs slipped through as late, confusing server errors —
an Overtime Slip without rows ("Data missing in table") and numbers sent as JSON strings
(a TypeError deep inside HRMS). These models reject both on our side, before the request:

* outgoing docs forbid unknown fields, need every mandatory field, and serialise money/hours as
  JSON numbers (never strings);
* incoming docs refuse a number that arrives as a string, so a server-side type bug is reported
  as such instead of being silently coerced.

Money stays ``Decimal`` in Python; it becomes a JSON number only in ``wire()``.
"""

from __future__ import annotations

from datetime import date, datetime, time
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, PlainSerializer


def _no_strings(value: Any) -> Any:
    if isinstance(value, str):
        raise ValueError(f"number expected, got the string {value!r}")
    if isinstance(value, float):
        raise ValueError("float reached the model; parse JSON with Decimal")
    return Decimal(0) if value is None else value


Number = Annotated[Decimal, BeforeValidator(_no_strings), PlainSerializer(float, return_type=float)]
Day = Annotated[date, PlainSerializer(date.isoformat, return_type=str)]
Stamp = Annotated[datetime, PlainSerializer(lambda d: d.strftime("%Y-%m-%d %H:%M:%S"), return_type=str)]
Clock = Annotated[time, PlainSerializer(lambda t: t.strftime("%H:%M:%S"), return_type=str)]
Flag = Literal[0, 1]


class Outgoing(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)
    doctype: str

    def wire(self) -> dict[str, Any]:
        return self.model_dump(by_alias=True, exclude_none=True)


class Incoming(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)


# --- sent -----------------------------------------------------------------------------------
class EmployeeCheckin(Outgoing):
    doctype: Literal["Employee Checkin"] = "Employee Checkin"
    employee: str
    log_type: Literal["IN", "OUT"]
    time: Stamp


class Employee(Outgoing):
    doctype: Literal["Employee"] = "Employee"
    first_name: str
    last_name: str
    gender: str
    date_of_birth: Day
    date_of_joining: Day
    company: str
    holiday_list: str
    default_shift: str
    status: Literal["Active"] = "Active"


class HolidayListAssignment(Outgoing):
    doctype: Literal["Holiday List Assignment"] = "Holiday List Assignment"
    applicable_for: Literal["Employee", "Company"] = "Employee"
    assigned_to: str
    holiday_list: str
    from_date: Day


class SalaryStructureAssignment(Outgoing):
    doctype: Literal["Salary Structure Assignment"] = "Salary Structure Assignment"
    employee: str
    salary_structure: str
    company: str
    from_date: Day
    base: Number = Field(ge=0)
    currency: str
    payroll_payable_account: str


class OvertimeType(Outgoing):
    doctype: Literal["Overtime Type"] = "Overtime Type"
    name: str = Field(serialization_alias="__newname")
    overtime_calculation_method: Literal["Fixed Hourly Rate", "Salary Component Based"]
    overtime_salary_component: str
    standard_multiplier: Number = Field(gt=0)
    hourly_rate: Number | None = None
    applicable_for_weekend: Flag = 0
    weekend_multiplier: Number | None = None
    applicable_for_public_holiday: Flag = 0
    public_holiday_multiplier: Number | None = None
    applicable_salary_component: list[dict[str, str]] | None = None


class ShiftType(Outgoing):
    doctype: Literal["Shift Type"] = "Shift Type"
    name: str = Field(serialization_alias="__newname")
    start_time: Clock
    end_time: Clock
    holiday_list: str
    overtime_type: str
    enable_auto_attendance: Flag = 1
    allow_overtime: Flag = 1
    mark_auto_attendance_on_holidays: Flag = 1
    determine_check_in_and_check_out: str = "Strictly based on Log Type in Employee Checkin"
    working_hours_calculation_based_on: str = "Every Valid Check-in and Check-out"
    begin_check_in_before_shift_start_time: int = Field(ge=0)
    allow_check_out_after_shift_end_time: int = Field(ge=0)


class OvertimeDetail(Outgoing):
    doctype: Literal["Overtime Details"] = "Overtime Details"
    reference_document: str
    date: Day
    overtime_type: str
    overtime_duration: Number = Field(gt=0)
    standard_working_hours: Number = Field(gt=0)


class OvertimeSlip(Outgoing):
    doctype: Literal["Overtime Slip"] = "Overtime Slip"
    employee: str
    company: str
    posting_date: Day
    start_date: Day
    end_date: Day
    overtime_details: list[OvertimeDetail] = Field(min_length=1)  # HRMS: "Data missing in table"


class SalarySlip(Outgoing):
    doctype: Literal["Salary Slip"] = "Salary Slip"
    employee: str
    company: str
    posting_date: Day
    start_date: Day
    end_date: Day
    payroll_frequency: Literal["Monthly"] = "Monthly"


# --- read -----------------------------------------------------------------------------------
class AttendanceRow(Incoming):
    name: str
    attendance_date: date
    status: str
    working_hours: Number
    overtime_type: str | None = None
    actual_overtime_duration: Number
    standard_working_hours: Number


class SavedOvertimeSlip(Incoming):
    name: str
    total_overtime_duration: Number


class SalaryDetail(Incoming):
    salary_component: str
    amount: Number


class SavedSalarySlip(Incoming):
    name: str
    gross_pay: Number
    net_pay: Number
    earnings: list[SalaryDetail] = []
    deductions: list[SalaryDetail] = []
