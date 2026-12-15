"""Offline tests: the strict models catch the two adapter bugs before any request is sent."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

import pytest
from pydantic import ValidationError

from . import models as m


def test_empty_overtime_slip_is_rejected_locally() -> None:
    with pytest.raises(ValidationError, match="at least 1 item"):
        m.OvertimeSlip(employee="E", company="C", posting_date=date(2026, 1, 5),
                       start_date=date(2026, 1, 5), end_date=date(2026, 1, 5), overtime_details=[])


def test_numbers_go_on_the_wire_as_json_numbers_not_strings() -> None:
    detail = m.OvertimeDetail(reference_document="ATT-1", date=date(2026, 1, 5), overtime_type="OT",
                              overtime_duration=Decimal("0.02"), standard_working_hours=Decimal("8"))
    wire = detail.wire()
    assert wire["overtime_duration"] == 0.02 and isinstance(wire["overtime_duration"], float)
    assert wire["date"] == "2026-01-05"


def test_number_arriving_as_string_is_reported() -> None:
    with pytest.raises(ValidationError, match="number expected"):
        m.SavedSalarySlip.model_validate({"name": "S", "gross_pay": "1.20", "net_pay": Decimal("1.2")})


def test_unknown_field_and_bad_log_type_are_rejected() -> None:
    with pytest.raises(ValidationError):
        m.EmployeeCheckin(employee="E", log_type="in", time=datetime(2026, 1, 5, 9))  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        m.SalarySlip(employee="E", company="C", posting_date=date(2026, 1, 31), start_date=date(2026, 1, 1),
                     end_date=date(2026, 1, 31), payroll_freq="Monthly")  # type: ignore[call-arg]


def test_negative_overtime_is_rejected() -> None:
    with pytest.raises(ValidationError):
        m.OvertimeDetail(reference_document="A", date=date(2026, 1, 5), overtime_type="OT",
                         overtime_duration=Decimal("-1"), standard_working_hours=Decimal("8"))
