from app.core.router import Stats


def test_failure_hook_reports_health_failures_only():
    calls = []
    stats = Stats()
    stats.on_failure = lambda model, status: calls.append((model, status))
    stats.failure("a", 400)  # a bad request is not a provider failure
    stats.failure("a", 502)
    stats.failure("a", 429)
    assert calls == [("a", 502), ("a", 429)]
