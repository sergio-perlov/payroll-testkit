# payroll-testkit

[![CI](https://github.com/sergio-perlov/payroll-testkit/actions/workflows/ci.yml/badge.svg)](https://github.com/sergio-perlov/payroll-testkit/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white)
[![Hypothesis](https://img.shields.io/badge/property--based-Hypothesis-6E40C9)](https://hypothesis.readthedocs.io/)
![pytest](https://img.shields.io/badge/pytest-ready-0A9EDC?logo=pytest&logoColor=white)
[![Real bugs found](https://img.shields.io/badge/real%20bugs%20found-4%20in%20Frappe%20HRMS-DC3C3D)](docs/bugs-found.md)
![Money is Decimal](https://img.shields.io/badge/money-Decimal%2C%20never%20float-E2B547)
[![Ruff](https://img.shields.io/badge/lint-ruff-D7FF64?logo=ruff&logoColor=black)](https://github.com/astral-sh/ruff)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

**Find payroll bugs before your customers' paychecks do.**

`payroll-testkit` is a Python toolkit for QA engineers who test payroll and time-tracking systems.
Instead of hand-writing a few hundred examples, you describe *what must always be true* —
and the toolkit generates thousands of realistic, edge-case-heavy timesheets to try to break your system.

It works with any system, in any language: call it as a Python function, over HTTP, or through your UI tests.

![A real overtime bug found in Frappe HRMS v16](docs/screenshots/hrms-bug.png)

*A real bug the toolkit found in [Frappe HRMS](https://github.com/frappe/hrms) v16 (synthetic lab data): one minute
of overtime is paid as 0.02h. More in [`docs/bugs-found.md`](docs/bugs-found.md).*

> Status: early alpha (0.1). APIs may change. Feedback and contributions are very welcome.

## Why

Payroll bugs are expensive and hard to spot:

- an overtime threshold checked with `>` instead of `>=`, or ignoring the last few minutes;
- money computed in `float`, losing a cent here and there across thousands of employees;
- shifts that cross midnight attributed to the wrong day;
- totals that don't match the lines on the payslip.

Example-based tests rarely hit these edges. Property-based testing (via [Hypothesis](https://hypothesis.readthedocs.io/))
and differential testing against a small reference model do.

## What's inside

| Module | What it gives you |
|---|---|
| `strategies` | Hypothesis generators: shifts (incl. overnight), workweeks, weeks that land within minutes of an overtime threshold |
| `rules` | Generic overtime blocks (ladders, daily/night norms, weekly caps, rest days & holidays) and jurisdiction packs built from them: US (FLSA-style), Israel |
| `oracle` | `ReferenceCalculator` — a small, readable expected-pay model built from a rule |
| `properties` | Ready checks: gross = sum of lines, net = gross − deductions, no negatives, deterministic, more work never pays less, matches oracle |
| `diff` | Line-by-line discrepancy report (by pay code, gross, net) |
| `adapters` | Plug in your system: a Python function or an HTTP/JSON API (stdlib only) |

## Quick start

```bash
pip install -e ".[dev]"   # PyPI release coming soon
```

```python
from hypothesis import given
from payroll_testkit import ReferenceCalculator, HttpPayrollSystem, PayResult
from payroll_testkit.rules import WeeklyOvertime
from payroll_testkit.strategies import boundary_workweeks
from payroll_testkit.properties import check_matches_oracle, check_all_invariants
from decimal import Decimal

oracle = ReferenceCalculator(WeeklyOvertime(threshold_hours=40))

system = HttpPayrollSystem(
    url="https://staging.example.com/api/payroll/calculate",
    to_request=lambda ts: {
        "employeeId": ts.employee_id,
        "rate": str(ts.hourly_rate),
        "shifts": [{"start": s.start.isoformat(), "end": s.end.isoformat(),
                    "breakMinutes": s.unpaid_break_minutes} for s in ts.shifts],
    },
    from_response=lambda data: PayResult(gross=Decimal(data["gross"]), net=Decimal(data["net"])),
)

@given(boundary_workweeks(threshold_hours=40))
def test_overtime_threshold(timesheet):
    check_all_invariants(system, timesheet)
    check_matches_oracle(system, oracle, timesheet)
```

When something is wrong, Hypothesis shrinks the failure to a minimal timesheet and you get a report like:

```
Payroll discrepancies for 40.5h at 31.45/h:
  REG        expected    1258.00  actual    1273.72  diff +15.72
  OT150      expected      23.59  actual          0  diff -23.59
  GROSS      expected    1281.59  actual    1273.72  diff -7.87
  NET        expected    1281.59  actual    1273.72  diff -7.87
```

## Demo: catching real bugs

`examples/buggy_payroll.py` contains two classic bugs (overtime check that drops minutes, float money).
`examples/test_demo_buggy_system.py` finds both. The tests are marked `xfail(strict=True)`,
so CI is green *because* the bugs are found.

```bash
pytest examples -v
python examples/run_demo.py
```

Remove the `xfail` markers (or run `pytest examples --runxfail`) and Hypothesis shrinks each bug to a minimal case on its own:

![Hypothesis shrinks a failing week to 40 hours and 1 minute](docs/screenshots/demo-shrink.png)

```
5 shifts, 40.0167h at 7.25/h          <- one minute over the threshold
  OT150      expected       0.18  actual          0  diff -0.18

1 shifts, 0.5000h at 7.25/h           <- 3.625 rounded with float round()
  REG        expected       3.63  actual       3.62  diff -0.01
```

## See it on a dashboard

Results, money at risk and **feature coverage** (`qa-features.toml`: which product features are checked, which
fail, which have no test yet) can stream live to [QA Console](https://github.com/sergio-perlov/qa-console):

![Feature coverage in QA Console](docs/screenshots/qa-console-feature-coverage.png)

## Jurisdiction packs

Rules are assembled from small generic blocks, so a new country is a short file, not a fork:

| Block | What it models |
|---|---|
| `Ladder` | overtime tiers climbed in order, e.g. 2h at 125%, then 150% |
| `FixedNorm` / `NightAwareNorm` | the day's regular minutes, per weekday if needed; a shorter norm when a shift has ≥ 2h at night |
| `RestDays` | weekly rest days and user-supplied holidays, paid by their own ladder |
| `TieredOvertime(weekly_regular_cap=…)` | combines them; minutes beyond the weekly cap become overtime, never counted twice |

| Pack | Rule |
|---|---|
| `us_flsa()` | 1.5× above 40h per workweek |
| `israel_hours_of_work(days_per_week=5)` | 5-day week: 4 × 8.6h + 7.6h Thursday (6-day: 8h), 7h night, 42h week, 125% → 150%, rest day 150% → 175% → 200% |

```python
from payroll_testkit.rules import FixedNorm, Ladder, RestDays, TieredOvertime
from decimal import Decimal

my_country = TieredOvertime(
    norm=FixedNorm(8 * 60),
    ladder=Ladder((None, "OT150", Decimal("1.5"))),
    rest_days=RestDays(weekdays=frozenset({6}), ladder=Ladder((None, "SUN200", Decimal("2")))),
    weekly_regular_cap=40 * 60,
)
```

Every rule is property-tested: the split never loses or invents a minute, and more work never pays less.

## Rules are configurable — and not legal advice

The bundled rules are simplified reference models for testing. Thresholds, multipliers and rounding
are parameters, because they depend on country, state, contract and work arrangement.
Always confirm the expected behaviour with your payroll or legal team.

## Roadmap

- [x] Composable rule blocks; US and Israel packs (night norm, rest days, holidays, weekly cap)
- [ ] More rule packs (California daily overtime + 7th day, EU working-time packs, proration)
- [ ] pytest plugin with ready-made fixtures
- [ ] Deductions and tax-table modules
- [ ] Evaluating AI agents that answer payroll questions against the oracle
- [ ] Allure 3 plugin: money-discrepancy dashboards
- [ ] Publish to PyPI

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Rule packs for new countries are especially welcome.

## License

MIT
