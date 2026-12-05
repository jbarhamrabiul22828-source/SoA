"""Component tests: the whole service through HTTP, with SQLite and a fake broker."""
import pytest

from tests.conftest import CUSTOMER, headers, order_body


def test_place_order_returns_201_and_publishes_order_placed(client, bus):
    response = client.post("/orders", json=order_body(),
                           headers=headers("key-00000001", **{"X-Correlation-ID": "test-corr-1"}))

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "PENDING_PAYMENT"
    assert body["total_cents"] == 4897
    assert response.headers["X-Correlation-ID"] == "test-corr-1"

    assert len(bus.published) == 1
    routing_key, event = bus.published[0]
    assert routing_key == "order.placed"
    assert event["event_type"] == "OrderPlaced"
    assert event["data"]["order_id"] == body["order_id"]
    assert event["correlation_id"] == "test-corr-1"


def test_retry_with_same_idempotency_key_does_not_create_a_second_order(client, bus):
    first = client.post("/orders", json=order_body(), headers=headers("key-00000002"))
    second = client.post("/orders", json=order_body(), headers=headers("key-00000002"))

    assert first.status_code == 201
    assert second.status_code == 200
    assert second.json()["order_id"] == first.json()["order_id"]
    assert len(bus.published) == 1


def test_invalid_quantity_returns_422(client, bus):
    response = client.post("/orders", json=order_body(quantity=0), headers=headers("key-00000003"))
    assert response.status_code == 422
    assert bus.published == []


def test_missing_idempotency_key_returns_422(client):
    assert client.post("/orders", json=order_body(), headers={"X-Customer-ID": CUSTOMER}).status_code == 422


def test_client_cannot_set_the_price(client, bus):
    body = order_body()
    body["items"][0]["unit_price_cents"] = 1  # ignored: prices come from the catalogue
    response = client.post("/orders", json=body, headers=headers("key-00000010"))
    assert response.json()["total_cents"] == 4897


def test_unknown_product_returns_422(client):
    body = {"customer_email": "a@example.com", "items": [{"sku": "NOT-A-PRODUCT", "quantity": 1}]}
    assert client.post("/orders", json=body, headers=headers("key-00000011")).status_code == 422


def test_customer_cannot_read_another_customers_order(client):
    order_id = client.post("/orders", json=order_body(), headers=headers("key-00000012")).json()["order_id"]
    response = client.get(f"/orders/{order_id}", headers={"X-Customer-ID": "cust-9999"})
    assert response.status_code == 404


def test_reused_idempotency_key_from_another_customer_is_refused(client):
    client.post("/orders", json=order_body(), headers=headers("key-00000013"))
    response = client.post("/orders", json=order_body(), headers=headers("key-00000013", customer="cust-9999"))
    assert response.status_code == 409


def test_payment_event_with_wrong_type_is_rejected(client, bus):
    order_id = client.post("/orders", json=order_body(), headers=headers("key-00000014")).json()["order_id"]
    handler = bus.handlers["payment.authorised"]
    with pytest.raises(ValueError):
        client.portal.call(handler, "payment.authorised",
                           payment_event(order_id, "PaymentFailed", "11111111-0000-0000-0000-000000000009"))
    assert client.get(f"/orders/{order_id}", headers={"X-Customer-ID": CUSTOMER}).json()["status"] == "PENDING_PAYMENT"


def payment_event(order_id: str, event_type: str, event_id: str) -> dict:
    return {"event_id": event_id, "event_type": event_type, "version": 1,
            "occurred_at": "2026-11-20T10:00:00+00:00", "correlation_id": "test-corr",
            "data": {"order_id": order_id, "reason": "card declined"}}


def test_payment_authorised_confirms_order(client, bus):
    order_id = client.post("/orders", json=order_body(), headers=headers("key-00000004")).json()["order_id"]
    handler = bus.handlers["payment.authorised"]

    client.portal.call(handler, "payment.authorised",
                       payment_event(order_id, "PaymentAuthorised", "11111111-0000-0000-0000-000000000001"))

    assert client.get(f"/orders/{order_id}", headers={"X-Customer-ID": CUSTOMER}).json()["status"] == "CONFIRMED"
    assert bus.published[-1][0] == "order.confirmed"


def test_payment_failed_cancels_order_as_compensation(client, bus):
    order_id = client.post("/orders", json=order_body(), headers=headers("key-00000005")).json()["order_id"]
    handler = bus.handlers["payment.failed"]

    client.portal.call(handler, "payment.failed",
                       payment_event(order_id, "PaymentFailed", "11111111-0000-0000-0000-000000000002"))

    assert client.get(f"/orders/{order_id}", headers={"X-Customer-ID": CUSTOMER}).json()["status"] == "CANCELLED"
    assert bus.published[-1][0] == "order.cancelled"


def test_redelivered_payment_event_is_processed_once(client, bus):
    order_id = client.post("/orders", json=order_body(), headers=headers("key-00000006")).json()["order_id"]
    handler = bus.handlers["payment.authorised"]
    event = payment_event(order_id, "PaymentAuthorised", "11111111-0000-0000-0000-000000000003")

    client.portal.call(handler, "payment.authorised", event)
    client.portal.call(handler, "payment.authorised", event)

    confirmed = [rk for rk, _ in bus.published if rk == "order.confirmed"]
    assert len(confirmed) == 1


def test_health_endpoints(client):
    assert client.get("/health/live").status_code == 200
    assert client.get("/health/ready").json() == {"database": True, "broker": True}
