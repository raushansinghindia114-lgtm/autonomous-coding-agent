import os
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from sqlalchemy import delete

from src.agents.code_generator import CodeGenerator
from src.agents.test_generator_agent import TestGeneratorAgent as Generator
from src.database.connection import create_database_engine, create_session_factory
from src.database.models import RunModel, RunUsageModel
from src.database.repositories.run_repository import RunRepository
from src.llm.gemini_client import GeminiClient
from src.observability.usage import collect_calls, summarize, usage_record
from src.orchestration.checkpointed_pipeline import CheckpointedPipeline
from src.orchestration.graph_solver import GraphSolver
from src.orchestration.pipeline import CodingPipeline, PipelineResult

MODEL = "gemini-3.5-flash-lite"
META = SimpleNamespace(prompt_token_count=100, cached_content_token_count=20,
                       candidates_token_count=8, thoughts_token_count=2)


def fake_client():
    llm = GeminiClient.__new__(GeminiClient)
    llm.model = MODEL
    llm.client = Mock()
    return llm


def test_usage_pricing_and_unknowns():
    record = usage_record(MODEL, META, 0.25, True)
    assert record["total_tokens"] == 110
    assert record["estimated_cost_usd"] == pytest.approx(0.0000496)
    assert usage_record("unknown", META, 0, True)["estimated_cost_usd"] is None
    unknown = usage_record(MODEL, None, 1, False)
    usage = summarize([record, unknown])
    assert usage["total_tokens"] is None
    assert usage["estimated_cost_usd"] is None
    assert usage["latency_seconds"] == 1.25
    assert usage["failed_requests"] == 1


def test_failed_gemini_call_is_recorded():
    llm = fake_client()
    llm.client.models.generate_content.side_effect = TimeoutError()
    with collect_calls("repair") as calls, pytest.raises(TimeoutError):
        llm.generate("private")
    assert not calls[0]["success"]
    assert calls[0]["stage"] == "repair"
    assert "private" not in str(calls)


def test_usage_survives_graph_recreation():
    llm = fake_client()
    llm.client.models.generate_content.side_effect = [
        SimpleNamespace(text='[{"name":"a","input_data":"1","expected_output":"1"}]',
                        usage_metadata=META),
        SimpleNamespace(text="print(1)", usage_metadata=META)
    ]
    graph = CodingPipeline(Generator(llm), GraphSolver(CodeGenerator(llm), Mock(), Mock(), Mock()))
    saver = InMemorySaver()
    thread = uuid4()
    tests = CheckpointedPipeline(graph, saver, MODEL).start(thread, "Echo", 1)
    code = CheckpointedPipeline(graph, saver, MODEL).resume(tests, True)
    result = CheckpointedPipeline(graph, saver, MODEL).resume(code, False).result
    assert result.usage["total_tokens"] == 220
    assert [c["stage"] for c in result.llm_calls] == ["generate_tests", "generate_code"]
    assert result.to_dict()["usage"]["request_count"] == 2


@pytest.mark.skipif(os.getenv("RUN_DB_TESTS") != "1", reason="PostgreSQL disabled")
def test_repository_persists_usage():
    engine = create_database_engine()
    factory = create_session_factory(engine)
    repo = RunRepository(factory)
    thread = uuid4()
    try:
        RunUsageModel.__table__.create(engine, checkfirst=True)
        result = PipelineResult("Echo", "tests_rejected", llm_calls=[
            usage_record(MODEL, META, 0.1, True)
        ])
        repo.save_run(result, MODEL, run_id=thread)
        assert repo.get_usage(thread) == result.usage
    finally:
        with factory.begin() as session:
            session.execute(delete(RunModel).where(RunModel.id == thread))
        engine.dispose()
