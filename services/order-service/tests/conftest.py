import pytest
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool

from app.config import Settings
from app.main import create_app
from tests.fakes import FakeBus


@pytest.fixture
def bus():
    return FakeBus()


@pytest.fixture
def client(bus):
    # In-memory SQLite instead of PostgreSQL, and a fake bus instead of RabbitMQ
    settings = Settings(database_url="sqlite+aiosqlite://", log_level="WARNING")
    app = create_app(settings, bus=bus,
                     engine_kwargs={"poolclass": StaticPool, "connect_args": {"check_same_thread": False}})
    with TestClient(app) as test_client:
        yield test_client


def order_body(price_cents: int = 1999, quantity: int = 2) -> dict:
    return {
        "customer_id": "cust-1042",
        "customer_email": "maria.borg@example.com",
        "items": [
            {"sku": "KETTLE-2200", "quantity": quantity, "unit_price_cents": price_cents},
            {"sku": "USB-C-CABLE", "quantity": 1, "unit_price_cents": 899},
        ],
    }
