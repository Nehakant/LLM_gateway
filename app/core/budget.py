import asyncio
import logging
from dataclasses import dataclass
from datetime import datetime, timezone

from redis.exceptions import RedisError

from app.core.errors import GatewayError

log = logging.getLogger(__name__)
MICRO = 1_000_000          # money is counted in millionths of a dollar (whole numbers)
KEY_TTL = 40 * 24 * 3600   # a month's counter expires well after the month ends

# Atomically: refuse if spent + amount would pass the limit, otherwise add the amount.
RESERVE = """
local spent = tonumber(redis.call('GET', KEYS[1]) or '0')
if spent + tonumber(ARGV[2]) > tonumber(ARGV[1]) then
  return {0, spent}
end
redis.call('INCRBY', KEYS[1], ARGV[2])
redis.call('EXPIRE', KEYS[1], ARGV[3])
return {1, spent + tonumber(ARGV[2])}
"""


@dataclass
class Reservation:
    key: str
    micro: int


class BudgetGuard:
    """Reserve the worst-case cost before a request, then settle to the real cost."""

    def __init__(self, client, seed, default_limit_usd: float):
        self.client, self.seed, self.default_limit = client, seed, default_limit_usd
        self.script = client.register_script(RESERVE) if client is not None else None
        self.tasks: set[asyncio.Task] = set()

    @staticmethod
    def _key(user_id: int) -> str:
        return f"spend:{user_id}:{datetime.now(timezone.utc):%Y%m}"

    async def reserve(self, principal, amount_usd: float) -> Reservation | None:
        if self.script is None or principal is None:
            return None
        limit = principal.budget_usd if principal.budget_usd is not None else self.default_limit
        key = self._key(principal.user_id)
        micro = int(round(amount_usd * MICRO))
        try:
            if not await self.client.exists(key):
                # Redis is a cache of PostgreSQL: rebuild this month's total from history
                spent = await self.seed(principal.user_id) if self.seed else 0
                if spent is None:
                    log.warning("budget check unavailable, allowing request")
                    return None
                await self.client.set(key, spent, nx=True, ex=KEY_TTL)
            allowed, _ = await self.script(
                keys=[key], args=[int(round(float(limit) * MICRO)), micro, KEY_TTL])
        except (RedisError, OSError):
            # Explicit policy: availability over strict limits; PostgreSQL still has the history
            log.warning("budget check unavailable, allowing request")
            return None
        if not allowed:
            raise GatewayError("budget_exceeded", "monthly budget exhausted", 402)
        return Reservation(key, micro)

    def settle(self, reservation: Reservation | None, actual_usd: float) -> None:
        """Replace the reserved amount with the real cost (runs in the background)."""
        if reservation is not None:
            self._spawn(self._adjust(reservation.key, int(round(actual_usd * MICRO)) - reservation.micro))

    def release(self, reservation: Reservation | None) -> None:
        """Give back the whole reservation, for requests that failed."""
        if reservation is not None:
            self._spawn(self._adjust(reservation.key, -reservation.micro))

    async def _adjust(self, key: str, delta: int) -> None:
        if delta == 0:
            return
        try:
            await self.client.incrby(key, delta)
        except (RedisError, OSError):
            log.warning("could not adjust budget counter")

    def _spawn(self, coro) -> None:
        task = asyncio.create_task(coro)
        self.tasks.add(task)  # keeps the task alive until it finishes
        task.add_done_callback(self.tasks.discard)
