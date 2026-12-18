import json
import logging
import time
from decimal import Decimal

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import StreamingResponse
from opentelemetry import trace

from app.core.auth import Principal, authenticate
from app.core.errors import GatewayError
from app.core.pricing import cost_usd, estimate_tokens, worst_case_cost
from app.schemas.chat import (ChatRequest, ChatResponse, Choice, Message, StreamUsage,
                              Usage)

router = APIRouter()
log = logging.getLogger(__name__)


def sse(data: dict) -> str:
    return f"data: {json.dumps(data)}\n\n"


def build_response(request_id, model, provider, text, finish_reason, tin, tout) -> ChatResponse:
    return ChatResponse(
        id=request_id, model=model, provider=provider,
        choices=[Choice(message=Message.model_construct(role="assistant", content=text),
                        finish_reason=finish_reason)],
        usage=Usage(input_tokens=tin, output_tokens=tout, total_tokens=tin + tout))


@router.post("/v1/chat/completions")
async def chat(req: ChatRequest, request: Request, response: Response,
               principal: Principal | None = Depends(authenticate)):
    state = request.app.state
    request_id = request.state.request_id
    started = time.monotonic()
    user_id = principal.user_id if principal else None
    trace.get_current_span().set_attribute("gateway.request_id", request_id)

    def log_request(status, model=None, provider=None, attempts=0, tokens=None,
                    cost=0.0, cache_hit=False) -> None:
        state.recorder.record(
            id=request_id, user_id=user_id,
            api_key_id=principal.key_id if principal else None,
            requested_model=req.model, model=model, provider=provider,
            status=status, stream=req.stream,
            input_tokens=tokens[0] if tokens else None,
            output_tokens=tokens[1] if tokens else None,
            cost_usd=Decimal(f"{cost:.6f}"), attempts=attempts, cache_hit=cache_hit,
            latency_ms=int((time.monotonic() - started) * 1000))
        state.metrics.observe(
            status=status, model=model, provider=provider, stream=req.stream,
            attempts=attempts, tokens=tokens, cost=cost, cache_hit=cache_hit,
            seconds=time.monotonic() - started)

    await state.limiter.check(principal.key_id if principal else None)

    cache_owner = user_id if user_id is not None else "anon"
    if state.cache.cacheable(req):
        hit = await state.cache.get(cache_owner, req)
        state.metrics.cache_lookup(bool(hit))
        if hit:
            response.headers["X-Cache"] = "HIT"
            log_request("ok", hit["model"], hit["provider"],
                        tokens=(hit["input_tokens"], hit["output_tokens"]), cache_hit=True)
            return build_response(request_id, hit["model"], hit["provider"], hit["text"],
                                  hit["finish_reason"], hit["input_tokens"], hit["output_tokens"])

    reservation = None
    try:
        candidates = state.router.candidates(req.model, req.stream)
        reservation = await state.budget.reserve(
            principal, worst_case_cost(state.registry, candidates, req.messages, req.max_tokens))
        out = await state.executor.run(req, candidates)
    except Exception as e:
        state.budget.release(reservation)
        log_request(e.type if isinstance(e, GatewayError) else "internal_error")
        raise
    log.info("%s requested=%s chosen=%s attempts=%d",
             request_id, req.model, out.chosen, out.attempts)
    info = state.registry.get(out.chosen)
    trace.get_current_span().set_attribute("gateway.model", out.chosen)

    if not req.stream:
        c = out.completion
        cost = cost_usd(info, c.input_tokens, c.output_tokens)
        state.budget.settle(reservation, cost)
        log_request("ok", out.chosen, out.provider, out.attempts,
                    (c.input_tokens, c.output_tokens), cost)
        if state.cache.cacheable(req):
            await state.cache.set(cache_owner, req, {
                "text": c.text, "finish_reason": c.finish_reason,
                "input_tokens": c.input_tokens, "output_tokens": c.output_tokens,
                "model": out.chosen, "provider": out.provider})
        return build_response(request_id, out.chosen, out.provider, c.text, c.finish_reason,
                              c.input_tokens, c.output_tokens)

    prompt_tokens = sum(estimate_tokens(m.content) for m in req.messages)

    def event(text: str) -> str:
        return sse({"id": request_id, "model": out.chosen,
                    "choices": [{"index": 0, "delta": {"content": text}}]})

    async def items():
        if out.first is not None:
            yield out.first
        async for item in out.chunks:
            yield item

    async def events():
        status, usage, chars = "cancelled", None, 0  # "cancelled" if the client disconnects
        try:
            async for item in items():
                if isinstance(item, StreamUsage):  # the provider's real token counts
                    usage = item
                    continue
                chars += len(item)
                yield event(item)
            status = "ok"
        except GatewayError as e:  # too late to switch models; report inside the stream
            status = e.type
            state.stats.failure(out.chosen, e.status)
            yield sse({"error": {"type": e.type, "message": e.message,
                                 "request_id": request_id}})
            return
        finally:
            out.release()  # always free the concurrency slot
            # No provider counts (or a cut-off stream): fall back to an estimate
            tin = usage.input_tokens if usage else prompt_tokens
            tout = usage.output_tokens if usage else chars // 4
            cost = cost_usd(info, tin, tout)
            state.budget.settle(reservation, cost)
            log_request(status, out.chosen, out.provider, out.attempts, (tin, tout), cost)
        yield "data: [DONE]\n\n"

    return StreamingResponse(events(), media_type="text/event-stream")
