import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    service_name: str = os.getenv("SERVICE_NAME", "notification-service")
    # This service owns its own store; nothing else reads it
    database_url: str = os.getenv("DATABASE_URL", "sqlite+aiosqlite:////data/notifications.db")
    rabbitmq_url: str = os.getenv("RABBITMQ_URL", "amqp://guest:guest@localhost:5672/")
    exchange_name: str = os.getenv("EVENT_EXCHANGE", "maltashop.events")
    log_level: str = os.getenv("LOG_LEVEL", "INFO")
