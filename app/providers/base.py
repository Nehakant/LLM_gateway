from abc import ABC, abstractmethod
from collections.abc import AsyncIterator

from app.schemas.chat import ChatRequest, Completion


class BaseProvider(ABC):
    name: str

    @abstractmethod
    async def complete(self, model: str, req: ChatRequest) -> Completion:
        """Return the full answer."""

    @abstractmethod
    def stream(self, model: str, req: ChatRequest) -> AsyncIterator[str]:
        """Yield the answer in pieces."""
