"""All configuration comes from environment variables (12-factor, factor III)."""
import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    service_name: str = os.getenv("SERVICE_NAME", "order-service")
    database_url: str = os.getenv(
        "DATABASE_URL", "postgresql+asyncpg://orders:orders@localhost:5432/orders"
    )
    rabbitmq_url: str = os.getenv("RABBITMQ_URL", "amqp://guest:guest@localhost:5672/")
    exchange_name: str = os.getenv("EVENT_EXCHANGE", "maltashop.events")
    log_level: str = os.getenv("LOG_LEVEL", "INFO")
