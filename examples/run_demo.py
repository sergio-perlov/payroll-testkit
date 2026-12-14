"""Print a human-readable discrepancy report for the buggy system.

Run:  python examples/run_demo.py
"""

from datetime import datetime, timedelta
from decimal import Decimal

from buggy_payroll import buggy_calculate

from payroll_testkit import ReferenceCalculator, Shift, Timesheet, compare, format_report
from payroll_testkit.rules import WeeklyOvertime

# Five 8-hour days plus 30 minutes on Friday: 40.5 hours.
monday = datetime(2026, 1, 5, 9, 0)
shifts = [Shift(monday + timedelta(days=d), monday + timedelta(days=d, hours=8)) for d in range(4)]
shifts.append(Shift(monday + timedelta(days=4), monday + timedelta(days=4, hours=8, minutes=30)))
week = Timesheet(employee_id="E-42", hourly_rate=Decimal("31.45"), shifts=tuple(shifts))

expected = ReferenceCalculator(WeeklyOvertime()).calculate(week)
actual = buggy_calculate(week)
print(format_report(compare(expected, actual), context=f"{week.total_hours}h at {week.hourly_rate}/h"))
