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
| 5 | Frappe HRMS v16.60.3 | Timesheet hours stored with 6 decimals (2 min = 0.033333 h); wages are priced from the rounded hours, not the minutes | ±0.01 per log (2 min at 20.25/h: 0.67 instead of 0.68; 22 min: 7.43 instead of 7.42). Found by Hypothesis | bug | not filed yet | — |
| 6 | Frappe HRMS v16.60.3 | REST API crashes (HTTP 500) instead of refusing invalid input: text/list/object/None in money fields (`TypeError`), impossible dates `2026-02-30`, `2026-13-01` in Employee Checkin (`ParserError`), amounts ≥ 1e16 (`MySQL DataError 1264`) | none stored, but clients get a server error instead of a validation message | robustness | not filed yet | — |
| 7 | Frappe HRMS v16.60.3 | Invalid input silently coerced and saved: `base`/`hourly_rate`/`standard_multiplier` = `"abc"`, `""`, `null`, `{}` stored as **0**, `true` stored as **1**; Employee Checkin with `time: null` stored as *now*; empty `log_type` accepted | a salary structure with base 0 or an overtime rate of 0 is saved without warning | bug | not filed yet | — |

## Checked and found correct (Frappe HRMS v16.60.3)

- Cancelling an Overtime Slip is blocked while its Additional Salary exists.
- Weekend overtime uses the weekend multiplier (holidays resolved via Holiday List Assignment).
- Night shift 22:00–06:00 crossing midnight: overtime and attendance date.
- Salary Slip proration on joining / relieving dates, percentage and fixed deductions, net = gross − deductions
  (boundaries + 40 generated cases, site rounding method honoured).
- Timesheet wages keep minute precision for employees employed the whole month (except the cent of #5).
- API test suite (`test_api_*.py`, ~950 cases): overtime 6–10 h minute by minute, 10 rate and 8 multiplier
  classes, breaks, start times, weekends; joining/relieving on every day of 28/30/31-day months, 10 base
  classes; timesheet minute boundaries and rate classes; state transitions of 5 doctypes (draft → submitted →
  cancelled → amended) and a Hypothesis state machine "slip pays exactly the submitted payments" — all
  correct apart from #1, #2, #5, #6, #7. Repeated submit of a submitted document is accepted as a no-op
  (does not pay twice).

## How to reproduce

The integration lives in [`integrations/frappe_hrms/`](../integrations/frappe_hrms/); it runs against a
throwaway local HRMS site and is skipped unless `HRMS_URL`, `HRMS_API_KEY` and `HRMS_API_SECRET` are set:

```bash
pip install -e ".[dev,frappe-hrms]"
HRMS_URL=http://127.0.0.1:8000 HRMS_API_KEY=... HRMS_API_SECRET=... pytest integrations -v
```
