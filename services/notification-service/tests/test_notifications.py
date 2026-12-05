import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator
from sqlalchemy.pool import StaticPool

from app.config import Settings
from app.main import create_app
from app.templates import build_notification, mask_email
from tests.fakes import FakeBus

CONTRACTS = Path(__file__).resolve().parents[3] / "contracts"


@pytest.fixture
def client():
    settings = Settings(database_url="sqlite+aiosqlite://", log_level="WARNING")
    app = create_app(settings, bus=FakeBus(),
                     engine_kwargs={"poolclass": StaticPool, "connect_args": {"check_same_thread": False}})
    with TestClient(app) as test_client:
        yield test_client, app


def test_contract_example_is_valid_and_readable_by_this_consumer():
    """Contract test (consumer side): the agreed example must pass the schema and our parser."""
    schema = json.loads((CONTRACTS / "order-placed.v1.schema.json").read_text())
    example = json.loads((CONTRACTS / "examples" / "order-placed.v1.json").read_text())
    Draft202012Validator(schema).validate(example)

    note = build_notification(example)
    assert note["recipient"] == "maria.borg@example.com"
    assert "EUR 48.97" in note["message"]


def test_order_placed_event_is_stored_once(client):
    test_client, app = client
    event = json.loads((CONTRACTS / "examples" / "order-placed.v1.json").read_text())

    test_client.portal.call(app.state.handle_order_event, "order.placed", event)
    test_client.portal.call(app.state.handle_order_event, "order.placed", event)  # redelivery

    rows = test_client.get("/notifications", params={"order_id": event["data"]["order_id"]}).json()
    assert len(rows) == 1
    assert rows[0]["kind"] == "OrderPlaced"
    assert rows[0]["recipient"] == "m****@example.com"


def test_listing_needs_an_order_id(client):
    test_client, _ = client
    assert test_client.get("/notifications").status_code == 422


def test_malformed_event_is_rejected():
    with pytest.raises(ValueError):
        build_notification({"event_type": "OrderPlaced", "data": {"order_id": "x"}})


def test_mask_email():
    assert mask_email("maria.borg@example.com") == "m****@example.com"
