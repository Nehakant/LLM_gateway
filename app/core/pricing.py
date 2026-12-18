"""Token and cost estimates. Prices in models.json are USD per million tokens."""


def estimate_tokens(text: str) -> int:
    """Rough guess (about 4 characters per token), used only when a provider gives no count."""
    return max(1, len(text) // 4)


def cost_usd(info, input_tokens: int, output_tokens: int) -> float:
    """A model with no price listed counts as free, so list a price for every paid model."""
    if info is None:
        return 0.0
    return ((info.input_price or 0) * input_tokens + (info.output_price or 0) * output_tokens) / 1_000_000


def worst_case_cost(registry, candidates, messages, max_tokens: int) -> float:
    """The most this request could cost: full output on the priciest candidate."""
    prompt = sum(estimate_tokens(m.content) for m in messages)
    return max((cost_usd(registry.get(c), prompt, max_tokens) for c in candidates), default=0.0)
