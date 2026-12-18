import logging
import math

from redis.exceptions import RedisError

from app.core.errors import GatewayError

log = logging.getLogger(__name__)

# Token bucket, run atomically inside Redis. It uses Redis's own clock, so servers
# with different clocks still agree. Returns {allowed (0 or 1), retry_after_ms}.
TOKEN_BUCKET = """
local t = redis.call('TIME')
local now = tonumber(t[1]) + tonumber(t[2]) / 1000000
local capacity = tonumber(ARGV[1])
local refill = tonumber(ARGV[2])
local cost = tonumber(ARGV[3])
local data = redis.call('HMGET', KEYS[1], 'tokens', 'ts')
local tokens = tonumber(data[1])
local ts = tonumber(data[2])
if tokens == nil then
  tokens = capacity
  ts = now
end
tokens = math.min(capacity, tokens + (now - ts) * refill)
local allowed = 0
local retry_ms = 0
if tokens >= cost then
  tokens = tokens - cost
  allowed = 1
else
  retry_ms = math.ceil((cost - tokens) / refill * 1000)
end
redis.call('HSET', KEYS[1], 'tokens', tokens, 'ts', now)
redis.call('PEXPIRE', KEYS[1], math.ceil(capacity / refill * 1000) + 1000)
return {allowed, retry_ms}
"""


class RateLimiter:
    def __init__(self, client, per_minute: int):
        self.capacity = per_minute
        self.refill = per_minute / 60  # tokens per second
        self.script = client.register_script(TOKEN_BUCKET) if client is not None else None

    async def check(self, key_id: int | None) -> None:
        if self.script is None or key_id is None:
            return
        try:
            allowed, retry_ms = await self.script(
                keys=[f"rl:{key_id}"], args=[self.capacity, self.refill, 1])
        except RedisError:
            # Explicit policy: if Redis is down, let requests through
            log.warning("rate limiter unavailable, allowing request")
            return
        if not allowed:
            seconds = max(1, math.ceil(retry_ms / 1000))
            raise GatewayError("rate_limited", "too many requests", 429,
                               {"Retry-After": str(seconds)})
