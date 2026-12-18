import asyncio

from redis.exceptions import RedisError

from app.core.cache import ResponseCache
from app.schemas.chat import ChatRequest


class FakeRedis:
    def __init__(self, error=None):
        self.store, self.error = {}, error

    async def get(self, key):
        if self.error:
            raise self.error
        return self.store.get(key)

    async def set(self, key, value, ex=None):
        self.store[key] = value


def req(**kw):
    kw.setdefault("temperature", 0)
    return ChatRequest(model="x/m", messages=[{"role": "user", "content": "hi"}], **kw)


VALUE = {"text": "a", "finish_reason": "stop", "input_tokens": 1, "output_tokens": 1,
         "model": "x/m", "provider": "x"}


def test_only_deterministic_non_streaming_requests_are_cacheable():
    cache = ResponseCache(FakeRedis(), 60)
    assert cache.cacheable(req())
    assert not cache.cacheable(req(temperature=0.7))
    assert not cache.cacheable(req(temperature=None))
    assert not cache.cacheable(req(stream=True))
    assert not ResponseCache(None, 60).cacheable(req())


def test_keys_are_private_to_each_user():
    assert ResponseCache.key(1, req()) != ResponseCache.key(2, req())
    assert ResponseCache.key(1, req()) == ResponseCache.key(1, req())


def test_keys_change_with_every_parameter():
    assert ResponseCache.key(1, req()) != ResponseCache.key(1, req(max_tokens=5))
    other = ChatRequest(model="x/m", temperature=0,
                        messages=[{"role": "user", "content": "bye"}])
    assert ResponseCache.key(1, req()) != ResponseCache.key(1, other)


def test_round_trip_and_per_user_isolation():
    cache = ResponseCache(FakeRedis(), 60)

    async def go():
        assert await cache.get(1, req()) is None
        await cache.set(1, req(), VALUE)
        assert await cache.get(1, req()) == VALUE
        assert await cache.get(2, req()) is None
    asyncio.run(go())


def test_redis_error_is_a_miss():
    cache = ResponseCache(FakeRedis(error=RedisError("down")), 60)
    assert asyncio.run(cache.get(1, req())) is None


def test_damaged_entry_is_a_miss():
    redis = FakeRedis()
    cache = ResponseCache(redis, 60)
    redis.store[ResponseCache.key(1, req())] = '{"text": "a"}'
    assert asyncio.run(cache.get(1, req())) is None
