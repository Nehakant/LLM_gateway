from types import SimpleNamespace as NS

import pytest

from app.core.pricing import cost_usd, estimate_tokens, worst_case_cost
from app.core.registry import ModelInfo


def info(i, o):
    return ModelInfo(id="x/m", capabilities={"chat"}, input_price=i, output_price=o)


def test_cost():
    assert cost_usd(info(1.0, 2.0), 1000, 500) == pytest.approx(0.002)


def test_unknown_price_counts_as_free():
    assert cost_usd(info(None, None), 1000, 500) == 0
    assert cost_usd(None, 1000, 500) == 0


def test_worst_case_uses_the_priciest_candidate():
    registry = NS(get={"a": info(1, 1), "b": info(10, 10)}.get)
    messages = [NS(content="x" * 400)]  # about 100 tokens
    assert worst_case_cost(registry, ["a", "b"], messages, 50) == pytest.approx(0.0015)


def test_estimate_tokens():
    assert estimate_tokens("") == 1 and estimate_tokens("x" * 40) == 10
