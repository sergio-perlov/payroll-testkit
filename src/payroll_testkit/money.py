"""Money helpers. All amounts are ``Decimal`` — never ``float``."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")
ZERO = Decimal("0")


def to_decimal(value: Decimal | int | str) -> Decimal:
    """Convert to Decimal. Floats are rejected on purpose: they carry binary rounding errors."""
    if isinstance(value, float):
        raise TypeError("Use Decimal or str for money, not float (e.g. Decimal('19.99')).")
    return value if isinstance(value, Decimal) else Decimal(value)


def round_money(amount: Decimal, rounding: str = ROUND_HALF_UP) -> Decimal:
    """Round to cents. Default is half-up, the usual payroll convention."""
    return amount.quantize(CENT, rounding=rounding)


def money_close(a: Decimal, b: Decimal, tolerance: Decimal = ZERO) -> bool:
    """True when two amounts differ by no more than ``tolerance``."""
    return abs(a - b) <= tolerance
