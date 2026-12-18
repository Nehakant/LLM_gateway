import json
from pathlib import Path

from pydantic import BaseModel

from app.core.errors import GatewayError
from app.providers.base import BaseProvider


class ModelInfo(BaseModel):
    id: str  # "provider/model"
    capabilities: set[str]
    context_window: int | None = None
    input_price: float | None = None   # USD per million tokens
    output_price: float | None = None
    fallbacks: list[str] = []


def load_models(path: Path) -> list[ModelInfo]:
    return [ModelInfo(**item) for item in json.loads(path.read_text())]


class ProviderRegistry:
    def __init__(self, models: list[ModelInfo]):
        self._providers: dict[str, BaseProvider] = {}
        self._models = {m.id: m for m in models}

    def register(self, provider: BaseProvider) -> None:
        self._providers[provider.name] = provider

    def available_models(self) -> list[ModelInfo]:
        return [m for m in self._models.values()
                if m.id.split("/")[0] in self._providers]

    def resolve(self, model: str, stream: bool = False) -> tuple[BaseProvider, str]:
        info = self._models.get(model)
        if info is None:
            raise GatewayError("invalid_request", f"unknown model '{model}'", 400)
        name, _, model_name = model.partition("/")
        if name not in self._providers:
            raise GatewayError("invalid_request", f"provider '{name}' is not configured", 400)
        needed = "streaming" if stream else "chat"
        if needed not in info.capabilities:
            raise GatewayError("invalid_request", f"'{model}' does not support {needed}", 400)
        return self._providers[name], model_name

    def get(self, model: str) -> ModelInfo | None:
        return self._models.get(model)
