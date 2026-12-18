import asyncio

import pytest
from redis.exceptions import RedisError

from app.core.errors import GatewayError
from app.core.ratelimit import RateLimiter


class FakeScript:
    def __init__(self, result=None, error=None):
        self.result, self.error = result, error

    async def __call__(self, keys, args):
        if self.error:
            raise self.error
        return self.result


class FakeClient:
    def __init__(self, script):
        self.script = script

    def register_script(self, lua):
        return self.script


def check(script, key_id=1):
    asyncio.run(RateLimiter(FakeClient(script), 60).check(key_id))


def test_allowed():
    check(FakeScript([1, 0]))


def test_denied_sets_retry_after():
    with pytest.raises(GatewayError) as e:
        check(FakeScript([0, 2100]))
    assert e.value.status == 429 and e.value.headers == {"Retry-After": "3"}


def test_redis_down_fails_open():
    check(FakeScript(error=RedisError("down")))


def test_disabled_without_client_or_key():
    asyncio.run(RateLimiter(None, 60).check(1))
    check(FakeScript([0, 5000]), key_id=None)
