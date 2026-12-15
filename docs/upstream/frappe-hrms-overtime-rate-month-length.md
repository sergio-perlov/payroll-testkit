<!-- DRAFT for github.com/frappe/hrms (issue or discussion) — not filed yet. Synthetic data only. -->

# "Salary Component Based" overtime rate changes with the number of days in the month

**Version:** HRMS v16.60.3 (version-16 @ 5853ecb)

## Summary

For Overtime Type with `overtime_calculation_method = "Salary Component Based"`,
`OvertimeSlip._calculate_component_based_hourly_rate()` computes

```python
applicable_daily_amount = component_amount / payment_days
return applicable_daily_amount / standard_working_hours
```

so the same monthly salary yields a different overtime hourly rate depending on the calendar month.

## Steps to reproduce

1. Salary Structure (monthly) with one earning component, formula `base`; assignment `base = 4800`.
2. Overtime Type: "Salary Component Based" with that component, `standard_multiplier = 1.5`;
   Shift Type 09:00–17:00 (8 h), overtime allowed.
3. Employee works 09:00–18:00 (1 h overtime) on 2026-01-05 and, separately, on 2026-02-02.

## Actual

| Month | Overtime paid for 1 h |
|---|---|
| January (31 days) | 29.03 (4800 / 31 / 8 × 1.5) |
| February (28 days) | 32.14 (4800 / 28 / 8 × 1.5) |

An identical hour of overtime is paid ~10.7% more in February than in January.

## Question / expected

Is the calendar-dependent rate intended? Many payroll setups derive the hourly rate from a fixed
divisor (e.g. annual salary / 52 / weekly hours, or a configured "hours per month"). A configurable
divisor — or at least documenting the current behaviour — would avoid surprises.

Found with [payroll-testkit](https://github.com/sergio-perlov/payroll-testkit).
