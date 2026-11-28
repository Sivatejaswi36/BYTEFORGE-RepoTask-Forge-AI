"""Baseline unit tests for the sample ledger calculator."""

from ledger.calculator import add_amounts, apply_discount, calculate_ratio


def test_add_amounts() -> None:
    assert add_amounts(10.25, 4.75) == 15.0


def test_apply_discount() -> None:
    assert apply_discount(100.0, 20.0) == 80.0


def test_calculate_ratio() -> None:
    assert calculate_ratio(10.0, 2.0) == 5.0
