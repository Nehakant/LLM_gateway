"""Gemini adapter. The assistant role is called 'model'."""
import httpx
from google import genai
from google.genai import errors, types

from app.core.errors import from_status
from app.providers.base import BaseProvider
from app.schemas.chat import Completion, StreamUsage


def _counts(usage) -> tuple[int, int]:
    """Input and output tokens. Thinking tokens are billed as output."""
    if usage is None:
        return 0, 0
    output = (usage.candidates_token_count or 0) + (getattr(usage, "thoughts_token_count", 0) or 0)
    return usage.prompt_token_count or 0, output


class GeminiProvider(BaseProvider):
    name = "gemini"

    def __init__(self, api_key: str, timeout: float):
        self.client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(timeout=int(timeout * 1000)))  # milliseconds

    def _args(self, model, req):
        contents = [
            types.Content(role="model" if m.role == "assistant" else "user",
                          parts=[types.Part(text=m.content)])
            for m in req.messages if m.role != "system"]
        system = "\n".join(m.content for m in req.messages if m.role == "system")
        config = types.GenerateContentConfig(
            system_instruction=system or None,
            temperature=req.temperature,
            max_output_tokens=req.max_tokens)
        return {"model": model, "contents": contents, "config": config}

    async def complete(self, model, req):
        try:
            r = await self.client.aio.models.generate_content(**self._args(model, req))
        except errors.APIError as e:
            raise from_status(e.code, self.name) from e
        except httpx.TimeoutException as e:
            raise from_status(504, self.name) from e
        except httpx.HTTPError as e:
            raise from_status(None, self.name) from e
        reason = r.candidates[0].finish_reason if r.candidates else None
        tin, tout = _counts(r.usage_metadata)
        return Completion(
            text=r.text or "",
            finish_reason={"STOP": "stop", "MAX_TOKENS": "length"}.get(
                getattr(reason, "name", None), "other"),
            input_tokens=tin, output_tokens=tout)

    async def stream(self, model, req):
        usage = None
        try:
            chunks = await self.client.aio.models.generate_content_stream(
                **self._args(model, req))
            async for chunk in chunks:
                if chunk.usage_metadata:  # totals so far; the last one is final
                    usage = chunk.usage_metadata
                if chunk.text:
                    yield chunk.text
        except errors.APIError as e:
            raise from_status(e.code, self.name) from e
        except httpx.TimeoutException as e:
            raise from_status(504, self.name) from e
        except httpx.HTTPError as e:
            raise from_status(None, self.name) from e
        if usage is not None:
            tin, tout = _counts(usage)
            yield StreamUsage(input_tokens=tin, output_tokens=tout)
