<!-- DRAFT for github.com/frappe/hrms/issues/new — not filed yet. Synthetic data only. Minor severity. -->

# Salary Slip: `net_pay` returned by the API is not rounded to currency precision

**Version:** HRMS v16.60.3 (version-16 @ 5853ecb)

## Summary

`SalarySlip.set_net_pay()` / `calculate_net_pay()` compute
`net_pay = flt(gross_pay) - (flt(total_deduction) + flt(total_loan_repayment))` without
`self.precision("net_pay")`. The database column rounds the value on save, but the in-memory document —
which is what `POST /api/resource/Salary Slip` (and hooks / server scripts running on the same request)
return and see — carries the float artefact.

## Steps to reproduce

1. Monthly structure: earning `base` (depends on payment days), deductions `basic * 0.1` and a fixed 25.00.
2. Assignment `base = 500`, employee joined 2026-01-25.
3. `POST /api/resource/Salary Slip` for January 2026.

## Actual

Response: `gross_pay = 112.9`, `net_pay = 76.61000000000001`.
`GET` of the same slip: `net_pay = 76.61`.

## Expected

The response (and every hook in the same transaction) sees `76.61`.
`base_net_pay` is already wrapped in `flt(..., self.precision("base_net_pay"))`; `net_pay` could be too.

Note: `rounded_total` was not affected in our tests — `frappe.utils.rounded` tolerates the artefact
(checked every base from 500.00 to 25,000.00 in 0.01 steps).

Found with [payroll-testkit](https://github.com/sergio-perlov/payroll-testkit).
