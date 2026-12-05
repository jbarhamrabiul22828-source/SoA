# Event contracts

The order team owns `order-placed.v1.schema.json`. Consumers (payment and notification) agreed this shape.

- Provider check: `services/order-service/tests/test_contract_order_placed.py` proves the event the Order service really publishes matches the schema.
- Consumer check: `services/notification-service/tests/test_contract_order_placed.py` proves the Notification service can read the example message.

Changing the schema in a breaking way means publishing `order.placed.v2` alongside v1 until every consumer has moved.
