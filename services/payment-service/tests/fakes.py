class FakeBus:
    """Stands in for RabbitMQ in component tests: records what would be published."""

    def __init__(self):
        self.published: list[tuple[str, dict]] = []
        self.handlers: dict = {}

    async def connect(self):
        pass

    async def close(self):
        pass

    def is_ready(self) -> bool:
        return True

    async def publish(self, routing_key: str, event: dict) -> None:
        self.published.append((routing_key, event))

    async def subscribe(self, queue_name, routing_keys, handler):
        for key in routing_keys:
            self.handlers[key] = handler
