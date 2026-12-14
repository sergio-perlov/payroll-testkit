# Contributing

Thanks for helping make payroll software more reliable!

## Setup

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest
ruff check .
```

## Adding a rule pack

1. Create `src/payroll_testkit/rules/<name>.py` with a class that has `multipliers` and `split_minutes(timesheet)`.
2. Make every threshold and multiplier a parameter, with documented defaults.
3. Add a docstring that cites the public source of the rule and states that it is a simplified testing oracle.
4. Add example-based tests for boundaries (just below, at, and just above each threshold).

## Ground rules

- Money is `Decimal`, never `float`.
- No real employee or company data in tests or issues — synthetic data only.
- Keep the core dependency-free except for Hypothesis.
