"""Offline provider for tests and local runs. Echoes the last message."""
from app.core.errors import from_status
from app.providers.base import BaseProvider
from app.schemas.chat import ChatRequest, Completion, StreamUsage


class FakeProvider(BaseProvider):
    name = "fake"

    def _reply(self, model: str, req: ChatRequest) -> str:
        if model.startswith("error"):  # lets us test failure handling
            raise from_status(500, self.name)
        return f"Echo: {req.messages[-1].content}"

    @staticmethod
    def _tokens(req: ChatRequest, text: str) -> tuple[int, int]:
        return len(req.messages[-1].content.split()), len(text.split())

    async def complete(self, model, req):
        text = self._reply(model, req)
        tin, tout = self._tokens(req, text)
        return Completion(text=text, input_tokens=tin, output_tokens=tout)

    async def stream(self, model, req):
        text = self._reply(model, req)
        for word in text.split(" "):
            yield word + " "
        tin, tout = self._tokens(req, text)
        yield StreamUsage(input_tokens=tin, output_tokens=tout)
