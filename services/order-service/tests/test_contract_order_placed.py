"""Contract test (provider side): the OrderPlaced event we publish must match the shared schema
that the Payment and Notification teams code against."""
import json
from pathlib import Path

from jsonschema import Draft202012Validator

from tests.conftest import order_body

CONTRACTS = Path(__file__).resolve().parents[3] / "contracts"


def test_published_order_placed_event_matches_contract(client, bus):
    schema = json.loads((CONTRACTS / "order-placed.v1.schema.json").read_text())
    client.post("/orders", json=order_body(), headers={"Idempotency-Key": "contract-0001"})

    _, event = bus.published[0]
    errors = list(Draft202012Validator(schema).iter_errors(event))
    assert errors == [], [e.message for e in errors]
