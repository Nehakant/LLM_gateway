from app.core.registry import ModelInfo, ProviderRegistry
from app.core.router import Router, Stats
from app.providers.fake import FakeProvider


def make():
    models = [ModelInfo(id="fake/a", capabilities={"chat"}, input_price=5, output_price=5),
              ModelInfo(id="fake/b", capabilities={"chat"}, input_price=1, output_price=1)]
    registry = ProviderRegistry(models)
    registry.register(FakeProvider())
    stats = Stats()
    return Router(registry, stats), stats


def test_rule_and_cost():
    router, _ = make()
    assert router.choose("auto", False) == "fake/a"
    assert router.choose("auto:cheap", False) == "fake/b"


def test_fast():
    router, stats = make()
    stats.success("fake/a", False, 2.0)
    stats.success("fake/b", False, 0.5)
    assert router.choose("auto:fast", False) == "fake/b"


def test_unhealthy_model_is_skipped():
    router, stats = make()
    for _ in range(3):
        stats.failure("fake/a", 502)
    assert router.choose("auto", False) == "fake/b"

def test_explicit_model_gets_fallbacks():
    models = [ModelInfo(id="fake/a", capabilities={"chat"}, fallbacks=["fake/b"]),
              ModelInfo(id="fake/b", capabilities={"chat"})]
    registry = ProviderRegistry(models)
    registry.register(FakeProvider())
    assert Router(registry, Stats()).candidates("fake/a", False) == ["fake/a", "fake/b"]