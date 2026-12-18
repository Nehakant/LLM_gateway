import logging
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

import redis.asyncio as aioredis
from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST

from app.api.chat import router
from app.config import Settings
from app.core.budget import BudgetGuard
from app.core.cache import ResponseCache
from app.core.errors import GatewayError
from app.core.executor import Executor
from app.core.ratelimit import RateLimiter
from app.core.registry import ProviderRegistry, load_models
from app.core.router import Router, Stats
from app.core.spend import monthly_spend_micro
from app.core.usage import Recorder
from app.db.models import Base
from app.db.session import make_sessionmaker
from app.observability.metrics import Metrics
from app.observability.tracing import setup_tracing
from app.providers.catalog import PROVIDERS
from app.providers.fake import FakeProvider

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


def error_response(request: Request, type: str, message: str, status: int,
                   headers: dict[str, str] | None = None):
    body = {"type": type, "message": message, "request_id": request.state.request_id}
    return JSONResponse({"error": body}, status_code=status, headers=headers)


def create_app(settings: Settings | None = None) -> FastAPI:
    s = settings or Settings()
    engine, sessionmaker = make_sessionmaker(s.database_url) if s.database_url else (None, None)
    redis_client = aioredis.from_url(s.redis_url, decode_responses=True) if s.redis_url else None

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if engine is not None:
            async with engine.begin() as conn:  # creates missing tables
                await conn.run_sync(Base.metadata.create_all)
        yield
        if engine is not None:
            await engine.dispose()
        if redis_client is not None:
            await redis_client.aclose()

    app = FastAPI(title="Universal AI Gateway", lifespan=lifespan)
    app.state.registry = build_registry(s)
    app.state.stats = Stats()
    metrics = Metrics()
    app.state.metrics = metrics
    app.state.stats.on_failure = metrics.provider_failure
    metrics.watch_circuits(app.state.registry, app.state.stats)
    app.state.router = Router(app.state.registry, app.state.stats)
    app.state.executor = Executor(app.state.registry, app.state.stats)
    app.state.sessionmaker = sessionmaker
    app.state.recorder = Recorder(sessionmaker)
    app.state.limiter = RateLimiter(redis_client, s.rate_limit_per_minute)
    seed = (lambda uid: monthly_spend_micro(sessionmaker, uid)) if sessionmaker else None
    app.state.budget = BudgetGuard(redis_client, seed, s.default_monthly_budget_usd)
    app.state.cache = ResponseCache(redis_client, s.cache_ttl_seconds)
    app.include_router(router)

    @app.middleware("http")
    async def request_id(request: Request, call_next):
        request.state.request_id = f"req_{uuid.uuid4().hex}"
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        route = request.scope.get("route")  # the route template, not the raw path
        path = route.path if route else "unmatched"
        if path != "/metrics":
            metrics.http_response(path, response.status_code)
        return response

    @app.exception_handler(GatewayError)
    async def gateway_error(request: Request, e: GatewayError):
        return error_response(request, e.type, e.message, e.status, e.headers)

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, e: RequestValidationError):
        return error_response(request, "invalid_request", "request body is invalid", 422)

    @app.get("/health")
    async def health():
        return {"status": "ok"}

    @app.get("/v1/models")
    async def models():
        return {"data": app.state.registry.available_models()}

    @app.get("/metrics", include_in_schema=False)
    async def metrics_endpoint():
        return Response(metrics.render(), media_type=CONTENT_TYPE_LATEST)

    if s.otlp_endpoint:
        setup_tracing(app, s.otlp_endpoint)
    return app


app = create_app()
