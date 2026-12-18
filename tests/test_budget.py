import asyncio
from decimal import Decimal
from types import SimpleNamespace as NS

import pytest
from redis.exceptions import RedisError

from app.core.budget import BudgetGuard
from app.core.errors import GatewayError


class FakeScript:
    def __init__(self, result=None, error=None):
        self.result, self.error, self.calls = result, error, []

    async def __call__(self, keys, args):
        self.calls.append((keys, args))
        if self.error:
            raise self.error
        return self.result


class FakeRedis:
    def __init__(self, script, has_key=False):
        self.script, self.has_key, self.sets, self.incrs = script, has_key, [], []

    def register_script(self, lua):
        return self.script

    async def exists(self, key):
        return self.has_key

    async def set(self, key, value, nx=False, ex=None):
        self.sets.append((key, value))

    async def incrby(self, key, delta):
        self.incrs.append((key, delta))


PRINCIPAL = NS(user_id=7, budget_usd=None)


def guard(script, has_key=False, seed_value=250000):
    seeds = []

    async def seed(user_id):
        seeds.append(user_id)
        return seed_value

    redis = FakeRedis(script, has_key)
    return BudgetGuard(redis, seed, 5.0), redis, seeds


def reserve(g, principal=PRINCIPAL, amount=0.01):
    return asyncio.run(g.reserve(principal, amount))


def test_reserve_seeds_missing_counter_from_history():
    g, redis, seeds = guard(FakeScript([1, 10000]))
    res = reserve(g)
    assert res.micro == 10000 and seeds == [7]
    assert redis.sets[0][1] == 250000 and redis.sets[0][0].startswith("spend:7:")


def test_existing_counter_is_not_reseeded():
    g, _, seeds = guard(FakeScript([1, 10000]), has_key=True)
    reserve(g)
    assert seeds == []


def test_over_budget_is_402():
    g, _, _ = guard(FakeScript([0, 5000000]))
    with pytest.raises(GatewayError) as e:
        reserve(g)
    assert e.value.status == 402


def test_user_budget_overrides_default():
    script = FakeScript([1, 0])
    g, _, _ = guard(script)
    reserve(g, NS(user_id=7, budget_usd=Decimal("2")))
    assert script.calls[0][1][0] == 2_000_000
    reserve(g)
    assert script.calls[1][1][0] == 5_000_000


def test_redis_down_fails_open():
    g, _, _ = guard(FakeScript(error=RedisError("down")))
    assert reserve(g) is None


def test_unreadable_history_fails_open():
    script = FakeScript([1, 0])
    g, _, _ = guard(script, seed_value=None)
    assert reserve(g) is None and script.calls == []


def test_no_user_means_no_budget():
    g, _, _ = guard(FakeScript([0, 0]))
    assert reserve(g, principal=None) is None


def test_settle_replaces_reservation_with_real_cost():
    g, redis, _ = guard(FakeScript([1, 0]))

    async def go():
        res = await g.reserve(PRINCIPAL, 0.01)
        g.settle(res, 0.004)
        await asyncio.gather(*g.tasks)
    asyncio.run(go())
    assert redis.incrs[0][1] == 4000 - 10000


def test_release_gives_everything_back():
    g, redis, _ = guard(FakeScript([1, 0]))

    async def go():
        res = await g.reserve(PRINCIPAL, 0.01)
        g.release(res)
        await asyncio.gather(*g.tasks)
    asyncio.run(go())
    assert redis.incrs[0][1] == -10000
