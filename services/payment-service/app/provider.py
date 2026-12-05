"""Stand-in for the external card payment provider. MaltaShop never sees card numbers;
in production this would call the provider's API with a token from its hosted checkout."""
import asyncio
import uuid


class FakePaymentProvider:
    def __init__(self, decline_above_cents: int):
        self.decline_above_cents = decline_above_cents

    async def authorise(self, idempotency_key: str, amount_cents: int) -> tuple[bool, str]:
        """Real providers accept an idempotency key, so a retried call never charges twice."""
        await asyncio.sleep(0.2)  # network call to the provider
        if amount_cents > self.decline_above_cents:
            return False, "card declined by provider"
        return True, f"psp_{uuid.uuid4().hex[:12]}"
