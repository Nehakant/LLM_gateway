from types import SimpleNamespace as NS

import pytest

from app.core.router import Stats
from app.observability.metrics import Metrics
from tests.test_api import body, client


def record(m, **kw):
    args = dict(status="ok", model="x/m", provider="x", stream=False, attempts=1,
                tokens=(10, 5), cost=0.002, cache_hit=False, seconds=0.3)
    args.update(kw)
    m.observe(**args)


def value(m, name, **labels):
    return m.prom.get_sample_value(name, labels)


def test_successful_request_is_fully_counted():
    m = Metrics()
    record(m, attempts=3)
    assert value(m, "gateway_requests_total", provider="x", model="x/m",
                 status="ok", cache_hit="false") == 1
    assert value(m, "gateway_tokens_total", provider="x", model="x/m", direction="input") == 10
    assert value(m, "gateway_tokens_total", provider="x", model="x/m", direction="output") == 5
    assert value(m, "gateway_cost_usd_total", provider="x", model="x/m") == pytest.approx(0.002)
    assert value(m, "gateway_retries_total", provider="x", model="x/m") == 2
    assert value(m, "gateway_request_duration_seconds_count",
                 provider="x", model="x/m", stream="false") == 1


def test_cache_hit_counts_the_request_but_no_tokens_or_latency():
    m = Metrics()
    record(m, cache_hit=True)
    assert value(m, "gateway_requests_total", provider="x", model="x/m",
                 status="ok", cache_hit="true") == 1
    assert value(m, "gateway_tokens_total", provider="x", model="x/m", direction="input") is None
    assert value(m, "gateway_request_duration_seconds_count",
                 provider="x", model="x/m", stream="false") is None


def test_failed_request_has_no_latency_sample():
    m = Metrics()
    record(m, status="provider_error", tokens=None, cost=0)
    assert value(m, "gateway_requests_total", provider="x", model="x/m",
                 status="provider_error", cache_hit="false") == 1
    assert value(m, "gateway_request_duration_seconds_count",
                 provider="x", model="x/m", stream="false") is None


def test_small_counters():
    m = Metrics()
    m.http_response("/v1/chat/completions", 402)
    m.cache_lookup(True)
    m.provider_failure("x/m", 502)
    assert value(m, "gateway_http_responses_total",
                 route="/v1/chat/completions", status="402") == 1
    assert value(m, "gateway_cache_lookups_total", result="hit") == 1
    assert value(m, "gateway_provider_failures_total", model="x/m", status="502") == 1


def test_circuit_gauge_follows_the_breaker():
    m, stats = Metrics(), Stats()
    m.watch_circuits(NS(available_models=lambda: [NS(id="x/m")]), stats)
    assert value(m, "gateway_circuit_open", model="x/m") == 0
    for _ in range(3):
        stats.failure("x/m", 502)
    assert value(m, "gateway_circuit_open", model="x/m") == 1


def test_metrics_endpoint_shows_traffic():
    client.post("/v1/chat/completions", json=body())
    text = client.get("/metrics").text
    assert "gateway_requests_total" in text and 'model="fake/echo"' in text
