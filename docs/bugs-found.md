# Bugs found by payroll-testkit

Public log of calculation defects payroll-testkit found in open-source payroll systems.
Every entry was reproduced on a running system with **synthetic data only** (VISION §6.6) and has a
minimal example. "Upstream" links are added once an issue is filed; "Confirmed" means the
maintainers acknowledged it.

| # | System | Finding | Money impact | Kind | Upstream | Confirmed |
|---|---|---|---|---|---|---|
| 1 | Frappe HRMS v16.60.3 | Timesheet-based salary: hourly wages of a mid-month joiner are additionally prorated by payment days | up to −80% (24 h logged, joined Jan 26: 185.81 instead of 960.00) | bug | not filed yet — [draft](upstream/frappe-hrms-timesheet-wages-prorated-for-new-joiner.md) | — |
| 2 | Frappe HRMS v16.60.3 | Overtime hours rounded to 0.01 h per check-in segment before pricing | ± cents per shift (8h01m at 40/h ×1.5: 1.20 instead of 1.00; 8h20m: 19.80 instead of 20.00) | bug | not filed yet — [draft](upstream/frappe-hrms-overtime-rounding.md) | — |
| 3 | Frappe HRMS v16.60.3 | "Salary Component Based" overtime rate divides the monthly amount by the month's payment days | same salary, same hour: 29.03 in January vs 32.14 in February | design question | not filed yet — [draft](upstream/frappe-hrms-overtime-rate-month-length.md) | — |
| 4 | Frappe HRMS v16.60.3 | Salary Slip insert response carries unrounded `net_pay` (76.61000000000001); stored value is correct | none on stored data | minor | not filed yet — [draft](upstream/frappe-hrms-salary-slip-unrounded-net-in-response.md) | — |

## Checked and found correct (Frappe HRMS v16.60.3)

- Cancelling an Overtime Slip is blocked while its Additional Salary exists.
- Weekend overtime uses the weekend multiplier (holidays resolved via Holiday List Assignment).
- Night shift 22:00–06:00 crossing midnight: overtime and attendance date.
- Salary Slip proration on joining / relieving dates, percentage and fixed deductions, net = gross − deductions
  (boundaries + 40 generated cases, site rounding method honoured).
- Timesheet wages keep minute precision for employees employed the whole month.

## How to reproduce

The integration lives in [`integrations/frappe_hrms/`](../integrations/frappe_hrms/); it runs against a
throwaway local HRMS site and is skipped unless `HRMS_URL`, `HRMS_API_KEY` and `HRMS_API_SECRET` are set:

```bash
pip install -e ".[dev,frappe-hrms]"
HRMS_URL=http://127.0.0.1:8000 HRMS_API_KEY=... HRMS_API_SECRET=... pytest integrations -v
```
