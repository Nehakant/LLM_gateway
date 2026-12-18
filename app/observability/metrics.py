from prometheus_client import CollectorRegistry, Counter, Histogram, generate_latest
from prometheus_client.core import GaugeMetricFamily

# LLM calls are slow, so the latency buckets run from 50 ms to 60 s
BUCKETS = (0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30, 60)


class CircuitCollector:
    """Read at scrape time: 1 if a model's circuit breaker is open, else 0."""

    def __init__(self, registry, stats):
        self.registry, self.stats = registry, stats

    def collect(self):
        gauge = GaugeMetricFamily(
            "gateway_circuit_open", "1 if the circuit breaker is open for a model",
            labels=["model"])
        for m in self.registry.available_models():
            gauge.add_metric([m.id], 0 if self.stats.healthy(m.id) else 1)
        yield gauge


class Metrics:
    """Every label value comes from a small fixed set (models.json, error types, routes),
    so the number of time series stays bounded."""

    def __init__(self):
        self.prom = CollectorRegistry()  # one per app, so tests can build many apps
        r = self.prom
        self.requests = Counter(
            "gateway_requests_total", "Chat requests by outcome",
            ["provider", "model", "status", "cache_hit"], registry=r)
        self.latency = Histogram(
            "gateway_request_duration_seconds", "Latency of successful, uncached requests",
            ["provider", "model", "stream"], buckets=BUCKETS, registry=r)
        self.tokens = Counter(
            "gateway_tokens_total", "Tokens used", ["provider", "model", "direction"], registry=r)
        self.cost = Counter(
            "gateway_cost_usd_total", "Estimated spend in USD", ["provider", "model"], registry=r)
        self.retries = Counter(
            "gateway_retries_total", "Extra attempts (retries and fallbacks)",
            ["provider", "model"], registry=r)
        self.cache = Counter(
            "gateway_cache_lookups_total", "Cache lookups", ["result"], registry=r)
        self.failures = Counter(
            "gateway_provider_failures_total", "Failed provider calls that count against health",
            ["model", "status"], registry=r)
        self.http = Counter(
            "gateway_http_responses_total", "HTTP responses by route and status",
            ["route", "status"], registry=r)

    def observe(self, *, status, model, provider, stream, attempts, tokens, cost,
                cache_hit, seconds) -> None:
        provider, model = provider or "none", model or "none"
        self.requests.labels(provider, model, status, str(cache_hit).lower()).inc()
        if attempts > 1:
            self.retries.labels(provider, model).inc(attempts - 1)
        if cache_hit:
            return  # served from Redis: no tokens spent, no provider latency
        if tokens:  # also counts cut-off streams: those tokens were really used
            self.tokens.labels(provider, model, "input").inc(tokens[0])
            self.tokens.labels(provider, model, "output").inc(tokens[1])
        if cost:
            self.cost.labels(provider, model).inc(cost)
        if status == "ok":
            self.latency.labels(provider, model, str(stream).lower()).observe(seconds)

    def cache_lookup(self, hit: bool) -> None:
        self.cache.labels("hit" if hit else "miss").inc()

    def provider_failure(self, model: str, status: int) -> None:
        self.failures.labels(model, str(status)).inc()

    def http_response(self, route: str, status: int) -> None:
        self.http.labels(route, str(status)).inc()

    def watch_circuits(self, registry, stats) -> None:
        self.prom.register(CircuitCollector(registry, stats))

    def render(self) -> bytes:
        return generate_latest(self.prom)
