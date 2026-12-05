"""Turns an order event into the text of a customer email."""


def euros(cents: int) -> str:
    return f"EUR {cents / 100:,.2f}"


def build_notification(event: dict) -> dict:
    data = event["data"]
    short_id = data["order_id"][:8]
    kind = event["event_type"]
    if kind == "OrderPlaced":
        message = f"We received order {short_id} ({len(data['items'])} items, {euros(data['total_cents'])})."
    elif kind == "OrderConfirmed":
        message = f"Payment received. Order {short_id} is confirmed and will be packed today."
    elif kind == "OrderCancelled":
        message = f"Order {short_id} was cancelled: {data.get('reason', 'payment failed')}. You have not been charged."
    else:
        raise ValueError(f"no template for {kind}")
    return {"order_id": data["order_id"], "kind": kind,
            "recipient": data["customer_email"], "message": message}
