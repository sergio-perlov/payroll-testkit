"""API tests: state transitions of payroll documents, and what each transition does to the money.

1. Transition table (state x action) for five submittable doctypes. Frappe document states:
   Draft (0) -> Submitted (1) -> Cancelled (2) -> Amended copy (new Draft). Every valid transition must
   succeed; every invalid one must be *refused with a validation error* (HTTP 4xx), never crash (5xx) and
   never silently change a submitted amount.
2. Transitions that change pay: Additional Salary / Overtime Slip submitted, cancelled, amended ->
   the next Salary Slip must reflect exactly the documents that are submitted at that moment.
3. Hypothesis ``RuleBasedStateMachine``: random sequences of create / submit / cancel / amend on payments,
   with the invariant "a salary slip pays the sum of submitted payments" checked along the way.

Synthetic data only.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any

import pytest
from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import Bundle, RuleBasedStateMachine, consumes, initialize, invariant, rule

from payroll_testkit.model import Shift, Timesheet

from . import models as m
from .client import FrappeError
from .system import FrappeHrmsOvertime
from .test_timesheet import ACTIVITY, TimesheetLab

BONUS = "PTK Bonus"
MAR, MAR_END = date(2026, 3, 1), date(2026, 3, 31)
PAY_DAY = date(2026, 3, 15)


class StateLab:
    def __init__(self, hrms: FrappeHrmsOvertime) -> None:
        self.hrms, self.client, self.lab = hrms, hrms.client, hrms.lab
        if not self.client.exists("Salary Component", BONUS):
            self.client.insert({"doctype": "Salary Component", "salary_component": BONUS,
                                "salary_component_abbr": "PTKBON", "type": "Earning", "depends_on_payment_days": 0})
        TimesheetLab(hrms)  # makes sure the activity type exists

    def employee(self) -> str:
        return self.hrms.new_employee(self.hrms._shift_type(Decimal("1.00")), date(2025, 6, 1))

    # --- document factories (valid payloads) ------------------------------------------------------------
    def additional_salary(self, emp: str, amount: Decimal = Decimal("100.00")) -> dict[str, Any]:
        return {"doctype": "Additional Salary", "employee": emp, "company": self.lab.company,
                "salary_component": BONUS, "amount": float(amount), "payroll_date": PAY_DAY.isoformat(),
                "currency": self.lab.currency, "overwrite_salary_structure_amount": 0}

    def attendance(self, emp: str) -> dict[str, Any]:
        return {"doctype": "Attendance", "employee": emp, "company": self.lab.company,
                "attendance_date": "2026-03-10", "status": "Present"}

    def timesheet(self, emp: str) -> dict[str, Any]:
        return {"doctype": "Timesheet", "employee": emp, "company": self.lab.company,
                "time_logs": [{"activity_type": ACTIVITY, "from_time": "2026-03-10 09:00:00",
                               "to_time": "2026-03-10 17:00:00", "hours": 8}]}

    def assignment(self, emp: str) -> dict[str, Any]:
        return m.SalaryStructureAssignment(
            employee=emp, salary_structure=self.lab.salary_structure, company=self.lab.company,
            from_date=date(2026, 2, 1), base=Decimal("1000.00"), currency=self.lab.currency,
            payroll_payable_account=self.lab.payroll_payable_account).wire()

    def salary_slip(self, emp: str) -> dict[str, Any]:
        return m.SalarySlip(employee=emp, company=self.lab.company, posting_date=MAR_END,
                            start_date=MAR, end_date=MAR_END).wire()

    # --- money as the next salary slip sees it ------------------------------------------------------------
    def bonus_paid(self, emp: str) -> Decimal:
        """Create a draft March slip, read the bonus earnings, delete the draft."""
        slip = self.client.insert(self.salary_slip(emp))
        try:
            return sum((m.SalaryDetail.model_validate(e).amount for e in slip.get("earnings", [])
                        if e["salary_component"] == BONUS), Decimal(0))
        finally:
            self.client.delete("Salary Slip", slip["name"])


@pytest.fixture(scope="module")
def lab(hrms: FrappeHrmsOvertime) -> StateLab:
    return StateLab(hrms)


# =====================================================================================================
# 1. transition table
# =====================================================================================================
DOCTYPES: dict[str, tuple[str, str, Any]] = {
    # doctype: (factory, field changed by "update", new value)
    "Additional Salary": ("additional_salary", "amount", 999.99),
    "Attendance": ("attendance", "status", "Absent"),
    "Timesheet": ("timesheet", "note", "changed after the fact"),
    "Salary Structure Assignment": ("assignment", "base", 2000.0),
    "Salary Slip": ("salary_slip", "posting_date", "2026-03-30"),
}
DRAFT, SUBMITTED, CANCELLED = 0, 1, 2
STATE_NAMES = {DRAFT: "draft", SUBMITTED: "submitted", CANCELLED: "cancelled"}
# (state, action) -> allowed? None = idempotent: Frappe may accept it, but it must change nothing
TABLE = {
    (DRAFT, "update"): True, (DRAFT, "submit"): True, (DRAFT, "cancel"): False, (DRAFT, "delete"): True,
    (SUBMITTED, "update"): False, (SUBMITTED, "submit"): None, (SUBMITTED, "cancel"): True,
    (SUBMITTED, "delete"): False,
    (CANCELLED, "update"): False, (CANCELLED, "submit"): False, (CANCELLED, "cancel"): False,
    (CANCELLED, "delete"): True, (CANCELLED, "amend"): True,
}
CASES = [(dt, s, a) for dt in DOCTYPES for (s, a) in TABLE]


def bring(lab: StateLab, doctype: str, doc: dict[str, Any], state: int) -> str:
    name = lab.client.insert(doc)["name"]
    if state >= SUBMITTED:
        lab.client.submit(doctype, name)
    if state == CANCELLED:
        lab.client.cancel(doctype, name)
    return name


@pytest.mark.parametrize(("doctype", "state", "action"), CASES,
                         ids=[f"{dt.replace(' ', '')}-{STATE_NAMES[s]}-{a}" for dt, s, a in CASES])
def test_transition_table(lab: StateLab, doctype: str, state: int, action: str) -> None:
    factory, field, value = DOCTYPES[doctype]
    emp = lab.employee()
    make: Callable[[str], dict[str, Any]] = getattr(lab, factory)
    name = bring(lab, doctype, make(emp), state)
    before = lab.client.get(doctype, name)
    act: dict[str, Callable[[], Any]] = {
        "update": lambda: lab.client.update(doctype, name, {field: value}),
        "submit": lambda: lab.client.submit(doctype, name),
        "cancel": lambda: lab.client.cancel(doctype, name),
        "delete": lambda: lab.client.delete(doctype, name),
        "amend": lambda: lab.client.insert({**make(emp), "amended_from": name}),
    }
    allowed = TABLE[(state, action)]
    try:
        act[action]()
    except FrappeError as exc:
        assert exc.status < 500, f"{doctype} {STATE_NAMES[state]} -> {action}: HRMS crashed instead of refusing: {exc}"
        assert not allowed, f"{doctype} {STATE_NAMES[state]} -> {action} should be allowed, HRMS refused: {exc}"
        if state != DRAFT and lab.client.exists(doctype, name):
            after = lab.client.get(doctype, name)
            assert after.get(field) == before.get(field), f"refused {action} still changed {field} on {name}"
        return
    if allowed is None:
        after = lab.client.get(doctype, name)
        assert (after["docstatus"], after.get(field)) == (before["docstatus"], before.get(field)), (
            f"repeated {action} on {STATE_NAMES[state]} {doctype} {name} changed it")
        if doctype == "Additional Salary":
            assert lab.bonus_paid(emp) == Decimal(str(before["amount"])), "repeated submit paid the bonus twice"
        return
    assert allowed, f"{doctype} {STATE_NAMES[state]} -> {action} must be refused, HRMS accepted it ({name})"


# =====================================================================================================
# 2. transitions that change the money
# =====================================================================================================
def test_submitted_payment_is_paid(lab: StateLab) -> None:
    emp = lab.employee()
    bring(lab, "Additional Salary", lab.additional_salary(emp, Decimal("123.45")), SUBMITTED)
    assert lab.bonus_paid(emp) == Decimal("123.45")


def test_draft_payment_is_not_paid(lab: StateLab) -> None:
    emp = lab.employee()
    bring(lab, "Additional Salary", lab.additional_salary(emp, Decimal("50.00")), DRAFT)
    assert lab.bonus_paid(emp) == 0


def test_cancelled_payment_is_not_paid(lab: StateLab) -> None:
    emp = lab.employee()
    bring(lab, "Additional Salary", lab.additional_salary(emp, Decimal("77.70")), CANCELLED)
    assert lab.bonus_paid(emp) == 0


def test_amended_payment_pays_the_new_amount(lab: StateLab) -> None:
    emp = lab.employee()
    old = bring(lab, "Additional Salary", lab.additional_salary(emp, Decimal("100.00")), CANCELLED)
    new = lab.client.insert({**lab.additional_salary(emp, Decimal("80.00")), "amended_from": old})["name"]
    lab.client.submit("Additional Salary", new)
    assert lab.bonus_paid(emp) == Decimal("80.00")


@pytest.mark.parametrize("amounts", [(1, 2), (0.01, 0.02), (100, 200, 300), (33.33, 33.33, 33.34)],
                         ids=["two", "cents", "three", "thirds"])
def test_several_submitted_payments_add_up(lab: StateLab, amounts: tuple[float, ...]) -> None:
    emp = lab.employee()
    for a in amounts:
        bring(lab, "Additional Salary", lab.additional_salary(emp, Decimal(str(a))), SUBMITTED)
    assert lab.bonus_paid(emp) == sum((Decimal(str(a)) for a in amounts), Decimal(0))


def _overtime_slip(lab: StateLab) -> tuple[str, str, Decimal]:
    """One 9h day at 40.00/h -> 1h overtime x1.5 = 60.00 via the real pipeline (draft slip deleted)."""
    hrms = lab.hrms
    begin = datetime.combine(date(2026, 1, 5), time(9))
    hrms.calculate(Timesheet("E-1", Decimal("40.00"), (Shift(begin, begin + timedelta(hours=9)),)))
    trace = hrms.last_trace
    lab.client.delete("Salary Slip", trace.salary_slip)
    return trace.employee, trace.overtime_slip, Decimal("60.00")


def _overtime_payments(lab: StateLab, slip: str) -> list[dict[str, Any]]:
    return lab.client.get_list("Additional Salary", [["ref_docname", "=", slip]], ["name", "docstatus", "amount"])


def test_submitted_overtime_slip_creates_one_payment_with_the_right_amount(lab: StateLab) -> None:
    _, slip, amount = _overtime_slip(lab)
    pays = _overtime_payments(lab, slip)
    assert [(p["docstatus"], Decimal(str(p["amount"]))) for p in pays] == [(1, amount)], pays


def test_overtime_slip_cannot_be_cancelled_while_its_payment_is_submitted(lab: StateLab) -> None:
    _, slip, _ = _overtime_slip(lab)
    with pytest.raises(FrappeError) as err:
        lab.client.cancel("Overtime Slip", slip)
    assert err.value.status < 500, err.value
    assert lab.client.get("Overtime Slip", slip)["docstatus"] == SUBMITTED


def test_cancelling_payment_then_overtime_slip_removes_overtime_from_pay(lab: StateLab) -> None:
    emp, slip, _ = _overtime_slip(lab)
    for p in _overtime_payments(lab, slip):
        lab.client.cancel("Additional Salary", p["name"])
    lab.client.cancel("Overtime Slip", slip)
    created = lab.client.insert(m.SalarySlip(employee=emp, company=lab.lab.company, posting_date=date(2026, 1, 31),
                                             start_date=date(2026, 1, 1), end_date=date(2026, 1, 31)).wire())
    overtime = [e for e in created.get("earnings", []) if e["salary_component"] == lab.lab.overtime_component]
    assert not overtime or all(Decimal(str(e["amount"])) == 0 for e in overtime), overtime


# =====================================================================================================
# 3. Hypothesis state machine
# =====================================================================================================
class PaymentLifecycle(RuleBasedStateMachine):
    """Random create/submit/cancel/amend sequences; a slip must always pay exactly the submitted payments."""

    lab: StateLab
    drafts = Bundle("drafts")
    submitted = Bundle("submitted")
    cancelled = Bundle("cancelled")

    @initialize()
    def new_employee(self) -> None:
        self.emp = self.lab.employee()
        self.paid: dict[str, Decimal] = {}

    @rule(target=drafts, amount=st.decimals(min_value=Decimal("0.01"), max_value=Decimal("9999.99"), places=2))
    def create(self, amount: Decimal) -> tuple[str, Decimal]:
        return self.lab.client.insert(self.lab.additional_salary(self.emp, amount))["name"], amount

    @rule(target=submitted, doc=consumes(drafts))
    def submit(self, doc: tuple[str, Decimal]) -> tuple[str, Decimal]:
        self.lab.client.submit("Additional Salary", doc[0])
        self.paid[doc[0]] = doc[1]
        return doc

    @rule(target=cancelled, doc=consumes(submitted))
    def cancel(self, doc: tuple[str, Decimal]) -> tuple[str, Decimal]:
        self.lab.client.cancel("Additional Salary", doc[0])
        self.paid.pop(doc[0])
        return doc

    @rule(target=drafts, doc=consumes(cancelled),
          amount=st.decimals(min_value=Decimal("0.01"), max_value=Decimal("9999.99"), places=2))
    def amend(self, doc: tuple[str, Decimal], amount: Decimal) -> tuple[str, Decimal]:
        name = self.lab.client.insert({**self.lab.additional_salary(self.emp, amount), "amended_from": doc[0]})["name"]
        return name, amount

    @rule(doc=submitted)
    def editing_a_submitted_amount_is_refused(self, doc: tuple[str, Decimal]) -> None:
        try:
            self.lab.client.update("Additional Salary", doc[0], {"amount": float(doc[1] + 1)})
        except FrappeError as exc:
            assert exc.status < 500, exc
        stored = Decimal(str(self.lab.client.get("Additional Salary", doc[0])["amount"]))
        assert stored == doc[1], f"submitted payment {doc[0]} changed from {doc[1]} to {stored}"

    @invariant()
    def salary_slip_pays_exactly_the_submitted_payments(self) -> None:
        if not hasattr(self, "emp"):
            return
        expected = sum(self.paid.values(), Decimal(0))
        got = self.lab.bonus_paid(self.emp)
        assert got == expected, f"slip pays {got}, submitted payments {sorted(self.paid.items())} sum to {expected}"


@pytest.fixture
def payment_machine(lab: StateLab) -> type[PaymentLifecycle]:
    PaymentLifecycle.lab = lab
    return PaymentLifecycle


def test_payment_lifecycle_state_machine(payment_machine: type[PaymentLifecycle]) -> None:
    from hypothesis.stateful import run_state_machine_as_test
    current = settings()
    budget = settings(current, max_examples=max(3, current.max_examples // 3), stateful_step_count=12)
    run_state_machine_as_test(payment_machine, settings=budget)
