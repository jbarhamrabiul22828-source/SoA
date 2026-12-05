"""Unit tests: pure business rules, no I/O. These run first in the pipeline (milliseconds)."""
import pytest

from app.domain import (
    CANCELLED,
    CONFIRMED,
    PENDING_PAYMENT,
    Line,
    OrderError,
    calculate_total_cents,
    can_move,
    validate_lines,
)


def test_total_is_sum_of_quantity_times_price():
    lines = [Line("KETTLE-2200", 2, 1999), Line("USB-C-CABLE", 1, 899)]
    assert calculate_total_cents(lines) == 4897


def test_empty_order_is_rejected():
    with pytest.raises(OrderError):
        validate_lines([])


@pytest.mark.parametrize("quantity", [0, -1, 21])
def test_quantity_out_of_range_is_rejected(quantity):
    with pytest.raises(OrderError):
        validate_lines([Line("TV-55", quantity, 49900)])


def test_zero_price_is_rejected():
    with pytest.raises(OrderError):
        validate_lines([Line("TV-55", 1, 0)])


def test_pending_order_can_be_confirmed_or_cancelled():
    assert can_move(PENDING_PAYMENT, CONFIRMED)
    assert can_move(PENDING_PAYMENT, CANCELLED)


def test_final_states_cannot_change():
    assert not can_move(CONFIRMED, CANCELLED)
    assert not can_move(CANCELLED, CONFIRMED)
