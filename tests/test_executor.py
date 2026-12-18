import asyncio
import time

import pytest

from app.core.errors import GatewayError
from app.core.executor import Executor
from app.core.registry import ModelInfo, ProviderRegistry
from app.core.router import Stats
from app.providers.base import BaseProvider
from app.schemas.chat import ChatRequest, Completion

REQ = ChatRequest(model="x/m", messages=[{"role": "user", "content": "hi"}])


class Scripted(BaseProvider):
    """Fails with the given statuses in order, then succeeds."""

    def __init__(self, name, statuses):
        self.name, self.statuses, self.calls = name, list(statuses), 0

    async def complete(self, model, req):
        self.calls += 1
        if self.statuses:
            raise GatewayError("provider_error", "boom", self.statuses.pop(0))
        return Completion(text="ok")

    async def stream(self, model, req):
        yield "ok"


def make(**scripts):
    models = [ModelInfo(id=f"{n}/m", capabilities={"chat", "streaming"}) for n in scripts]
    registry = ProviderRegistry(models)
    providers = {n: Scripted(n, s) for n, s in scripts.items()}
    for p in providers.values():
        registry.register(p)
    stats = Stats()
    return Executor(registry, stats, base_delay=0, max_delay=0), providers, stats


def run(executor, candidates):
    return asyncio.run(executor.run(REQ, candidates))


def test_retry_same_model_then_succeed():
    ex, p, _ = make(a=[502])
    out = run(ex, ["a/m"])
    assert out.completion.text == "ok" and p["a"].calls == 2 and out.attempts == 2


def test_fallback_after_retries():
    ex, p, _ = make(a=[502, 502], b=[])
    out = run(ex, ["a/m", "b/m"])
    assert out.chosen == "b/m" and p["a"].calls == 2


def test_rate_limit_falls_back_without_retry():
    ex, p, _ = make(a=[429], b=[])
    assert run(ex, ["a/m", "b/m"]).chosen == "b/m"
    assert p["a"].calls == 1


def test_bad_request_is_not_retried_or_fallen_back():
    ex, p, _ = make(a=[400], b=[])
    with pytest.raises(GatewayError) as e:
        run(ex, ["a/m", "b/m"])
    assert e.value.status == 400 and p["b"].calls == 0


def test_all_fail_raises_last_error():
    ex, _, _ = make(a=[502, 502], b=[504, 504])
    with pytest.raises(GatewayError) as e:
        run(ex, ["a/m", "b/m"])
    assert e.value.status == 504


def test_open_breaker_is_skipped():
    ex, p, stats = make(a=[], b=[])
    for _ in range(3):
        stats.failure("a/m", 502)
    assert run(ex, ["a/m", "b/m"]).chosen == "b/m" and p["a"].calls == 0


def test_half_open_allows_one_probe():
    s = Stats()
    for _ in range(3):
        s.failure("a", 502)
    s.blocked_until["a"] = time.monotonic() - 1  # cooldown over
    assert s.allow("a") is True
    assert s.allow("a") is False  # one probe at a time
    s.success("a", False, 0.1)
    assert s.allow("a") is True


def test_streaming_holds_then_releases_slot():
    ex, _, _ = make(a=[])
    ex.max_concurrent = 1
    req = ChatRequest(model="x/m", stream=True, messages=[{"role": "user", "content": "hi"}])
    out = asyncio.run(ex.run(req, ["a/m"]))
    assert out.first == "ok"
    out.release()
    out.release()