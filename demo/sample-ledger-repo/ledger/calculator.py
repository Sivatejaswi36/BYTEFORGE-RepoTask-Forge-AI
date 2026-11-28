"""Basic arithmetic and ledger helper functions."""

from __future__ import annotations


def add_amounts(a: float, b: float) -> float:
    """Return the sum of two monetary amounts."""
    return round(a + b, 2)


def apply_discount(price: float, discount_percent: float) -> float:
    """Apply a percentage discount to a non-negative price."""
    if price < 0:
        raise ValueError("price must be non-negative")
    if not 0 <= discount_percent <= 100:
        raise ValueError("discount_percent must be between 0 and 100")
    return round(price * (1.0 - discount_percent / 100.0), 2)


def calculate_ratio(numerator: float, denominator: float) -> float:
    """Divide numerator by denominator."""
    return numerator / denominator
