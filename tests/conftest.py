import pytest


@pytest.fixture(autouse=True)
def disable_external_traces(monkeypatch):
    monkeypatch.setenv("AGENT_LANGFUSE_ENABLED", "0")
