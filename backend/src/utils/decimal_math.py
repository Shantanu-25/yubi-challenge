"""Deterministic Decimal helpers for financial accounting."""

from decimal import Decimal, ROUND_HALF_UP
from typing import Union

NumericInput = Union[Decimal, int, float, str]

ZERO = Decimal("0")
ONE = Decimal("1")
PRECISION_8 = Decimal("0.00000001")
PRECISION_6 = Decimal("0.000001")
PRECISION_4 = Decimal("0.0001")
PRECISION_2 = Decimal("0.01")


def to_decimal(value: NumericInput) -> Decimal:
    """Convert numeric input safely to Decimal without binary float artifacts."""
    if isinstance(value, Decimal):
        return value
    if isinstance(value, float):
        return Decimal(str(value))
    return Decimal(value)


def q8(value: NumericInput) -> Decimal:
    """Quantize to 8 decimal places (matches NUMERIC(20, 8))."""
    return to_decimal(value).quantize(PRECISION_8, rounding=ROUND_HALF_UP)


def q4(value: NumericInput) -> Decimal:
    """Quantize to 4 decimal places."""
    return to_decimal(value).quantize(PRECISION_4, rounding=ROUND_HALF_UP)


def q2(value: NumericInput) -> Decimal:
    """Quantize to 2 decimal places."""
    return to_decimal(value).quantize(PRECISION_2, rounding=ROUND_HALF_UP)
