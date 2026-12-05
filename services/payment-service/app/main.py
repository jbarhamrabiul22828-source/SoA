"""Payment service: takes OrderPlaced, asks the provider to authorise, and reports the result.

Emits:  payment.authorised, payment.failed
Reacts: order.placed
No card data is stored here: the external provider holds it (keeps MaltaShop out of most PCI DSS scope).
"""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Response
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from .config import Settings
from .logging_setup import setup_logging
from .messaging import EventBus, make_event
from .models import Base, Payment
from .provider import FakePaymentProvider

log = logging.getLogger("payment")

# Sanity limit: anything above EUR 50,000 is treated as a corrupted message
MAX_AMOUNT_CENTS = 5_000_000


def create_app(settings: Settings | None = None, bus=None, engine_kwargs: dict | None = None) -> FastAPI:
    settings = settings or Settings()
    setup_logging(settings.service_name, settings.log_level)
    engine = create_async_engine(settings.database_url, **(engine_kwargs or {}))
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    bus = bus or EventBus(settings.rabbitmq_url, settings.exchange_name)
    provider = FakePaymentProvider(settings.decline_above_cents)

    async def handle_order_placed(routing_key: str, event: dict) -> None:
        data = event["data"]
        order_id, amount = data["order_id"], data["total_cents"]
        if not isinstance(amount, int) or not 0 < amount <= MAX_AMOUNT_CENTS:
            raise ValueError(f"invalid amount {amount!r}")  # dead-lettered, never charged
        log.info("OrderPlaced received, authorising payment",
                 extra={"order_id": order_id, "event_type": "OrderPlaced", "event_id": event["event_id"]})

        # Step 1: reserve. order_id is the primary key, so only one copy of a redelivered
        # message can insert the PENDING row. The others stop here, before any charge.
        async with sessions() as session:
            session.add(Payment(order_id=order_id, amount_cents=amount, status="PENDING"))
            try:
                await session.commit()
            except IntegrityError:
                log.info("payment already handled for this order, skipping", extra={"order_id": order_id})
                return

        # Step 2: charge. order_id doubles as the provider's idempotency key.
        ok, detail = await provider.authorise(order_id, amount)

        # Step 3: record the outcome and tell the Order service
        async with sessions() as session, session.begin():
            payment = await session.get(Payment, order_id)
            payment.status = "AUTHORISED" if ok else "FAILED"
            payment.provider_reference = detail if ok else None

        if ok:
            result = make_event("PaymentAuthorised", {"order_id": order_id, "amount_cents": amount,
                                                      "provider_reference": detail})
            await bus.publish("payment.authorised", result)
        else:
            result = make_event("PaymentFailed", {"order_id": order_id, "reason": detail})
            await bus.publish("payment.failed", result)
        log.info(f"{result['event_type']} published",
                 extra={"order_id": order_id, "event_type": result["event_type"], "event_id": result["event_id"]})

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        await bus.connect()
        await bus.subscribe("payment.order-placed", ["order.placed"], handle_order_placed)
        log.info("payment-service started")
        yield
        await bus.close()
        await engine.dispose()

    app = FastAPI(title="MaltaShop Payment Service", lifespan=lifespan)
    app.state.handle_order_placed = handle_order_placed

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
