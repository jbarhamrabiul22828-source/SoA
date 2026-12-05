"""Price list used by the prototype.

Prices are never taken from the client. In the full design the Order service reads them
from the Catalogue service (and caches them); here a fixed list stands in for it.
"""
PRICES_CENTS = {
    "KETTLE-2200": 1999,
    "USB-C-CABLE": 899,
    "AIRFRYER-5L": 8999,
    "TV-55-4K": 49900,
    "LAPTOP-14-PRO": 129900,
    "FRIDGE-NF-400": 74900,
}


def price_of(sku: str) -> int | None:
    return PRICES_CENTS.get(sku)
