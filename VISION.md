# payroll-testkit — Vision, Goals & Roadmap

> This document is the source of truth for *why* this project exists, *what* it must always respect,
> and *where* it is going. Read it before starting any work session (human or AI).

---

## 1. Mission

**Help QA engineers find payroll bugs before employees' paychecks do.**

payroll-testkit gives teams a ready, domain-aware toolkit for testing payroll and time-tracking systems:
realistic generated timesheets, reference calculations, universal invariants, and clear discrepancy reports —
for any system, in any language.

## 2. The problem

- Payroll errors are costly: underpaid overtime, lost cents across thousands of employees, wage claims, lost trust.
- The hardest bugs live at the edges: 1 minute over a threshold, a shift crossing midnight, `float` rounding,
  a rate changing mid-period, a mid-month hire.
- Generic tools (pytest, Hypothesis) don't know the payroll domain, so every team rebuilds the same generators,
  boundary cases and expected-value logic from scratch — or doesn't test them at all.

## 3. Who it is for

| Persona | Need |
|---|---|
| QA / SDET at a payroll, HR or time-tracking SaaS | Catch calculation bugs in CI, before release |
| Developer of an in-house payroll module (ERP, gig platform) | Confidence that rules are implemented correctly |
| Payroll implementation consultant | Verify a configured system against expected rules |
| Team building an AI assistant that answers pay questions | Measure whether the AI's numbers are actually right |

## 4. Vision (12–18 months)

payroll-testkit is **the standard open-source toolkit** a team reaches for when testing pay calculations:

- installed with `pip install payroll-testkit`, plugged into pytest in minutes;
- ships rule packs for several countries/states, contributed by the community;
- has a public record of real bugs it found in open-source payroll systems;
- can evaluate AI agents that answer payroll questions;
- produces reports that non-engineers (payroll managers) can read.

## 5. Non-goals

- **Not a payroll engine.** The oracle exists to *test* systems, not to run payroll in production.
- **Not legal or tax advice.** Bundled rules are simplified reference models.
- **No bundled official tax tables** that must be kept current by law. Provide interfaces; users plug in their own.
- **No UI product.** Integrations (Playwright, Allure) yes; a standalone app no.

---

## 6. Principles — must ALWAYS be respected

These are hard rules. A change that breaks one of them is not accepted.

1. **Money is `Decimal`, never `float`.** Floats are rejected at the boundary (`to_decimal`).
2. **Minute-level precision.** Time is counted in integer minutes; hours are derived exactly (`minutes / 60`).
3. **System-agnostic.** The core never assumes a language, framework or vendor. Systems plug in via `PayrollSystem`.
4. **The oracle stays simple and readable.** Clarity beats completeness: a reviewer must be able to verify the
   expected value by reading the rule. If a rule becomes complex, split it into composable rules.
5. **Every rule is configurable and documented.** All thresholds, multipliers and rounding modes are parameters
   with documented defaults, a link to the public source, and a "simplified, not legal advice" note.
6. **Synthetic data only.** No real employee, customer or company data — in code, tests, fixtures, issues or docs.
7. **Minimal dependencies.** Core depends only on Hypothesis. Integrations (HTTP clients, Allure, etc.) are optional extras.
8. **Deterministic and reproducible.** Same input → same output. Failures must be reproducible from the reported example.
9. **Readable failures.** Every check fails with a human-readable explanation, not a bare `assert`.
10. **Boundaries are tested explicitly.** Every threshold gets tests just below, at, and just above it.
11. **Every bug class has a demo.** When the toolkit learns to catch a new kind of bug, add it to `examples/`.
12. **Independence from any employer.** No code, data, rules or business logic from any company the maintainers
    work for. Built on public rules and synthetic data only.

---

## 7. Architecture & contracts

```
src/payroll_testkit/
  money.py        Decimal helpers: to_decimal, round_money, money_close
  model.py        Shift, Timesheet, PayLine, PayResult (frozen dataclasses)
  rules/          OvertimeRule protocol + rule packs (us_flsa, daily_tiered)
  oracle.py       ReferenceCalculator(rule) -> expected PayResult
  properties.py   Reusable checks (invariants, monotonicity, oracle match)
  diff.py         compare() + format_report()
  strategies.py   Hypothesis generators (shifts, workweeks, boundary_workweeks)
  adapters/       PayrollSystem protocol, FunctionSystem, HttpPayrollSystem
examples/         Buggy system + demo tests (xfail strict) + run_demo.py
tests/            Tests of the toolkit itself
```

**Stable contracts (change only with a deprecation path):**

- `OvertimeRule`: `multipliers: dict[str, Decimal]` and `split_minutes(timesheet) -> dict[str, int]`.
  The sum of split minutes must equal the timesheet's total paid minutes.
- `PayrollSystem`: `calculate(timesheet) -> PayResult`.
- `PayResult.gross` / `.net` are *as reported by the system*, never silently recomputed.
- Pay codes are uppercase strings: `REG`, `OT125`, `OT150`, … New codes are documented in the rule.

---

## 8. Roadmap

Status legend: ✅ done · 🔜 next · ⏳ later

### Phase 0 — Scaffold (v0.1) ✅
- [x] Data model, money helpers, weekly + daily tiered rules
- [x] Reference calculator, invariants, diff report
- [x] Hypothesis strategies incl. threshold-boundary weeks
- [x] Function + HTTP adapters
- [x] Buggy-system demo, README, CI, MIT license

### Phase 1 — Foundations (v0.2) 🔜
- [ ] pytest plugin: fixtures (`payroll_oracle`, `payroll_system`), markers, CLI options (e.g. `--payroll-examples`)
- [ ] Type checking: `mypy --strict` passes; `py.typed` marker
- [ ] Test coverage ≥ 90% (`pytest-cov` in CI)
- [x] Invariant: rule split minutes sum to total minutes (property test for every rule)
- [ ] Examples: HTTP API against a local fake server; Playwright UI example
- [ ] `CHANGELOG.md`, semantic versioning
- [ ] Publish to PyPI (check name availability first)

**Done when:** `pip install payroll-testkit` works, a new user can follow README and get a failing-then-passing test in under 10 minutes.

### Phase 2 — Real-world rules (v0.3) ⏳
- [ ] Timezone-aware shifts (`zoneinfo`), DST transitions in strategies
- [ ] Multi-week periods (biweekly, semi-monthly, monthly) with workweek boundaries
- [ ] Mid-period rate change; mid-period hire/termination proration
- [ ] California-style daily overtime + 7th consecutive day rule
- [x] Night-shift and holiday premiums (`NightAwareNorm`, `RestDays`; Israel pack)
- [ ] Time-rounding policies (e.g. nearest 15 min, 7-minute rule) as configurable inputs
- [x] Composable rules (combine weekly + daily without double-paying) — `TieredOvertime`

**Done when:** each rule has boundary tests, a documented public source, and a demo bug it catches.

### Phase 3 — Deductions & net pay (v0.4) ⏳
- [ ] Generic deduction model: fixed, percentage, capped, pre-/post-tax ordering
- [ ] Plug-in interface for tax tables (users supply data; no official tables bundled)
- [ ] Invariants: deduction ordering, caps respected, net never above gross

### Phase 4 — Proof in the wild (v0.5) ⏳
- [x] Run the toolkit against at least one open-source payroll system (e.g. Frappe HRMS) — Frappe HRMS v16, `integrations/frappe_hrms/`
- [ ] Report real bugs upstream (with minimal reproducible examples); submit fixes where possible
- [x] `docs/bugs-found.md`: public log of bugs found, with links to upstream issues (log started; links added as issues are filed)
- [ ] 1–2 written case studies (synthetic data only)

**Done when:** at least 3 real, confirmed upstream issues found by the toolkit.

### Phase 5 — AI agent evaluation (v0.6) ⏳
- [ ] Generate natural-language pay questions from timesheets ("How much overtime will I get this week?")
- [ ] Evaluate an AI agent's answers against the oracle: exact amount, correct rule cited, abstains when data is missing
- [ ] Metrics report (accuracy to the cent, hallucination rate, abstention rate)

### Phase 6 — Reporting (v0.7) ⏳
- [ ] HTML discrepancy report readable by payroll managers
- [ ] Allure 3 plugin: discrepancies grouped by pay code / rule, money impact totals

### Phase 7 — Stable (v1.0) ⏳
- [ ] Public API frozen and documented; deprecation policy
- [ ] Documentation site (MkDocs) with tutorials and rule-pack guide
- [ ] At least 2 rule packs contributed by external contributors

---

## 9. Success metrics

| Metric | 6 months | 12 months |
|---|---|---|
| GitHub stars | 100 | 500 |
| PyPI monthly downloads | 500 | 3,000 |
| External contributors | 2 | 10 |
| Companies/teams using it (public or by letter) | 2 | 5+ |
| Confirmed upstream bugs found | 3 | 10 |
| Articles / talks about the approach | 2 | 5 |

Keep evidence of each metric (screenshots, links, letters) in a private folder outside this repo.

---

## 10. Definition of Done (every change)

- [ ] Principles in §6 respected
- [ ] Tests added/updated, including boundary cases; `pytest` green
- [ ] `ruff check .` clean (and `mypy --strict` once Phase 1 lands)
- [ ] Public API changes reflected in README and CHANGELOG
- [ ] New bug class → new demo in `examples/`
- [ ] No real data anywhere

---

## 11. Working agreement for AI coding sessions (Claude Code)

1. Read this file and `README.md` first. Respect §6 without exception.
2. Pick the next unchecked item of the current phase; state which one before starting.
3. Write boundary/property tests first, then the implementation.
4. Run `pytest` and `ruff check .` before declaring a task done; report results honestly.
5. Do not add runtime dependencies to the core. Optional extras need a clear reason.
6. Keep the oracle simple; prefer a new small rule over complicating an existing one.
7. When a rule is based on law, add the public source link and the "simplified, not legal advice" note.
8. Update the checkboxes in §8 when an item is completed.
9. If a request conflicts with this document, stop and ask the maintainer.

---

## 12. Open questions

- Package name on PyPI: confirm `payroll-testkit` is free.
- License: MIT now; consider Apache-2.0 (explicit patent grant) before v1.0 if companies ask.
- pytest plugin auto-registration via entry point vs explicit import?
