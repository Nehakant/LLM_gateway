"""Generates grafana/dashboards/ai-gateway.json.   Run: python grafana/make_dashboard.py"""
import json
from pathlib import Path

DS = {"type": "prometheus", "uid": "prometheus"}


def panel(pid, title, kind, x, y, w, h, targets, unit="short"):
    options = {}
    if kind == "stat":
        options = {"reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False}}
    return {
        "id": pid, "type": kind, "title": title, "datasource": DS,
        "gridPos": {"x": x, "y": y, "w": w, "h": h},
        "targets": [{"refId": chr(65 + i), "datasource": DS, "expr": expr, "legendFormat": legend}
                    for i, (expr, legend) in enumerate(targets)],
        "fieldConfig": {"defaults": {"unit": unit}, "overrides": []},
        "options": options,
    }


def quantile(q):
    return (f"histogram_quantile({q}, sum by (le) "
            f"(rate(gateway_request_duration_seconds_bucket[5m])))")


PANELS = [
    panel(1, "Requests per second", "stat", 0, 0, 6, 4,
          [("sum(rate(gateway_requests_total[1m])) or vector(0)", "")], "reqps"),
    panel(2, "Error rate (5m)", "stat", 6, 0, 6, 4,
          [('(sum(rate(gateway_requests_total{status!="ok"}[5m])) '
            "/ sum(rate(gateway_requests_total[5m]))) or vector(0)", "")], "percentunit"),
    panel(3, "Estimated spend, last 24h", "stat", 12, 0, 6, 4,
          [("sum(increase(gateway_cost_usd_total[24h])) or vector(0)", "")], "currencyUSD"),
    panel(4, "Cache hit rate (5m)", "stat", 18, 0, 6, 4,
          [('(sum(rate(gateway_cache_lookups_total{result="hit"}[5m])) '
            "/ sum(rate(gateway_cache_lookups_total[5m]))) or vector(0)", "")], "percentunit"),
    panel(5, "Throughput by model", "timeseries", 0, 4, 12, 8,
          [("sum by (model) (rate(gateway_requests_total[1m]))", "{{model}}")], "reqps"),
    panel(6, "Latency P50 / P95 / P99", "timeseries", 12, 4, 12, 8,
          [(quantile(0.5), "P50"), (quantile(0.95), "P95"), (quantile(0.99), "P99")], "s"),
    panel(7, "Failed requests by outcome", "timeseries", 0, 12, 12, 8,
          [('sum by (status) (rate(gateway_requests_total{status!="ok"}[5m]))', "{{status}}")], "reqps"),
    panel(8, "HTTP responses by status", "timeseries", 12, 12, 12, 8,
          [("sum by (status) (rate(gateway_http_responses_total[1m]))", "{{status}}")], "reqps"),
    panel(9, "Provider failures (per attempt)", "timeseries", 0, 20, 12, 8,
          [("sum by (model, status) (rate(gateway_provider_failures_total[5m]))",
            "{{model}} {{status}}")], "ops"),
    panel(10, "Circuit breaker open (1 = open)", "timeseries", 12, 20, 12, 8,
          [("gateway_circuit_open", "{{model}}")]),
    panel(11, "Tokens per minute", "timeseries", 0, 28, 12, 8,
          [("sum by (model, direction) (rate(gateway_tokens_total[5m])) * 60",
            "{{model}} {{direction}}")]),
    panel(12, "Estimated spend per hour", "timeseries", 12, 28, 12, 8,
          [("sum by (model) (rate(gateway_cost_usd_total[5m])) * 3600", "{{model}}")], "currencyUSD"),
    panel(13, "Retries and fallbacks per minute", "timeseries", 0, 36, 12, 8,
          [("sum by (model) (rate(gateway_retries_total[5m])) * 60", "{{model}}")]),
]

DASHBOARD = {
    "uid": "ai-gateway", "title": "AI Gateway", "tags": ["gateway"], "schemaVersion": 39,
    "version": 1, "refresh": "10s", "time": {"from": "now-30m", "to": "now"},
    "templating": {"list": []}, "panels": PANELS,
}

if __name__ == "__main__":
    out = Path(__file__).parent / "dashboards" / "ai-gateway.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(DASHBOARD, indent=2) + "\n")
    print("wrote", out)
