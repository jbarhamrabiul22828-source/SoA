import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    service_name: str = os.getenv("SERVICE_NAME", "payment-service")
    database_url: str = os.getenv("DATABASE_URL", "sqlite+aiosqlite:////data/payments.db")
    rabbitmq_url: str = os.getenv("RABBITMQ_URL", "amqp://guest:guest@localhost:5672/")
    exchange_name: str = os.getenv("EVENT_EXCHANGE", "maltashop.events")
    log_level: str = os.getenv("LOG_LEVEL", "INFO")
    # Demo rule for the fake provider, so the compensation path can be shown
    decline_above_cents: int = int(os.getenv("PAYMENT_DECLINE_ABOVE_CENTS", "200000"))
