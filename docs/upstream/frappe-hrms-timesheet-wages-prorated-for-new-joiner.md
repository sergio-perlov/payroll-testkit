<!-- DRAFT for github.com/frappe/hrms/issues/new — not filed yet. Synthetic data only. -->

# Timesheet-based salary: hourly wages of a mid-month joiner are prorated by payment days (underpaid)

**Version:** HRMS v16.60.3 (version-16 @ 5853ecb), ERPNext version-16

## Summary

For a Salary Structure with *Salary Slip Based on Timesheet*, wages are `hour_rate × total_working_hours`.
When the employee joined (or leaves) inside the payroll period, `SalarySlip.get_amount_based_on_payment_days()`
additionally multiplies the timesheet component by `payment_days / total_working_days`:

```python
and (
    row.salary_component != timesheet_component
    or getdate(self.start_date) < self.joining_date
    or (self.relieving_date and getdate(self.end_date) > self.relieving_date)
)
```

The logged hours already cover only the days after joining, so the employee is cut twice.
`depends_on_payment_days` is `1` by default on a new Salary Component, so this is the out-of-the-box result.

## Steps to reproduce

1. Salary Component "Hourly Wage" (Earning, defaults untouched).
2. Salary Structure, monthly, *Salary Slip Based on Timesheet* = 1, component "Hourly Wage", hour rate 40.
3. Employee joined **2026-01-26**, assignment from that date.
4. Timesheet: 8 h on Jan 26, 27 and 28 (24 h), submitted.
5. Create the January 2026 Salary Slip.

## Expected

24 h × 40 = **960.00**

## Actual

`total_working_hours = 24`, `payment_days = 6 / 31`, wages = **185.81** (960 × 6/31) — 80.6% less.

| Joined | Hours logged | Expected | HRMS |
|---|---|---|---|
| 2026-01-02 | 24 | 960.00 | 929.03 |
| 2026-01-16 | 24 | 960.00 | 495.48 |
| 2026-01-26 | 24 | 960.00 | 185.81 |

Employees who joined on or before the 1st are paid correctly (minute precision verified: 61 min → 40.67).

## Suggested fix

Do not apply payment-days proration to the timesheet wage component (hours are the measure of work),
or prorate only a structure-defined fixed amount, never `hour_rate × hours`.

## Related observation (design question)

`set_time_sheet()` selects timesheets by `start_date` within the period, so a timesheet with logs on
Jan 31 and Feb 1 is paid entirely in January (16 h instead of 8 h). Not lost, but paid in the wrong period.

Found with [payroll-testkit](https://github.com/sergio-perlov/payroll-testkit).
