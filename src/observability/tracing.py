"""Optional Langfuse spans. Never pass application payloads or exceptions to the SDK."""
import logging
import os
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
from uuid import UUID

_active = ContextVar("active_observation", default=None)
log = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def _client():
    if os.getenv("AGENT_LANGFUSE_ENABLED") != "1":
        return None
    if not all(os.getenv(k) for k in ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY",
                                      "LANGFUSE_BASE_URL")):
        log.warning("Langfuse configuration incomplete. Export disabled.")
        return None
    from langfuse import Langfuse
    return Langfuse(timeout=5)


def _safe(action):
    try:
        return action()
    except Exception:
        log.warning("Langfuse operation failed. Continuing without telemetry.")
        return None


def update(**fields):
    span = _active.get()
    if span is not None:
        _safe(lambda: span.update(**fields))


@contextmanager
def observe(name: str, *, thread_id: UUID | None = None, model: str | None = None):
    parent = _safe(_client) if thread_id else _active.get()
    options = {}
    if thread_id:
        options["trace_context"] = {"trace_id": thread_id.hex}
    if model:
        options.update(as_type="generation", model=model)
    span = None
    if parent is not None:
        span = _safe(lambda: parent.start_observation(name=name, **options))
    token = _active.set(span)
    try:
        yield
    except Exception:
        update(level="ERROR")
        raise
    finally:
        _active.reset(token)
        if span is not None:
            _safe(span.end)
        if thread_id and parent is not None:
            _safe(parent.flush)
