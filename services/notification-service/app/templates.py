"""Turns an order event into the text of a customer email."""

REQUIRED_FIELDS = {
    "OrderPlaced": ("order_id", "customer_email", "items", "total_cents"),
    "OrderConfirmed": ("order_id", "customer_email"),
    "OrderCancelled": ("order_id", "customer_email"),
}


def mask_email(address: str) -> str:
    """GDPR: logs and support screens show m****@example.com, never the full address."""
    local, _, domain = address.partition("@")
    return f"{local[:1]}****@{domain}" if domain else "****"


def check_event(event: dict) -> None:
    """Reject malformed events so they land in the dead-letter queue instead of half-processing."""
    kind = event.get("event_type")
    if kind not in REQUIRED_FIELDS or not isinstance(event.get("data"), dict):
        raise ValueError(f"unsupported event: {kind}")
    missing = [f for f in REQUIRED_FIELDS[kind] if f not in event["data"]]
    if missing or "@" not in str(event["data"].get("customer_email", "")):
        raise ValueError(f"{kind} is missing or has invalid fields: {missing or ['customer_email']}")


def euros(cents: int) -> str:
    return f"EUR {cents / 100:,.2f}"


def build_notification(event: dict) -> dict:
    check_event(event)
    data = event["data"]
    short_id = data["order_id"][:8]
    kind = event["event_type"]
    if kind == "OrderPlaced":
        count = sum(item["quantity"] for item in data["items"])
        items = "1 item" if count == 1 else f"{count} items"
        message = f"We received order {short_id} ({items}, {euros(data['total_cents'])})."
    elif kind == "OrderConfirmed":
        message = f"Payment received. Order {short_id} is confirmed and will be packed today."
    else:
        message = f"Order {short_id} was cancelled: {data.get('reason', 'payment failed')}. You have not been charged."
    return {"order_id": data["order_id"], "kind": kind,
            "recipient": data["customer_email"], "message": message}
