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


CUSTOMER = "cust-1042"


def order_body(quantity: int = 2) -> dict:
    return {
        "customer_email": "maria.borg@example.com",
        "items": [
            {"sku": "KETTLE-2200", "quantity": quantity},
            {"sku": "USB-C-CABLE", "quantity": 1},
        ],
    }


def headers(key: str, customer: str = CUSTOMER, **extra) -> dict:
    return {"Idempotency-Key": key, "X-Customer-ID": customer, **extra}
