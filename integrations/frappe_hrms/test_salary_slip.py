"""Salary Slip proration and deductions vs. a readable reference.

Structure (synthetic): monthly basic = ``base`` (prorated by payment days), a 10% fund deduction
computed from the earned basic, and a fixed 25.00 fee. Payroll Settings defaults: payment days
include holidays, so total working days = calendar days of the month.

Reference for one month:
    basic  = round(base x payment_days / days_in_month)
    fund   = round(basic x 0.10)
    net    = basic - fund - 25.00
Rounding follows the site's own System Settings rounding method, so a rounding *policy* never
shows up as a bug — only inconsistent arithmetic does.
"""

from __future__ import annotations

import calendar
import os
import uuid
from datetime import date, timedelta
from decimal import ROUND_HALF_EVEN, ROUND_HALF_UP, Decimal

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from payroll_testkit.diff import Discrepancy, compare, format_report
from payroll_testkit.model import PayLine, PayResult
from payroll_testkit.money import round_money

from . import models as m
from .system import FrappeHrmsOvertime

STRUCTURE = "PTK Prorated Monthly"
BASIC, FUND, FEE = "PTK Prorated Basic", "PTK Fund", "PTK Fixed Fee"
FEE_AMOUNT = Decimal("25.00")
FUND_RATE = Decimal("0.10")
EXAMPLES = int(os.environ.get("HRMS_EXAMPLES", "15"))


@pytest.fixture(scope="module")
def slips(hrms: FrappeHrmsOvertime) -> SlipLab:
    return SlipLab(hrms)


class SlipLab:
    def __init__(self, hrms: FrappeHrmsOvertime) -> None:
        self.hrms, self.client, self.lab = hrms, hrms.client, hrms.lab
        method = self.client.get("System Settings", "System Settings").get("rounding_method") or ""
        self.rounding = ROUND_HALF_EVEN if "Banker" in method else ROUND_HALF_UP
        self.rounding_name = method or "Banker's Rounding (legacy)"
        for name, abbr, kind, prorate in ((BASIC, "PTKPB", "Earning", 1), (FUND, "PTKF", "Deduction", 0),
                                          (FEE, "PTKFEE", "Deduction", 0)):
            if not self.client.exists("Salary Component", name):
                self.client.insert({"doctype": "Salary Component", "salary_component": name,
                                    "salary_component_abbr": abbr, "type": kind,
                                    "depends_on_payment_days": prorate})
        if not self.client.exists("Salary Structure", STRUCTURE):
            self.client.insert_and_submit({
                "doctype": "Salary Structure", "__newname": STRUCTURE, "company": self.lab.company,
                "currency": self.lab.currency, "payroll_frequency": "Monthly", "is_active": "Yes",
                "earnings": [{"salary_component": BASIC, "amount_based_on_formula": 1, "formula": "base"}],
                "deductions": [
                    {"salary_component": FUND, "amount_based_on_formula": 1, "formula": "PTKPB * 0.1"},
                    {"salary_component": FEE, "amount_based_on_formula": 0, "amount": float(FEE_AMOUNT)},
                ],
            })

    def slip(self, base: Decimal, month: date, joined: date, relieved: date | None = None) -> m.SavedSalarySlip:
        emp: dict[str, object] = m.Employee(
            first_name="Synthetic", last_name=f"PTK-{uuid.uuid4().hex[:8]}", gender="Prefer not to say",
            date_of_birth=date(1990, 1, 1), date_of_joining=joined, company=self.lab.company,
            holiday_list=self.lab.holiday_list, default_shift=self.hrms._shift_type(Decimal("1.00")),
        ).wire()
        if relieved:
            emp["relieving_date"] = relieved.isoformat()
        employee = self.client.insert(emp)["name"]
        self.client.insert_and_submit(m.SalaryStructureAssignment(
            employee=employee, salary_structure=STRUCTURE, company=self.lab.company, from_date=joined, base=base,
            currency=self.lab.currency, payroll_payable_account=self.lab.payroll_payable_account).wire())
        start = month.replace(day=1)
        end = start.replace(day=calendar.monthrange(start.year, start.month)[1])
        created = self.client.insert(m.SalarySlip(employee=employee, company=self.lab.company, posting_date=end,
                                                  start_date=start, end_date=end).wire())
        self.last_insert_response = m.SavedSalarySlip.model_validate(created)
        # What is stored (and paid) is the saved document, not the insert response.
        return m.SavedSalarySlip.model_validate(self.client.get("Salary Slip", created["name"]))

    def expected(self, base: Decimal, month: date, joined: date, relieved: date | None) -> tuple[PayResult, int]:
        days = calendar.monthrange(month.year, month.month)[1]
        first, last = max(joined, month.replace(day=1)), min(relieved or date.max, month.replace(day=days))
        paid_days = (last - first).days + 1
        basic = round_money(base * paid_days / days, self.rounding)
        fund = round_money(basic * FUND_RATE, self.rounding)
        lines = (PayLine(BASIC.upper(), Decimal(paid_days), Decimal(0), basic),)
        net = basic - fund - FEE_AMOUNT
        return PayResult(gross=basic, net=net, lines=lines, deductions={FUND: fund, FEE: FEE_AMOUNT}), paid_days

    def check(self, base: Decimal, month: date, joined: date, relieved: date | None = None) -> None:
        exp, paid_days = self.expected(base, month, joined, relieved)
        got = self.slip(base, month, joined, relieved)
        actual = PayResult(gross=got.gross_pay, net=got.net_pay,
                           lines=tuple(PayLine(e.salary_component.upper(), Decimal(0), Decimal(0), e.amount)
                                       for e in got.earnings),
                           deductions={d.salary_component: d.amount for d in got.deductions})
        found = compare(exp, actual)
        for name, amount in exp.deductions.items():
            if actual.deductions.get(name, Decimal(0)) != amount:
                    found.append(Discrepancy(name.upper()[:10], amount, actual.deductions.get(name, Decimal(0))))
        net_from_parts = got.gross_pay - sum(actual.deductions.values(), Decimal(0))
        if net_from_parts != got.net_pay:
            found.append(Discrepancy("NET=G-D", net_from_parts, got.net_pay))
        if found:
            ctx = (f"base {base}, {month:%B %Y}, joined {joined}, relieved {relieved or '-'}, "
                   f"{paid_days} paid days, rounding {self.rounding_name}")
            raise AssertionError(f"{format_report(found, ctx)}\n  HRMS slip {got.name}")


JAN, FEB = date(2026, 1, 1), date(2026, 2, 1)


@pytest.mark.parametrize("joined", [date(2025, 12, 31), JAN, date(2026, 1, 2), date(2026, 1, 16),
                                    date(2026, 1, 31)], ids=str)
def test_joining_boundaries(slips: SlipLab, joined: date) -> None:
    slips.check(Decimal("3100.00"), JAN, joined)


@pytest.mark.parametrize("relieved", [date(2026, 2, 1), date(2026, 2, 14), date(2026, 2, 27), date(2026, 2, 28)],
                         ids=str)
def test_relieving_boundaries(slips: SlipLab, relieved: date) -> None:
    slips.check(Decimal("2800.00"), FEB, date(2025, 6, 1), relieved)


def test_join_and_leave_in_same_month(slips: SlipLab) -> None:
    slips.check(Decimal("3000.00"), FEB, date(2026, 2, 10), date(2026, 2, 20))


@settings(max_examples=EXAMPLES, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(base=st.decimals(min_value=Decimal("500.00"), max_value=Decimal("25000.00"), places=2),
       month=st.sampled_from([JAN, FEB, date(2026, 4, 1)]), join_day=st.integers(0, 31),
       leave_offset=st.one_of(st.none(), st.integers(0, 30)))
def test_generated_proration(slips: SlipLab, base: Decimal, month: date, join_day: int,
                             leave_offset: int | None) -> None:
    days = calendar.monthrange(month.year, month.month)[1]
    joined = month - timedelta(days=1) if join_day == 0 else month.replace(day=min(join_day, days))
    relieved = None if leave_offset is None else min(max(joined, month) + timedelta(days=leave_offset),
                                                     month.replace(day=days))
    slips.check(base, month, joined, relieved)


def test_insert_response_matches_stored_slip(slips: SlipLab) -> None:
    """Integrations read the REST response; it should carry the same money values that are stored."""
    stored = slips.slip(Decimal("500.00"), JAN, date(2026, 1, 25))
    sent = slips.last_insert_response
    assert (sent.gross_pay, sent.net_pay) == (stored.gross_pay, stored.net_pay), (
        f"insert response gross/net {sent.gross_pay}/{sent.net_pay} != stored {stored.gross_pay}/{stored.net_pay} "
        f"(slip {stored.name}): net_pay is not rounded to currency precision before the response"
    )
