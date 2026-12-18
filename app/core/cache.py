import hashlib
import json
import logging

from redis.exceptions import RedisError

from app.schemas.chat import ChatRequest

log = logging.getLogger(__name__)
FIELDS = {"text", "finish_reason", "input_tokens", "output_tokens", "model", "provider"}


class ResponseCache:
    """Exact-match cache. Only non-streaming requests with temperature 0 are stored,
    and every entry belongs to one user, so users never see each other's answers."""

    def __init__(self, client, ttl: int):
        self.client, self.ttl = client, ttl

    def cacheable(self, req: ChatRequest) -> bool:
        return self.client is not None and not req.stream and req.temperature == 0

    @staticmethod
    def key(user_id, req: ChatRequest) -> str:
        canonical = json.dumps(
            {"model": req.model, "temperature": req.temperature, "max_tokens": req.max_tokens,
             "messages": [[m.role, m.content] for m in req.messages]},
            sort_keys=True, separators=(",", ":"))
        return f"cache:{user_id}:{hashlib.sha256(canonical.encode()).hexdigest()}"

    async def get(self, user_id, req: ChatRequest) -> dict | None:
        try:
            raw = await self.client.get(self.key(user_id, req))
            value = json.loads(raw) if raw else None
        except (RedisError, ValueError):
            return None
        return value if isinstance(value, dict) and FIELDS <= value.keys() else None

    async def set(self, user_id, req: ChatRequest, value: dict) -> None:
        try:
            await self.client.set(self.key(user_id, req), json.dumps(value), ex=self.ttl)
        except RedisError:
            log.warning("could not write to the response cache")
