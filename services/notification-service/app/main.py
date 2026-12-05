"""Notification service: reacts to order events and sends (here: simulates) customer emails.

It is only a consumer. If it fails, orders and checkout keep working; messages wait in
RabbitMQ until it comes back. This is the fix for the March incident.
"""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Query, Response
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from .config import Settings
from .logging_setup import setup_logging
from .messaging import EventBus
from .models import Base, Notification
from .templates import build_notification, mask_email

log = logging.getLogger("notification")


def create_app(settings: Settings | None = None, bus=None, engine_kwargs: dict | None = None) -> FastAPI:
    settings = settings or Settings()
    setup_logging(settings.service_name, settings.log_level)
    engine = create_async_engine(settings.database_url, **(engine_kwargs or {}))
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    bus = bus or EventBus(settings.rabbitmq_url, settings.exchange_name)

    async def handle_order_event(routing_key: str, event: dict) -> None:
        note = build_notification(event)
        log.info(f"{event['event_type']} received from {routing_key}",
                 extra={"order_id": note["order_id"], "event_type": event["event_type"],
                        "event_id": event["event_id"]})
        async with sessions() as session:
            session.add(Notification(event_id=event["event_id"], **note))
            try:
                await session.commit()
            except IntegrityError:
                await session.rollback()
                log.info("duplicate event ignored", extra={"event_id": event["event_id"]})
                return
        # A real system would call an email provider here
        log.info(f"email sent to {mask_email(note['recipient'])} (simulated)",
                 extra={"order_id": note["order_id"], "event_type": event["event_type"]})

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        await bus.connect()
        await bus.subscribe("notification.order-events",
                            ["order.placed", "order.confirmed", "order.cancelled"], handle_order_event)
        log.info("notification-service started")
        yield
        await bus.close()
        await engine.dispose()

    app = FastAPI(title="MaltaShop Notification Service", lifespan=lifespan)
    app.state.handle_order_event = handle_order_event

    @app.get("/notifications")
    async def list_notifications(order_id: str = Query(min_length=8, max_length=36)):
        # Internal support endpoint: one order at a time, and the address is masked
        query = select(Notification).where(Notification.order_id == order_id).order_by(Notification.id)
        async with sessions() as session:
            rows = (await session.scalars(query)).all()
        return [{"order_id": n.order_id, "kind": n.kind, "recipient": mask_email(n.recipient),
                 "message": n.message, "created_at": n.created_at.isoformat()} for n in rows]

    @app.get("/health/live")
    async def live():
        return {"status": "ok"}

    @app.get("/health/ready")
    async def ready(response: Response):
        try:
            async with engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
            db_ok = True
        except Exception:
            db_ok = False
        broker_ok = bus.is_ready()
        if not (db_ok and broker_ok):
            response.status_code = 503
        return {"database": db_ok, "broker": broker_ok}

    return app
