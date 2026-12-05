"""Thin wrapper around RabbitMQ (aio-pika).

- Events go to one durable topic exchange, maltashop.events.
- Messages are persistent and the channel uses publisher confirms, so publish()
  only returns once RabbitMQ has stored the message.
- Consumers ack after the handler succeeds. If the handler raises, the message is
  rejected without requeue and RabbitMQ moves it to the queue's dead-letter queue.
"""
import asyncio
import json
import logging
import uuid
from datetime import datetime, timezone

import aio_pika

from .logging_setup import correlation_id

log = logging.getLogger("messaging")


def make_event(event_type: str, data: dict, version: int = 1) -> dict:
    return {
        "event_id": str(uuid.uuid4()),
        "event_type": event_type,
        "version": version,
        "occurred_at": datetime.now(timezone.utc).isoformat(),
        "correlation_id": correlation_id.get(),
        "data": data,
    }


class EventBus:
    def __init__(self, url: str, exchange_name: str):
        self.url = url
        self.exchange_name = exchange_name
        self.connection = None
        self.channel = None
        self.exchange = None
        self.dead_letters = None

    async def connect(self, attempts: int = 20, delay: float = 3.0) -> None:
        for attempt in range(1, attempts + 1):
            try:
                self.connection = await aio_pika.connect_robust(self.url)
                break
            except (aio_pika.exceptions.AMQPConnectionError, OSError):
                log.warning(f"broker not reachable, retry {attempt}/{attempts}")
                await asyncio.sleep(delay)
        else:
            raise RuntimeError("could not connect to RabbitMQ")

        self.channel = await self.connection.channel(publisher_confirms=True)
        await self.channel.set_qos(prefetch_count=10)
        self.exchange = await self.channel.declare_exchange(
            self.exchange_name, aio_pika.ExchangeType.TOPIC, durable=True
        )
        self.dead_letters = await self.channel.declare_exchange(
            f"{self.exchange_name}.dlx", aio_pika.ExchangeType.DIRECT, durable=True
        )

    def is_ready(self) -> bool:
        return self.connection is not None and not self.connection.is_closed

    async def close(self) -> None:
        if self.connection:
            await self.connection.close()

    async def publish(self, routing_key: str, event: dict) -> None:
        message = aio_pika.Message(
            body=json.dumps(event).encode(),
            content_type="application/json",
            delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
            message_id=event["event_id"],
            correlation_id=event["correlation_id"],
            type=event["event_type"],
        )
        await self.exchange.publish(message, routing_key=routing_key)

    async def subscribe(self, queue_name: str, routing_keys: list[str], handler) -> None:
        # Each queue gets its own dead-letter queue, e.g. order.payment-results.dlq
        dlq = await self.channel.declare_queue(f"{queue_name}.dlq", durable=True)
        await dlq.bind(self.dead_letters, routing_key=queue_name)
        queue = await self.channel.declare_queue(
            queue_name,
            durable=True,
            arguments={
                "x-dead-letter-exchange": self.dead_letters.name,
                "x-dead-letter-routing-key": queue_name,
            },
        )
        for key in routing_keys:
            await queue.bind(self.exchange, routing_key=key)

        async def on_message(message: aio_pika.abc.AbstractIncomingMessage) -> None:
            async with message.process(requeue=False):
                event = json.loads(message.body)
                token = correlation_id.set(message.correlation_id or event.get("correlation_id", "-"))
                try:
                    await handler(message.routing_key, event)
                except Exception:
                    log.exception("handler failed, message sent to dead-letter queue",
                                  extra={"event_type": event.get("event_type"),
                                         "event_id": event.get("event_id")})
                    raise
                finally:
                    correlation_id.reset(token)

        await queue.consume(on_message)
