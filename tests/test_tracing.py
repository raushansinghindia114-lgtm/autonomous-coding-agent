from unittest.mock import Mock
from uuid import uuid4

import pytest

from src.observability import tracing


def test_tracing_disabled_by_default(monkeypatch):
    monkeypatch.delenv("AGENT_LANGFUSE_ENABLED", raising=False)
    tracing._client.cache_clear()
    assert tracing._client() is None
    tracing._client.cache_clear()


def test_trace_context_and_error_redaction(monkeypatch):
    client = Mock()
    monkeypatch.setattr(tracing, "_client", lambda: client)
    thread = uuid4()
    with pytest.raises(RuntimeError):
        with tracing.observe("resume", thread_id=thread):
            with tracing.observe("gemini", model="test"):
                raise RuntimeError("sensitive content")
    client.start_observation.assert_called_once_with(
        name="resume", trace_context={"trace_id": thread.hex}
    )
    root = client.start_observation.return_value
    child = root.start_observation.return_value
    child.update.assert_called_once_with(level="ERROR")
    child.end.assert_called_once()
    root.end.assert_called_once()
    client.flush.assert_called_once()
    assert "sensitive" not in str(client.mock_calls)
    assert tracing._active.get() is None


def test_export_failure_does_not_repeat_work(monkeypatch):
    client = Mock()
    client.start_observation.side_effect = RuntimeError()
    client.flush.side_effect = RuntimeError()
    monkeypatch.setattr(tracing, "_client", lambda: client)
    work = Mock()
    with tracing.observe("start", thread_id=uuid4()):
        work()
    work.assert_called_once()


def test_sdk_spans_with_local_exporter(monkeypatch):
    from langfuse import Langfuse
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    client = Langfuse(public_key="pk-lf-" + uuid4().hex, secret_key="local-test",
                      base_url="http://127.0.0.1:1", tracer_provider=provider,
                      span_exporter=exporter, media_upload_thread_count=0)
    monkeypatch.setattr(tracing, "_client", lambda: client)
    thread = uuid4()
    try:
        with tracing.observe("start", thread_id=thread):
            with tracing.observe("gemini", model="test"):
                tracing.update(usage_details={"input": 2, "output": 3, "total": 5})
        with tracing.observe("resume", thread_id=thread):
            pass
        spans = exporter.get_finished_spans()
        assert {span.name for span in spans} == {"start", "resume", "gemini"}
        assert {span.context.trace_id for span in spans} == {thread.int}
        assert all(not any("input" in key or "output" in key for key in span.attributes)
                   for span in spans)
    finally:
        client.shutdown()
        provider.shutdown()
