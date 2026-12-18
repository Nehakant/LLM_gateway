"""OpenAI adapter (Groq reuses it)."""
import openai

from app.core.errors import GatewayError, from_status
from app.providers.base import BaseProvider
from app.schemas.chat import Completion, StreamUsage

FINISH = {"stop": "stop", "length": "length"}


def _error(e: openai.APIError, name: str) -> GatewayError:
    if isinstance(e, openai.APITimeoutError):
        return from_status(504, name)
    return from_status(getattr(e, "status_code", None), name)


class OpenAIProvider(BaseProvider):
    name = "openai"
    stream_usage = True  # ask for real token counts at the end of a stream

    def __init__(self, api_key: str, timeout: float):
        # max_retries=0: the gateway owns retries
        self.client = openai.AsyncOpenAI(api_key=api_key, timeout=timeout, max_retries=0)

    def _args(self, model, req):
        args = {"model": model, "messages": [m.model_dump() for m in req.messages],
                "max_completion_tokens": req.max_tokens}
        if req.temperature is not None:
            args["temperature"] = req.temperature
        return args

    async def complete(self, model, req):
        try:
            r = await self.client.chat.completions.create(**self._args(model, req))
        except openai.APIError as e:
            raise _error(e, self.name) from e
        choice = r.choices[0]
        return Completion(text=choice.message.content or "",
                          finish_reason=FINISH.get(choice.finish_reason, "other"),
                          input_tokens=r.usage.prompt_tokens,
                          output_tokens=r.usage.completion_tokens)

    async def stream(self, model, req):
        extra = {"stream_options": {"include_usage": True}} if self.stream_usage else {}
        try:
            chunks = await self.client.chat.completions.create(
                **self._args(model, req), stream=True, **extra)
            async for chunk in chunks:
                if chunk.usage:  # the last chunk, with no text
                    yield StreamUsage(input_tokens=chunk.usage.prompt_tokens,
                                      output_tokens=chunk.usage.completion_tokens)
                if chunk.choices and chunk.choices[0].delta.content:
                    yield chunk.choices[0].delta.content
        except openai.APIError as e:
            raise _error(e, self.name) from e
