import time

from app.core.errors import GatewayError
from app.core.registry import ModelInfo, ProviderRegistry


class Stats:
    """In-memory latency and health for each model."""

    def __init__(self, max_failures: int = 3, cooldown: float = 30):
        self.max_failures, self.cooldown = max_failures, cooldown
        self.latency: dict[tuple[str, bool], float] = {}
        self.failures: dict[str, int] = {}
        self.blocked_until: dict[str, float] = {}
        self.probing: set[str] = set()
        self.on_failure = None  # optional hook for metrics: on_failure(model, status)

    def success(self, model: str, stream: bool, seconds: float) -> None:
        key = (model, stream)
        old = self.latency.get(key, seconds)
        self.latency[key] = 0.8 * old + 0.2 * seconds  # moving average
        self.failures[model] = 0
        self.blocked_until.pop(model, None)  # breaker closes
        self.probing.discard(model)

    def failure(self, model: str, status: int) -> None:
        self.probing.discard(model)
        if status < 429:  # a bad request says nothing about provider health
            return
        if self.on_failure:
            self.on_failure(model, status)
        self.failures[model] = self.failures.get(model, 0) + 1
        if self.failures[model] >= self.max_failures:
            self.blocked_until[model] = time.monotonic() + self.cooldown

    def healthy(self, model: str) -> bool:
        return time.monotonic() >= self.blocked_until.get(model, 0)
    
    def allow(self, model: str) -> bool:
        until=self.blocked_until.get(model)
        if until is None:
            return True
        if time.monotonic()<until or model in self.probing:
            return False
        self.probing.add(model)
        return True


class Router:
    def __init__(self, registry: ProviderRegistry, stats: Stats):
        self.registry, self.stats = registry, stats

    def candidates(self, requested: str, stream: bool) -> list[str]:
        """Models to try, best first."""
        needed = "streaming" if stream else "chat"
        available = {m.id: m for m in self.registry.available_models()}

        if requested != "auto" and not requested.startswith("auto:"):
            info = available.get(requested)
            chain = [requested] + (info.fallbacks if info else [])
            return [m for m in chain
                    if m == requested or (m in available and needed in available[m].capabilities)]

        if requested not in ("auto", "auto:cheap", "auto:fast"):
            raise GatewayError("invalid_request", f"unknown strategy '{requested}'", 400)

        models = [m for m in available.values()
                  if needed in m.capabilities and not m.id.startswith("fake/error")
                  and self.stats.healthy(m.id)]
        real = [m for m in models if not m.id.startswith("fake/")]
        models = real or models  # use the fake only if nothing else exists
        if not models:
            raise GatewayError("unavailable", "no healthy model available", 503)

        if requested == "auto:cheap":
            models.sort(key=self._price)
        elif requested == "auto:fast":
            # unmeasured models count as 0, so each gets tried
            models.sort(key=lambda m: self.stats.latency.get((m.id, stream), 0))
        return [m.id for m in models]

    def choose(self, requested: str, stream: bool) -> str:
        return self.candidates(requested, stream)[0]

    @staticmethod
    def _price(m: ModelInfo) -> float:
        if m.input_price is None or m.output_price is None:
            return float("inf")  # unknown price goes last
        return m.input_price + m.output_price