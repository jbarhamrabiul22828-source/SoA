"""Component tests: the whole service through HTTP, with SQLite and a fake broker."""
from tests.conftest import order_body


def test_place_order_returns_201_and_publishes_order_placed(client, bus):
    response = client.post("/orders", json=order_body(),
                           headers={"Idempotency-Key": "key-00000001", "X-Correlation-ID": "test-corr-1"})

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
    first = client.post("/orders", json=order_body(), headers={"Idempotency-Key": "key-00000002"})
    second = client.post("/orders", json=order_body(), headers={"Idempotency-Key": "key-00000002"})

    assert first.status_code == 201
    assert second.status_code == 200
    assert second.json()["order_id"] == first.json()["order_id"]
    assert len(bus.published) == 1


def test_invalid_quantity_returns_422(client, bus):
    response = client.post("/orders", json=order_body(quantity=0), headers={"Idempotency-Key": "key-00000003"})
    assert response.status_code == 422
    assert bus.published == []


def test_missing_idempotency_key_returns_422(client):
    assert client.post("/orders", json=order_body()).status_code == 422


def payment_event(order_id: str, event_type: str, event_id: str) -> dict:
    return {"event_id": event_id, "event_type": event_type, "version": 1,
            "occurred_at": "2026-11-20T10:00:00+00:00", "correlation_id": "test-corr",
            "data": {"order_id": order_id, "reason": "card declined"}}


def test_payment_authorised_confirms_order(client, bus):
    order_id = client.post("/orders", json=order_body(), headers={"Idempotency-Key": "key-00000004"}).json()["order_id"]
    handler = bus.handlers["payment.authorised"]

    client.portal.call(handler, "payment.authorised",
                       payment_event(order_id, "PaymentAuthorised", "11111111-0000-0000-0000-000000000001"))

    assert client.get(f"/orders/{order_id}").json()["status"] == "CONFIRMED"
    assert bus.published[-1][0] == "order.confirmed"


def test_payment_failed_cancels_order_as_compensation(client, bus):
    order_id = client.post("/orders", json=order_body(), headers={"Idempotency-Key": "key-00000005"}).json()["order_id"]
    handler = bus.handlers["payment.failed"]

    client.portal.call(handler, "payment.failed",
                       payment_event(order_id, "PaymentFailed", "11111111-0000-0000-0000-000000000002"))

    assert client.get(f"/orders/{order_id}").json()["status"] == "CANCELLED"
    assert bus.published[-1][0] == "order.cancelled"


def test_redelivered_payment_event_is_processed_once(client, bus):
    order_id = client.post("/orders", json=order_body(), headers={"Idempotency-Key": "key-00000006"}).json()["order_id"]
    handler = bus.handlers["payment.authorised"]
    event = payment_event(order_id, "PaymentAuthorised", "11111111-0000-0000-0000-000000000003")

    client.portal.call(handler, "payment.authorised", event)
    client.portal.call(handler, "payment.authorised", event)

    confirmed = [rk for rk, _ in bus.published if rk == "order.confirmed"]
    assert len(confirmed) == 1


def test_health_endpoints(client):
    assert client.get("/health/live").status_code == 200
    assert client.get("/health/ready").json() == {"database": True, "broker": True}
