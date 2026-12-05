import copy
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool

from app.config import Settings
from app.main import create_app
from tests.fakes import FakeBus

CONTRACTS = Path(__file__).resolve().parents[3] / "contracts"


@pytest.fixture
def setup():
    bus = FakeBus()
    settings = Settings(database_url="sqlite+aiosqlite://", log_level="WARNING", decline_above_cents=200000)
    app = create_app(settings, bus=bus,
                     engine_kwargs={"poolclass": StaticPool, "connect_args": {"check_same_thread": False}})
    with TestClient(app) as client:
        yield client, app, bus


def example_event(total_cents: int | None = None) -> dict:
    event = json.loads((CONTRACTS / "examples" / "order-placed.v1.json").read_text())
    if total_cents is not None:
        event = copy.deepcopy(event)
        event["data"]["total_cents"] = total_cents
    return event


def test_small_order_is_authorised(setup):
    client, app, bus = setup
    client.portal.call(app.state.handle_order_placed, "order.placed", example_event())
    assert bus.published[-1][0] == "payment.authorised"


def test_large_order_is_declined(setup):
    client, app, bus = setup
    client.portal.call(app.state.handle_order_placed, "order.placed", example_event(total_cents=349900))
    assert bus.published[-1][0] == "payment.failed"


def test_redelivered_order_is_not_charged_twice(setup):
    client, app, bus = setup
    event = example_event()
    client.portal.call(app.state.handle_order_placed, "order.placed", event)
    client.portal.call(app.state.handle_order_placed, "order.placed", event)
    assert len(bus.published) == 1


def test_invalid_amount_is_rejected_without_charging(setup):
    client, app, bus = setup
    with pytest.raises(ValueError):
        client.portal.call(app.state.handle_order_placed, "order.placed", example_event(total_cents=-5))
    assert bus.published == []
