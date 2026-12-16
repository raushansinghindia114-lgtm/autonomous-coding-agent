"""Provider usage records scoped to one graph node and persisted with its state."""
from contextlib import contextmanager
from contextvars import ContextVar
from decimal import Decimal
from functools import wraps
from time import perf_counter

from src.observability.tracing import update

# Standard USD per million tokens (input, cached input, output including thinking).
# https://ai.google.dev/gemini-api/docs/pricing
PRICES = {"gemini-3.5-flash-lite": ("0.30", "0.03", "2.50")}
_collector = ContextVar("usage_collector", default=None)


@contextmanager
def collect_calls(stage):
    calls = []
    parent = _collector.get()
    token = _collector.set((stage, calls))
    try:
        yield calls
    finally:
        _collector.reset(token)
        if parent is not None:
            parent[1].extend(calls)


def track_node(stage):
    def decorate(node):
        @wraps(node)
        def wrapper(*args, **kwargs):
            with collect_calls(stage) as calls:
                result = node(*args, **kwargs)
            if calls:
                result["llm_calls"] = calls
            return result
        return wrapper
    return decorate


def _count(meta, field, default=None):
    value = getattr(meta, field, None)
    return value if type(value) is int and value >= 0 else default


def usage_record(model, meta, elapsed, success):
    prompt = _count(meta, "prompt_token_count")
    output = _count(meta, "candidates_token_count")
    cached = _count(meta, "cached_content_token_count", 0)
    thinking = _count(meta, "thoughts_token_count", 0)
    total = _count(meta, "total_token_count")
    cost = None
    if prompt is not None and output is not None:
        if total is None:
            total = prompt + output + thinking
        if model in PRICES and cached <= prompt:
            regular, hit, generated = map(Decimal, PRICES[model])
            cost = float(((prompt - cached) * regular + cached * hit
                          + (output + thinking) * generated) / 1_000_000)
    return {
        "model": model, "success": success, "latency_seconds": elapsed,
        "input_tokens": prompt, "cached_tokens": cached,
        "output_tokens": output, "thinking_tokens": thinking,
        "total_tokens": total, "estimated_cost_usd": cost
    }


@contextmanager
def measure_request(model):
    start = perf_counter()
    response = {}
    success = False
    try:
        yield response
        success = True
    finally:
        call = usage_record(model, response.get("usage"), perf_counter() - start, success)
        current = _collector.get()
        if current is not None:
            stage, calls = current
            calls.append({"stage": stage, **call})
        if call["input_tokens"] is not None and call["output_tokens"] is not None:
            fields = {"usage_details": {
                "input": call["input_tokens"],
                "output": call["output_tokens"] + call["thinking_tokens"],
                "total": call["total_tokens"]
            }}
            if call["estimated_cost_usd"] is not None:
                fields["cost_details"] = {"total": call["estimated_cost_usd"]}
            update(**fields)


def summarize(calls):
    def total(field):
        if any(call[field] is None for call in calls):
            return None
        return sum(call[field] for call in calls)

    return {
        "request_count": len(calls),
        "failed_requests": sum(not call["success"] for call in calls),
        **{field: total(field) for field in (
            "input_tokens", "cached_tokens", "output_tokens", "thinking_tokens",
            "total_tokens", "latency_seconds", "estimated_cost_usd"
        )},
        "calls": calls
    }
