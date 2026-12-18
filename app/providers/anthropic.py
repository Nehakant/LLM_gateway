"""Anthropic adapter. System prompts go in a separate field."""
import anthropic

from app.core.errors import GatewayError, from_status
from app.providers.base import BaseProvider
from app.schemas.chat import Completion, StreamUsage

FINISH = {"end_turn": "stop", "stop_sequence": "stop", "max_tokens": "length"}


def _error(e: anthropic.APIError) -> GatewayError:
    if isinstance(e, anthropic.APITimeoutError):
        return from_status(504, "anthropic")
    return from_status(getattr(e, "status_code", None), "anthropic")


class AnthropicProvider(BaseProvider):
    name = "anthropic"

    def __init__(self, api_key: str, timeout: float):
        self.client = anthropic.AsyncAnthropic(api_key=api_key, timeout=timeout, max_retries=0)

    def _args(self, model, req):
        args = {"model": model, "max_tokens": req.max_tokens,
                "messages": [m.model_dump() for m in req.messages if m.role != "system"]}
        system = "\n".join(m.content for m in req.messages if m.role == "system")
        if system:
            args["system"] = system
        if req.temperature is not None:
            args["temperature"] = req.temperature  # some models reject this
        return args

    async def complete(self, model, req):
        try:
            r = await self.client.messages.create(**self._args(model, req))
        except anthropic.APIError as e:
            raise _error(e) from e
        return Completion(text="".join(b.text for b in r.content if b.type == "text"),
                          finish_reason=FINISH.get(r.stop_reason, "other"),
                          input_tokens=r.usage.input_tokens,
                          output_tokens=r.usage.output_tokens)

    async def stream(self, model, req):
        try:
            async with self.client.messages.stream(**self._args(model, req)) as s:
                async for text in s.text_stream:
                    yield text
                final = await s.get_final_message()
                yield StreamUsage(input_tokens=final.usage.input_tokens,
                                  output_tokens=final.usage.output_tokens)
        except anthropic.APIError as e:
            raise _error(e) from e
