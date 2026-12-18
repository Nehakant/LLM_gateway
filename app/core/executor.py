import asyncio
import random
import time
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass

from opentelemetry import trace

from app.core.errors import GatewayError
from app.core.registry import ProviderRegistry
from app.core.router import Stats
from app.schemas.chat import ChatRequest, Completion

RETRY_SAME = {502, 504}  # transient: worth retrying the same model
tracer = trace.get_tracer("ai-gateway")  # does nothing until tracing is set up


def _once(fn: Callable[[], None]) -> Callable[[], None]:
    done = False

    def run() -> None:
        nonlocal done
        if not done:
            done = True
            fn()
    return run


@dataclass
class Outcome:
    chosen: str
    provider: str
    attempts: int
    completion: Completion | None = None
    first: str | None = None
    chunks: AsyncIterator[str] | None = None
    release: Callable[[], None] = lambda: None  # streams must call this when finished


class Executor:
    """Calls providers with timeouts, retries, fallback, circuit breaker and concurrency limits."""

    def __init__(self, registry: ProviderRegistry, stats: Stats, max_attempts: int = 2,
                 base_delay: float = 0.2, max_delay: float = 2.0, deadline: float = 45.0,
                 max_concurrent: int = 20, queue_timeout: float = 1.0):
        self.registry, self.stats = registry, stats
        self.max_attempts, self.base_delay, self.max_delay = max_attempts, base_delay, max_delay
        self.deadline, self.max_concurrent, self.queue_timeout = deadline, max_concurrent, queue_timeout
        self._sems: dict[str, asyncio.Semaphore] = {}

    def _sem(self, provider: str) -> asyncio.Semaphore:
        return self._sems.setdefault(provider, asyncio.Semaphore(self.max_concurrent))

    async def run(self, req: ChatRequest, candidates: list[str]) -> Outcome:
        deadline = time.monotonic() + self.deadline
        attempts, last = 0, None
        for chosen in candidates:
            if time.monotonic() >= deadline:
                break
            provider, model = self.registry.resolve(chosen, req.stream)  # 400 if invalid
            sem = self._sem(provider.name)
            try:
                await asyncio.wait_for(sem.acquire(), self.queue_timeout)
            except asyncio.TimeoutError:
                last = GatewayError("overloaded", f"{provider.name} is busy", 503)
                continue  # too many requests in flight: try the next model
            if not self.stats.allow(chosen):  # circuit breaker is open
                sem.release()
                continue

            keep = False
            try:
                for attempt in range(self.max_attempts):
                    attempts += 1
                    started = time.monotonic()
                    try:
                        # One span per provider call (for streams: until the first piece arrives)
                        with tracer.start_as_current_span("provider.call") as span:
                            span.set_attribute("gateway.model", chosen)
                            span.set_attribute("gateway.attempt", attempts)
                            if req.stream:
                                chunks = provider.stream(model, req)
                                first = await anext(chunks, None)
                                out = Outcome(chosen, provider.name, attempts,
                                              first=first, chunks=chunks)
                            else:
                                done = await provider.complete(model, req)
                                out = Outcome(chosen, provider.name, attempts, completion=done)
                    except GatewayError as e:
                        last = e
                        self.stats.failure(chosen, e.status)
                        if e.status == 400:  # the request is the problem; another model won't help
                            raise
                        # 429: do not hammer a rate-limited provider; go to the next model
                        if (e.status not in RETRY_SAME or attempt + 1 >= self.max_attempts
                                or not self.stats.healthy(chosen)):
                            break
                        delay = random.uniform(0, min(self.max_delay, self.base_delay * 2 ** attempt))
                        if time.monotonic() + delay >= deadline:
                            break
                        await asyncio.sleep(delay)  # exponential backoff with full jitter
                        continue
                    self.stats.success(chosen, req.stream, time.monotonic() - started)
                    if req.stream:
                        keep = True
                        out.release = _once(sem.release)
                    return out
            finally:
                if not keep:
                    sem.release()

        if last is not None:
            raise last
        raise GatewayError("unavailable", "no healthy model available", 503)
