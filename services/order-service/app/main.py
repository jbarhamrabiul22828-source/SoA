"""Order service: owns orders and starts the place-order saga.

REST:   POST /orders, GET /orders/{id}, GET /health/live, GET /health/ready
Emits:  order.placed, order.confirmed, order.cancelled
Reacts: payment.authorised, payment.failed
"""
import logging
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Header, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from .catalogue import price_of
from .config import Settings
from .domain import (
    CANCELLED,
    CONFIRMED,
    PENDING_PAYMENT,
    Line,
    OrderError,
    calculate_total_cents,
    can_move,
    validate_lines,
)
from .logging_setup import correlation_id, setup_logging
from .messaging import EventBus, make_event
from .models import Base, Order, ProcessedEvent

log = logging.getLogger("order")


class LineIn(BaseModel):
    sku: str = Field(min_length=1, max_length=40)
    quantity: int


class OrderIn(BaseModel):
    customer_email: str = Field(min_length=3, max_length=255)
    items: list[LineIn]


# The API gateway validates the customer's token and passes the verified ID in this header.
# The service never takes the customer ID from the request body.
CUSTOMER_HEADER = "X-Customer-ID"
PAYMENT_RESULTS = {"payment.authorised": ("PaymentAuthorised", CONFIRMED),
                   "payment.failed": ("PaymentFailed", CANCELLED)}


def to_dict(order: Order) -> dict:
    return {
        "order_id": order.id,
        "customer_id": order.customer_id,
        "status": order.status,
        "items": order.items,
        "total_cents": order.total_cents,
        "currency": order.currency,
    }


def repeated_request(existing: Order, customer_id: str, response: Response) -> dict:
    """A retry with a known Idempotency-Key gets the original order back, not a new one."""
    if existing.customer_id != customer_id:
        raise HTTPException(status_code=409, detail="Idempotency-Key already used")
    response.status_code = 200
    log.info("repeated request, returning existing order", extra={"order_id": existing.id})
    return to_dict(existing)


def create_app(settings: Settings | None = None, bus=None, engine_kwargs: dict | None = None,
               start_consumers: bool = True) -> FastAPI:
    settings = settings or Settings()
    setup_logging(settings.service_name, settings.log_level)
    engine = create_async_engine(settings.database_url, **(engine_kwargs or {}))
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    bus = bus or EventBus(settings.rabbitmq_url, settings.exchange_name)

    async def handle_payment_result(routing_key: str, event: dict) -> None:
        """Second half of the saga: confirm the order, or cancel it (compensating action)."""
        expected_type, new_status = PAYMENT_RESULTS[routing_key]
        if event.get("event_type") != expected_type:
            # Reject (goes to the dead-letter queue) rather than guess what the event means
            raise ValueError(f"{routing_key} carried unexpected event type {event.get('event_type')}")
        order_id = event["data"]["order_id"]
        async with sessions() as session, session.begin():
            # Idempotent consumer: the event ID is stored in the same transaction as the change
            if await session.get(ProcessedEvent, event["event_id"]):
                log.info("duplicate event ignored", extra={"event_id": event["event_id"]})
                return
            session.add(ProcessedEvent(event_id=event["event_id"]))

            order = await session.get(Order, order_id, with_for_update=True)
            if order is None:
                log.warning("payment result for unknown order", extra={"order_id": order_id})
                return
            if not can_move(order.status, new_status):
                log.warning(f"order already {order.status}, ignoring {event['event_type']}",
                            extra={"order_id": order_id})
                return
            order.status = new_status

        if new_status == CONFIRMED:
            follow_up = make_event("OrderConfirmed", {
                "order_id": order.id, "customer_email": order.customer_email,
                "total_cents": order.total_cents, "currency": order.currency})
            await bus.publish("order.confirmed", follow_up)
        else:
            follow_up = make_event("OrderCancelled", {
                "order_id": order.id, "customer_email": order.customer_email,
                "reason": event["data"].get("reason", "payment failed")})
            await bus.publish("order.cancelled", follow_up)
        log.info(f"order {new_status.lower()}, {follow_up['event_type']} published",
                 extra={"order_id": order.id, "status": new_status, "event_type": follow_up["event_type"]})

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        await bus.connect()
        if start_consumers:
            await bus.subscribe("order.payment-results",
                                ["payment.authorised", "payment.failed"], handle_payment_result)
        log.info("order-service started")
        yield
        await bus.close()
        await engine.dispose()

    app = FastAPI(title="MaltaShop Order Service", lifespan=lifespan)
    app.state.bus = bus
    app.state.handle_payment_result = handle_payment_result

    @app.middleware("http")
    async def correlation_middleware(request: Request, call_next):
        # Reuse the caller's correlation ID (set by the API gateway) or start a new one
        cid = request.headers.get("X-Correlation-ID") or str(uuid.uuid4())
        token = correlation_id.set(cid)
        started = time.perf_counter()
        try:
            response = await call_next(request)
            response.headers["X-Correlation-ID"] = cid
            if not request.url.path.startswith("/health"):
                log.info("request handled", extra={
                    "http_method": request.method, "path": request.url.path,
                    "status_code": response.status_code,
                    "duration_ms": round((time.perf_counter() - started) * 1000, 1)})
            return response
        finally:
            correlation_id.reset(token)

    @app.post("/orders", status_code=201)
    async def place_order(body: OrderIn, response: Response,
                          idempotency_key: str = Header(alias="Idempotency-Key", min_length=8, max_length=64),
                          customer_id: str = Header(alias=CUSTOMER_HEADER, min_length=1, max_length=64)):
        unknown = [item.sku for item in body.items if price_of(item.sku) is None]
        if unknown:
            raise HTTPException(status_code=422, detail=f"unknown product: {', '.join(unknown)}")
        lines = [Line(item.sku, item.quantity, price_of(item.sku)) for item in body.items]
        try:
            validate_lines(lines)
        except OrderError as err:
            raise HTTPException(status_code=422, detail=str(err))

        async with sessions() as session:
            existing = await session.scalar(select(Order).where(Order.idempotency_key == idempotency_key))
            if existing:
                return repeated_request(existing, customer_id, response)

            order = Order(
                idempotency_key=idempotency_key,
                customer_id=customer_id,
                customer_email=body.customer_email,
                items=[{"sku": ln.sku, "quantity": ln.quantity, "unit_price_cents": ln.unit_price_cents}
                       for ln in lines],
                total_cents=calculate_total_cents(lines),
                status=PENDING_PAYMENT,
            )
            session.add(order)
            try:
                await session.commit()
            except IntegrityError:
                # Two identical requests arrived at the same moment; the other one won
                await session.rollback()
                existing = await session.scalar(select(Order).where(Order.idempotency_key == idempotency_key))
                return repeated_request(existing, customer_id, response)

        event = make_event("OrderPlaced", {
            "order_id": order.id,
            "customer_id": order.customer_id,
            "customer_email": order.customer_email,
            "items": order.items,
            "total_cents": order.total_cents,
            "currency": order.currency,
        })
        await bus.publish("order.placed", event)
        log.info("order saved, OrderPlaced published", extra={
            "order_id": order.id, "status": order.status,
            "event_type": "OrderPlaced", "event_id": event["event_id"]})
        return to_dict(order)

    @app.get("/orders/{order_id}")
    async def get_order(order_id: str, customer_id: str = Header(alias=CUSTOMER_HEADER)):
        async with sessions() as session:
            order = await session.get(Order, order_id)
        # Same answer for "missing" and "not yours", so order IDs cannot be probed
        if order is None or order.customer_id != customer_id:
            raise HTTPException(status_code=404, detail="order not found")
        return to_dict(order)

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

