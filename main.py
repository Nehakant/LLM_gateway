import logging
import uuid
from app.core.router import Router, Stats
from app.core.executor import Executor

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.api.chat import router
from app.config import Settings
from app.core.errors import GatewayError
from app.core.registry import ProviderRegistry
#from app.providers.anthropic import AnthropicProvider
from app.providers.fake import FakeProvider
#from app.providers.gemini import GeminiProvider
#from app.providers.openai import OpenAIProvider
#from app.providers.groq import GroqProvider
from pathlib import Path

from app.core.registry import ProviderRegistry, load_models
from app.providers.catalog import PROVIDERS
logging.basicConfig(level=logging.INFO)


def build_registry(s: Settings) -> ProviderRegistry:
    path = Path(__file__).resolve().parent.parent / "models.json"
    registry = ProviderRegistry(load_models(path))
    registry.register(FakeProvider())
    for cls, key_name in PROVIDERS:
        key = getattr(s, key_name)
        if key:
            registry.register(cls(key, s.request_timeout))
    return registry


def error_response(request: Request, type: str, message: str, status: int):
    body = {"type": type, "message": message, "request_id": request.state.request_id}
    return JSONResponse({"error": body}, status_code=status)


def create_app(settings: Settings | None = None) -> FastAPI:
    app = FastAPI(title="Universal AI Gateway")
    app.state.registry = build_registry(settings or Settings())
    app.state.stats=Stats()
    app.state.router=Router(app.state.registry, app.state.stats)
    app.state.executor = Executor(app.state.registry, app.state.stats)
    app.include_router(router)

    @app.middleware("http")
    async def request_id(request: Request, call_next):
        request.state.request_id = f"req_{uuid.uuid4().hex}"
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        return response

    @app.exception_handler(GatewayError)
    async def gateway_error(request: Request, e: GatewayError):
        return error_response(request, e.type, e.message, e.status)

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, e: RequestValidationError):
        return error_response(request, "invalid_request", "request body is invalid", 422)

    @app.get("/health")
    async def health():
        return {"status": "ok"}
    
    @app.get("/v1/models")
    async def models():
        return {"data": app.state.registry.available_models()}

    return app


app = create_app()
