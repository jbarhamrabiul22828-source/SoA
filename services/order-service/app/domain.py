"""Business rules for orders. No database or broker code here, so it is easy to unit test."""
from dataclasses import dataclass

PENDING_PAYMENT = "PENDING_PAYMENT"
CONFIRMED = "CONFIRMED"
CANCELLED = "CANCELLED"

# Allowed state changes in the place-order saga
TRANSITIONS = {
    PENDING_PAYMENT: {CONFIRMED, CANCELLED},
    CONFIRMED: set(),
    CANCELLED: set(),
}

MAX_QUANTITY_PER_LINE = 20


class OrderError(ValueError):
    pass


@dataclass
class Line:
    sku: str
    quantity: int
    unit_price_cents: int


def validate_lines(lines: list[Line]) -> None:
    if not lines:
        raise OrderError("an order needs at least one item")
    for line in lines:
        if line.quantity < 1 or line.quantity > MAX_QUANTITY_PER_LINE:
            raise OrderError(f"quantity for {line.sku} must be between 1 and {MAX_QUANTITY_PER_LINE}")
        if line.unit_price_cents <= 0:
            raise OrderError(f"price for {line.sku} must be positive")


def calculate_total_cents(lines: list[Line]) -> int:
    return sum(line.quantity * line.unit_price_cents for line in lines)


def can_move(current: str, new: str) -> bool:
    return new in TRANSITIONS.get(current, set())
