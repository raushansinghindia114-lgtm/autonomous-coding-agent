import json
import os
from dataclasses import replace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from main import run_reviews
from src.database.checkpoint import checkpoint_serializer, postgres_checkpointer
from src.evaluation.evaluator import TestCaseEvaluator as Evaluator
from src.evaluation.models import TestCase as Case, Verdict
from src.execution.execution_result import ExecutionResult, ExecutionStatus
from src.orchestration.checkpointed_pipeline import (
    CheckpointedPipeline, CompletedRun, PendingReview
)
from src.orchestration.graph_solver import GraphSolver
from src.orchestration.pipeline import CodingPipeline
from src.utils.workspace_manager import WorkspaceManager


@pytest.fixture
def pipeline(tmp_path):
    tests = Mock()
    tests.generate.return_value = [Case("5", "5", "positive")]
    generator = Mock()
    generator.generate.return_value = "print(0)"
    repair = Mock()
    repair.repair.return_value = "print(input())"
    executor = Mock()
    executor.execute.side_effect = [
        ExecutionResult(ExecutionStatus.SUCCESS, stdout="0"),
        ExecutionResult(ExecutionStatus.SUCCESS, stdout="5")
    ]
    solver = GraphSolver(
        generator, repair, Evaluator(executor), WorkspaceManager(str(tmp_path))
    )
    return CodingPipeline(tests, solver)


@pytest.fixture
def workflow(pipeline):
    saver = InMemorySaver(serde=checkpoint_serializer())
    return CheckpointedPipeline(pipeline, saver, "mock-model")


def test_test_review_and_rejection(workflow, pipeline):
    thread = uuid4()
    review = workflow.start(thread, "Echo", num_tests=1)
    assert isinstance(review, PendingReview)
    assert review.kind == "tests"
    assert review.test_cases == [Case("5", "5", "positive")]
    assert review.attempt == 0
    pipeline.test_generator.generate.assert_called_once_with("Echo", 1)
    completed = workflow.resume(review, False)
    assert isinstance(completed, CompletedRun)
    assert completed.result.status == "tests_rejected"
    assert completed.result.solver_result is None
    pipeline.solver.generator.generate.assert_not_called()
    pipeline.solver.evaluator.executor.execute.assert_not_called()


def test_code_requires_explicit_decision(workflow, pipeline):
    review = workflow.start(uuid4(), "Echo")
    code = workflow.resume(review, True)
    assert (code.kind, code.attempt, code.code) == ("code", 1, "print(0)")
    for invalid in ("RUN", "false", 1, None, {}):
        with pytest.raises(ValueError, match="boolean"):
            workflow.resume(code, invalid)
    with pytest.raises(ValueError, match="changed"):
        workflow.resume(review, True)
    with pytest.raises(ValueError, match="changed"):
        workflow.resume(replace(code, code="different"), True)
    assert workflow.pending(code.thread_id) == code
    result = workflow.resume(code, False).result
    assert result.status == "rejected"
    assert result.solver_result.attempts[0].report is None
    pipeline.solver.evaluator.executor.execute.assert_not_called()
    with pytest.raises(ValueError, match="not waiting"):
        workflow.resume(code, True)


def test_repairs_require_new_approval(workflow, pipeline):
    tests = workflow.start(uuid4(), "Echo")
    first = workflow.resume(tests, True)
    repair = workflow.resume(first, True)
    assert (repair.kind, repair.attempt, repair.code) == ("code", 2, "print(input())")
    with pytest.raises(ValueError, match="changed"):
        workflow.resume(first, True)
    result = workflow.resume(repair, False).result
    assert result.status == "rejected"
    assert [a.score for a in result.solver_result.attempts] == [0.0, None]
    pipeline.solver.evaluator.executor.execute.assert_called_once()
    pipeline.solver.repair_agent.repair.assert_called_once()


def test_thread_isolation_and_settings(workflow, pipeline):
    thread = uuid4()
    with pytest.raises(ValueError, match="Unknown"):
        workflow.pending(thread)
    first = workflow.start(thread, "First")
    second = workflow.start(uuid4(), "Second")
    with pytest.raises(ValueError, match="already exists"):
        workflow.start(thread, "Overwrite")
    workflow.resume(second, False)
    assert workflow.pending(thread) == first
    pipeline.solver.patience += 1
    with pytest.raises(ValueError, match="settings"):
        workflow.resume(first, True)
    pipeline.solver.generator.generate.assert_not_called()


@pytest.mark.parametrize(("problem", "count"), [("", 1), ("Echo", 0), ("Echo", 11)])
def test_invalid_input(workflow, pipeline, problem, count):
    with pytest.raises(ValueError):
        workflow.start(uuid4(), problem, count)
    pipeline.test_generator.generate.assert_not_called()


@pytest.mark.parametrize("stage", ["tests", "code"])
def test_failed_generation_finishes_without_exposing_error(workflow, pipeline, stage):
    error = RuntimeError("sensitive request details")
    if stage == "tests":
        pipeline.test_generator.generate.side_effect = error
    else:
        pipeline.solver.generator.generate.side_effect = error
    step = workflow.start(uuid4(), "Echo")
    if stage == "code":
        step = workflow.resume(step, True)
    assert step.result.status == "system_error"
    assert "sensitive" not in json.dumps(step.result.to_dict())
    pipeline.solver.evaluator.executor.execute.assert_not_called()


@pytest.mark.parametrize("pause", ["PAUSE", EOFError(), KeyboardInterrupt()])
def test_cli_pause_and_reopen(workflow, pipeline, monkeypatch, capsys, pause):
    thread = uuid4()
    monkeypatch.setattr("builtins.input", Mock(side_effect=[pause]))
    assert run_reviews(workflow, thread, "Echo") is None
    assert f"--resume {thread}" in capsys.readouterr().out
    monkeypatch.setattr("builtins.input", Mock(side_effect=["APPROVE", "PAUSE"]))
    assert run_reviews(workflow, thread, None) is None
    assert "print(0)" in capsys.readouterr().out
    monkeypatch.setattr("builtins.input", Mock(side_effect=["RUN", "RUN"]))
    completed = run_reviews(workflow, thread, None)
    assert completed.result.success
    pipeline.test_generator.generate.assert_called_once()
    pipeline.solver.generator.generate.assert_called_once()
    assert pipeline.solver.evaluator.executor.execute.call_count == 2


@pytest.mark.skipif(os.getenv("RUN_DB_TESTS") != "1", reason="PostgreSQL disabled")
def test_postgres_reopen_after_every_approval(pipeline):
    thread = uuid4()

    def reopen(saver):
        return CheckpointedPipeline(pipeline, saver, "mock-model")

    try:
        with postgres_checkpointer(thread) as saver:
            tests = reopen(saver).start(thread, "Echo", 1)
            with pytest.raises(ValueError, match="already open"):
                with postgres_checkpointer(thread):
                    pytest.fail("Concurrent review must be blocked")

        with postgres_checkpointer(thread) as saver:
            graph = reopen(saver)
            assert graph.pending(thread) == tests
            code = graph.resume(tests, True)
            assert code.kind == "code"
            pipeline.solver.evaluator.executor.execute.assert_not_called()

        with postgres_checkpointer(thread) as saver:
            graph = reopen(saver)
            assert graph.pending(thread) == code
            repair = graph.resume(code, True)
            assert repair.attempt == 2

        with postgres_checkpointer(thread) as saver:
            graph = reopen(saver)
            assert graph.pending(thread) == repair
            completed = graph.resume(repair, True)
            assert completed.thread_id == thread
            assert completed.result.success
            solution = completed.result.solver_result
            assert [a.score for a in solution.attempts] == [0.0, 100.0]
            assert solution.attempts[0].report.results[0].verdict is Verdict.WA
            assert solution.final_code == "print(input())"
            json.dumps(completed.result.to_dict())

        with postgres_checkpointer(thread) as saver:
            with pytest.raises(ValueError, match="not waiting"):
                reopen(saver).pending(thread)
        pipeline.test_generator.generate.assert_called_once()
        pipeline.solver.generator.generate.assert_called_once()
        pipeline.solver.repair_agent.repair.assert_called_once()
        assert pipeline.solver.evaluator.executor.execute.call_count == 2
    finally:
        with postgres_checkpointer(thread) as saver:
            saver.delete_thread(str(thread))
