"""API tests: input validation of money, time and type fields, by equivalence class.

Every payroll-relevant field is sent raw (bypassing our pydantic models) with one representative of each
input class. Expected behaviour of a payroll API:
  * the valid class is accepted and stored exactly;
  * an invalid class is refused with a validation error (HTTP 4xx) and nothing is stored;
  * a number sent as a string may be accepted (then stored exactly) or refused - but never crash;
  * no input class may crash the server (HTTP 5xx): a crash on input is a bug even when nothing is saved.

Synthetic data only.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from .client import FrappeError
from .system import FrappeHrmsOvertime
from .test_api_state_transitions import StateLab

ACCEPT, REFUSE, EITHER = "accept", "refuse", "either"

NUMBER_CLASSES: dict[str, tuple[Any, str]] = {
    "valid": (100.25, ACCEPT),
    "numeric-string": ("100.25", EITHER),
    "negative": (-1, REFUSE),
    "negative-cent": (-0.01, REFUSE),
    "text": ("abc", REFUSE),
    "empty-string": ("", REFUSE),
    "null": (None, REFUSE),
    "boolean": (True, REFUSE),
    "list": ([100], REFUSE),
    "object": ({"value": 100}, REFUSE),
    "overflow": (1e16, REFUSE),
}
DATE_CLASSES: dict[str, tuple[Any, str]] = {
    "valid": ("2026-03-10", ACCEPT),
    "feb-30": ("2026-02-30", REFUSE),
    "month-13": ("2026-13-01", REFUSE),
    "text": ("yesterday", REFUSE),
    "empty-string": ("", REFUSE),
    "null": (None, REFUSE),
    "number": (20260310, REFUSE),
}
LOG_TYPE_CLASSES: dict[str, tuple[Any, str]] = {
    "IN": ("IN", ACCEPT), "OUT": ("OUT", ACCEPT), "lowercase": ("in", REFUSE),
    "unknown": ("BREAK", REFUSE), "empty-string": ("", REFUSE), "number": (1, REFUSE),
}


# Cases where HRMS v16.60.3 does not validate input (docs/bugs-found.md #6 and #7): it either crashes with
# HTTP 500 (TypeError / ParserError / MySQL out-of-range) or silently stores the value as 0 / 1 / "now".
# Marked strict-xfail so the suite stays green and turns red the day HRMS starts validating.
INPUT_GAPS = "HRMS stores or crashes on invalid input instead of refusing it (docs/bugs-found.md #6, #7)"
KNOWN_GAPS = {
    "test_additional_salary_amount[boolean]",
    "test_additional_salary_amount[empty-string]",
    "test_additional_salary_amount[list]",
    "test_additional_salary_amount[null]",
    "test_additional_salary_amount[numeric-string]",
    "test_additional_salary_amount[object]",
    "test_additional_salary_amount[overflow]",
    "test_additional_salary_amount[text]",
    "test_additional_salary_payroll_date[number]",
    "test_employee_checkin_log_type[empty-string]",
    "test_employee_checkin_time[empty-string]",
    "test_employee_checkin_time[feb-30]",
    "test_employee_checkin_time[month-13]",
    "test_employee_checkin_time[null]",
    "test_employee_checkin_time[number]",
    "test_employee_checkin_time[text]",
    "test_overtime_type_hourly_rate[boolean]",
    "test_overtime_type_hourly_rate[empty-string]",
    "test_overtime_type_hourly_rate[null]",
    "test_overtime_type_hourly_rate[object]",
    "test_overtime_type_hourly_rate[overflow]",
    "test_overtime_type_hourly_rate[text]",
    "test_overtime_type_multiplier[boolean]",
    "test_overtime_type_multiplier[object]",
    "test_overtime_type_multiplier[overflow]",
    "test_overtime_type_multiplier[text]",
    "test_salary_structure_assignment_base[boolean]",
    "test_salary_structure_assignment_base[empty-string]",
    "test_salary_structure_assignment_base[null]",
    "test_salary_structure_assignment_base[object]",
    "test_salary_structure_assignment_base[overflow]",
    "test_salary_structure_assignment_base[text]",
    "test_timesheet_hours[list]",
    "test_timesheet_hours[numeric-string]",
    "test_timesheet_hours[object]",
    "test_timesheet_hours[overflow]",
    "test_timesheet_hours[text]",
}


@pytest.fixture(autouse=True)
def _known_gaps(request: pytest.FixtureRequest) -> None:
    if request.node.name in KNOWN_GAPS:
        request.node.add_marker(pytest.mark.xfail(strict=True, reason=INPUT_GAPS))


@pytest.fixture(scope="module")
def lab(hrms: FrappeHrmsOvertime) -> StateLab:
    return StateLab(hrms)


@pytest.fixture(scope="module")
def shared_employee(lab: StateLab) -> str:
    return lab.employee()


def outcome(insert: Callable[[], dict[str, Any]], read: Callable[[dict[str, Any]], Any]) -> tuple[str, Any, str]:
    """('accepted', stored value, '') or ('refused', None, message). Crashes fail the test right here."""
    try:
        doc = insert()
    except FrappeError as exc:
        assert exc.status < 500, f"HRMS crashed on this input instead of refusing it: {exc}"
        return "refused", None, str(exc)
    return "accepted", read(doc), ""


def judge(field: str, value: Any, expect: str, result: tuple[str, Any, str], want: Any) -> None:
    status, stored, message = result
    if expect == ACCEPT:
        assert status == "accepted", f"{field}={value!r} is valid but HRMS refused it: {message}"
    if expect == REFUSE:
        assert status == "refused", f"{field}={value!r} must be refused, HRMS stored {stored!r}"
    if status == "accepted" and want is not None:
        assert Decimal(str(stored)) == Decimal(str(want)), f"{field}={value!r} stored as {stored!r}, expected {want}"


def numeric_want(value: Any) -> Any:
    """The number a value stands for, or None when it stands for none (then only accept/refuse is judged)."""
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    try:
        return Decimal(str(value))
    except ArithmeticError:
        return None


# --- money / number fields ----------------------------------------------------------------------------
def ids(classes: dict[str, Any]) -> list[str]:
    return list(classes)


@pytest.mark.parametrize(("value", "expect"), NUMBER_CLASSES.values(), ids=ids(NUMBER_CLASSES))
def test_additional_salary_amount(lab: StateLab, value: Any, expect: str) -> None:
    emp = lab.employee()
    doc = {**lab.additional_salary(emp), "amount": value}
    result = outcome(lambda: lab.client.insert(doc), lambda d: d.get("amount"))
    judge("Additional Salary.amount", value, expect, result, numeric_want(value))


@pytest.mark.parametrize(("value", "expect"), NUMBER_CLASSES.values(), ids=ids(NUMBER_CLASSES))
def test_salary_structure_assignment_base(lab: StateLab, value: Any, expect: str) -> None:
    emp = lab.employee()
    doc = {**lab.assignment(emp), "base": value}
    result = outcome(lambda: lab.client.insert(doc), lambda d: d.get("base"))
    judge("Salary Structure Assignment.base", value, expect, result, numeric_want(value))


def _overtime_type(lab: StateLab, **values: Any) -> dict[str, Any]:
    return {"doctype": "Overtime Type", "__newname": f"PTK OT Valid {uuid.uuid4().hex[:8]}",
            "overtime_calculation_method": "Fixed Hourly Rate", "overtime_salary_component": lab.lab.overtime_component,
            "standard_multiplier": 1.5, "hourly_rate": 40, **values}


@pytest.mark.parametrize(("value", "expect"), NUMBER_CLASSES.values(), ids=ids(NUMBER_CLASSES))
def test_overtime_type_multiplier(lab: StateLab, value: Any, expect: str) -> None:
    result = outcome(lambda: lab.client.insert(_overtime_type(lab, standard_multiplier=value)),
                     lambda d: d.get("standard_multiplier"))
    judge("Overtime Type.standard_multiplier", value, expect, result, numeric_want(value))


@pytest.mark.parametrize(("value", "expect"), NUMBER_CLASSES.values(), ids=ids(NUMBER_CLASSES))
def test_overtime_type_hourly_rate(lab: StateLab, value: Any, expect: str) -> None:
    result = outcome(lambda: lab.client.insert(_overtime_type(lab, hourly_rate=value)), lambda d: d.get("hourly_rate"))
    judge("Overtime Type.hourly_rate", value, expect, result, numeric_want(value))


@pytest.mark.parametrize(("value", "expect"), NUMBER_CLASSES.values(), ids=ids(NUMBER_CLASSES))
def test_timesheet_hours(lab: StateLab, shared_employee: str, value: Any, expect: str) -> None:
    doc = lab.timesheet(shared_employee)
    doc["time_logs"][0]["hours"] = value
    doc["time_logs"][0].pop("to_time")  # hours drive the log length
    result = outcome(lambda: lab.client.insert(doc), lambda d: d["time_logs"][0].get("hours"))
    judge("Timesheet Detail.hours", value, expect, result, numeric_want(value))


# --- dates --------------------------------------------------------------------------------------------
@pytest.mark.parametrize(("value", "expect"), DATE_CLASSES.values(), ids=ids(DATE_CLASSES))
def test_additional_salary_payroll_date(lab: StateLab, value: Any, expect: str) -> None:
    emp = lab.employee()
    doc = {**lab.additional_salary(emp), "payroll_date": value}
    status, stored, message = outcome(lambda: lab.client.insert(doc), lambda d: d.get("payroll_date"))
    if expect == ACCEPT:
        assert status == "accepted" and str(stored) == value, f"payroll_date={value!r}: {message or stored}"
    else:
        assert status == "refused", f"payroll_date={value!r} must be refused, HRMS stored {stored!r}"


@pytest.mark.parametrize(("value", "expect"), DATE_CLASSES.values(), ids=ids(DATE_CLASSES))
def test_employee_checkin_time(lab: StateLab, shared_employee: str, value: Any, expect: str) -> None:
    when = f"{value} 09:00:00" if isinstance(value, str) and value else value
    doc = {"doctype": "Employee Checkin", "employee": shared_employee, "log_type": "IN", "time": when}
    status, stored, message = outcome(lambda: lab.client.insert(doc), lambda d: d.get("time"))
    if expect == ACCEPT:
        assert status == "accepted" and str(stored).startswith(value), f"time={when!r}: {message or stored}"
    else:
        assert status == "refused", f"Employee Checkin.time={when!r} must be refused, HRMS stored {stored!r}"


# --- enumerations -------------------------------------------------------------------------------------
@pytest.mark.parametrize(("value", "expect"), LOG_TYPE_CLASSES.values(), ids=ids(LOG_TYPE_CLASSES))
def test_employee_checkin_log_type(lab: StateLab, shared_employee: str, value: Any, expect: str) -> None:
    doc = {"doctype": "Employee Checkin", "employee": shared_employee, "log_type": value,
           "time": f"{date(2026, 3, 11)} 0{len(str(value)) % 9}:00:00"}
    status, stored, message = outcome(lambda: lab.client.insert(doc), lambda d: d.get("log_type"))
    if expect == ACCEPT:
        assert status == "accepted" and stored == value, f"log_type={value!r}: {message or stored}"
    else:
        assert status == "refused", f"Employee Checkin.log_type={value!r} must be refused, HRMS stored {stored!r}"
