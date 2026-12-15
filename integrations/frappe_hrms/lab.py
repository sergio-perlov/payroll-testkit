"""One-time, idempotent setup of a synthetic lab company inside a throwaway HRMS site.

Everything here is invented test data: a fictional company, an empty holiday list, two salary
components and one salary structure. Run it against a disposable site only.
"""

from __future__ import annotations

from dataclasses import dataclass

from .client import FrappeClient

COMPANY = "PTK Synthetic Co"
ABBR = "PTK"
CURRENCY = "USD"
HOLIDAY_LIST = "PTK No Holidays"
WEEKEND_HOLIDAY_LIST = "PTK Weekends Off"
OVERTIME_COMPONENT = "PTK Overtime"
BASIC_COMPONENT = "PTK Basic"
SALARY_STRUCTURE = "PTK Overtime Only"


@dataclass(frozen=True)
class Lab:
    company: str = COMPANY
    currency: str = CURRENCY
    holiday_list: str = HOLIDAY_LIST
    overtime_component: str = OVERTIME_COMPONENT
    salary_structure: str = SALARY_STRUCTURE
    basic_component: str = BASIC_COMPONENT
    weekend_holiday_list: str = WEEKEND_HOLIDAY_LIST
    payroll_payable_account: str = f"Payroll Payable - {ABBR}"


def ensure_lab(client: FrappeClient) -> Lab:
    lab = Lab()
    settings = client.get("System Settings", "System Settings")
    if not settings.get("setup_complete"):
        client.call(
            "frappe.desk.page.setup_wizard.setup_wizard.setup_complete",
            args={
                "language": "English (United States)",
                "country": "United States",
                "timezone": "America/New_York",
                "currency": CURRENCY,
                "full_name": "Lab Admin",
                "email": "lab-admin@example.com",
                "company_name": COMPANY,
                "company_abbr": ABBR,
                "chart_of_accounts": "Standard",
                "fy_start_date": "2026-01-01",
                "fy_end_date": "2026-12-31",
                "setup_demo": 0,
            },
        )
    if not client.exists("Company", COMPANY):
        client.insert({"doctype": "Company", "company_name": COMPANY, "abbr": ABBR, "default_currency": CURRENCY,
                       "country": "United States"})
    if not client.exists("Holiday List", HOLIDAY_LIST):
        client.insert({"doctype": "Holiday List", "holiday_list_name": HOLIDAY_LIST,
                       "from_date": "2025-01-01", "to_date": "2027-12-31", "holidays": []})
    if not client.exists("Holiday List", WEEKEND_HOLIDAY_LIST):
        client.insert({"doctype": "Holiday List", "holiday_list_name": WEEKEND_HOLIDAY_LIST,
                       "from_date": "2025-01-01", "to_date": "2027-12-31", "weekly_off": "Saturday",
                       "holidays": _weekends(2025, 2027)})
    if not client.get_list("Holiday List Assignment", [["assigned_to", "=", COMPANY], ["docstatus", "=", 1]]):
        client.insert_and_submit({"doctype": "Holiday List Assignment", "applicable_for": "Company",
                                  "assigned_to": COMPANY, "holiday_list": HOLIDAY_LIST, "from_date": "2025-01-01"})
    client.update("Company", COMPANY, {"default_holiday_list": HOLIDAY_LIST,
                                       "default_payroll_payable_account": lab.payroll_payable_account})
    for name, abbr in ((OVERTIME_COMPONENT, "PTKOT"), (BASIC_COMPONENT, "PTKB")):
        if not client.exists("Salary Component", name):
            client.insert({"doctype": "Salary Component", "salary_component": name, "salary_component_abbr": abbr,
                           "type": "Earning", "depends_on_payment_days": 0})
    if not client.exists("Salary Structure", SALARY_STRUCTURE):
        client.insert_and_submit(
            {
                "doctype": "Salary Structure",
                "name": SALARY_STRUCTURE,
                "__newname": SALARY_STRUCTURE,
                "company": COMPANY,
                "currency": CURRENCY,
                "payroll_frequency": "Monthly",
                "is_active": "Yes",
                "earnings": [{"salary_component": BASIC_COMPONENT, "amount_based_on_formula": 1, "formula": "base"}],
            }
        )
    return lab


def _weekends(first_year: int, last_year: int) -> list[dict[str, object]]:
    from datetime import date, timedelta

    day, end, rows = date(first_year, 1, 1), date(last_year, 12, 31), []
    while day <= end:
        if day.weekday() >= 5:
            rows.append({"holiday_date": day.isoformat(), "description": day.strftime("%A"), "weekly_off": 1})
        day += timedelta(days=1)
    return rows
