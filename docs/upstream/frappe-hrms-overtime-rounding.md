<!-- DRAFT for github.com/frappe/hrms/issues/new — not filed yet. Synthetic data only. -->

# Overtime amount is computed from hours rounded to 0.01, not from actual minutes

**Version:** HRMS v16.60.3 (version-16 @ 5853ecb), Frappe/ERPNext version-16

## Summary

Working hours are rounded to two decimals **per check-in/check-out segment** before overtime is
priced (`time_diff_in_hours` in `hr/doctype/employee_checkin/employee_checkin.py`):

```python
def time_diff_in_hours(start, end):
    return round(float((end - start).total_seconds()) / 3600, 2)
```

`get_overtime_data()` then derives `actual_overtime_duration = working_hours - standard_working_hours`,
and `OvertimeSlip.calculate_overtime_amount()` multiplies that rounded duration by the rate.
As a result, the paid overtime differs from the time actually worked — sometimes more, sometimes
less — for any duration that is not a multiple of 36 seconds.

## Steps to reproduce

1. Shift Type 09:00–17:00, `enable_auto_attendance = 1`, `allow_overtime = 1`,
   "Every Valid Check-in and Check-out", "Strictly based on Log Type".
2. Overtime Type: "Fixed Hourly Rate", `hourly_rate = 40`, `standard_multiplier = 1.5`.
3. Employee with that default shift and a submitted Salary Structure Assignment.
4. Employee Checkins: `IN 2026-01-05 09:00:00`, `OUT 2026-01-05 17:01:00` (8h 01m worked).
5. Process auto attendance → create Overtime Slip for the week → Get Overtime Details → submit.

## Expected

Overtime = 1 minute = 1/60 h → 1/60 × 40 × 1.5 = **1.00**

## Actual

Attendance: `working_hours = 8.02`, `actual_overtime_duration = 0.02` → Additional Salary / Salary
Slip overtime = **1.20** (+20%).

More observed cases (rate 40, multiplier 1.5):

| Worked | Expected | HRMS | Diff |
|---|---|---|---|
| 8h 01m | 1.00 | 1.20 | +0.20 |
| 8h 07m | 7.00 | 7.20 | +0.20 |
| 8h 10m | 10.00 | 10.20 | +0.20 |
| 8h 20m | 20.00 | 19.80 | −0.20 (underpaid) |
| 9h 01m | 61.00 | 61.20 | +0.20 |
| 9h 01m with a 30m break (two segments) | 61.00 | 61.20 | +0.20 |
| 7h 59m, 8h 00m | 0.00 | 0.00 | ok |

The error is per segment, so with several IN/OUT pairs per day it accumulates; the maximum error per
segment is 18 s × rate × multiplier.

## Suggested fix

Keep durations exact until the money calculation, e.g. compute working/overtime durations from
seconds (or minutes) and round only the final amount to currency precision. Display-only rounding
of `working_hours` can stay as it is.

## How it was found

Differential testing against a simple reference calculation with
[payroll-testkit](https://github.com/sergio-perlov/payroll-testkit) (property-based, synthetic data).
Hypothesis independently shrank a random week to the minimal case: one shift 06:00–14:01 at rate 7.25
→ expected 0.18, HRMS 0.22.
