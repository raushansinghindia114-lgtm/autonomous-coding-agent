import os
from contextlib import nullcontext
from unittest.mock import Mock
from uuid import uuid5

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from src.benchmarks import datasets, runner
from src.benchmarks.__main__ import main, review
from src.benchmarks.datasets import Task
from src.benchmarks.evaluation import BenchmarkTests, FunctionEvaluator
from src.database.checkpoint import checkpoint_serializer, postgres_checkpointer
from src.evaluation.models import Verdict
from src.execution.execution_result import ExecutionResult, ExecutionStatus

TASK = Task("mbpp", 11, "double", "Double a number", "", "assert double(491) == 982")
CODE = "def double(x): return x * 2"


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    llm = Mock(model="fixture-model")
    llm.generate.return_value = CODE
    executor = Mock()
    saver = InMemorySaver(serde=checkpoint_serializer())
    options = dict(tasks={11: TASK}, checkpointer=lambda thread: nullcontext(saver),
                   executor=executor)
    run_id = runner.create_run("mbpp", [11], 1, 1, "optimized", llm.model, 0.2)
    return run_id, llm, executor, options


@pytest.mark.parametrize("decision,expected", [("RUN", True), ("REJECT", False),
                                               ("yes", None), ("PAUSE", None)])
def test_cli_approval(decision, expected, monkeypatch):
    monkeypatch.setattr("builtins.input", lambda _: decision)
    assert review(TASK, 1, Mock(attempt=1, code=CODE)) is expected


def test_pause_resume_rejection_and_no_replay(setup):
    run_id, llm, executor, options = setup
    approve = Mock(side_effect=[None, False])
    prepared = runner.run(run_id, llm, 0.2, approve, prepare_only=True, **options)
    assert prepared["summary"]["finished"] == 0
    approve.assert_not_called()
    paused = runner.run(run_id, llm, 0.2, approve, **options)
    assert paused["summary"]["first_pass"] == {}
    final = runner.run(run_id, llm, 0.2, approve, **options)
    assert final["summary"]["status_counts"] == {"rejected": 1}
    assert final["summary"]["first_pass"] == {}
    assert runner.run(run_id, llm, 0.2, approve, **options) == final
    assert approve.call_count == 2
    executor.execute.assert_not_called()
    llm.generate.assert_called_once()
    main(["report", str(run_id)])
    assert (runner.run_path(run_id) / "report.json").exists()


def test_repair_no_feedback_leak_and_fresh_approval(setup):
    run_id, llm, executor, options = setup
    llm.generate.side_effect = ["def double(x): return x", CODE]
    executor.execute.return_value = ExecutionResult(
        ExecutionStatus.RUNTIME_ERROR, stderr="AssertionError: 491 secret"
    )
    approve = Mock(side_effect=[True, False])
    report = runner.run(run_id, llm, 0.2, approve, **options)
    assert report["summary"]["first_pass"] == {"pass@1": 0}
    assert report["summary"]["final_success_rate"] is None
    executor.execute.assert_called_once()
    assert approve.call_count == 2
    assert "491" not in llm.generate.call_args.args[0]
    assert "wrong_answer" in llm.generate.call_args.args[0]


def test_invalid_entry_rejected_before_docker(setup):
    run_id, llm, executor, options = setup
    llm.generate.side_effect = ["def other(): pass", "def another(): pass"]
    result = runner.run(run_id, llm, 0.2, Mock(), **options)["summary"]
    assert result["status_counts"] == {"max_attempts": 1}
    assert result["first_pass"] == {"pass@1": 0}
    executor.execute.assert_not_called()


def test_bad_settings_and_provider_failure(setup):
    run_id, llm, executor, options = setup
    with pytest.raises(ValueError):
        runner.run(run_id, llm, 0.3, Mock(), **options)
    for numbers in ([10], [511], [], [11, 11]):
        with pytest.raises(ValueError):
            runner.create_run("mbpp", numbers, 1, 0, "baseline", llm.model, 0.2)
    llm.generate.side_effect = RuntimeError("private")
    result = runner.run(run_id, llm, 0.2, Mock(), **options)["summary"]
    assert result["first_pass"] == {}
    assert result["status_counts"] == {"system_error": 1}
    assert "private" not in str(result)


def test_independent_samples_and_terminal_recovery(setup):
    _, llm, executor, options = setup
    run_id = runner.create_run("mbpp", [11], 2, 0, "baseline", llm.model, 0.2)
    executor.execute.return_value = ExecutionResult(
        ExecutionStatus.RUNTIME_ERROR, stderr="AssertionError"
    )
    approve = Mock(return_value=True)
    report = runner.run(run_id, llm, 0.2, approve, **options)
    assert report["summary"]["first_pass"] == {"pass@1": 0.0, "pass@2": 0.0}
    assert executor.execute.call_count == llm.generate.call_count == approve.call_count == 2
    # Simulate a process exit between committing the graph and writing its JSON.
    sample = runner.run_path(run_id) / "sample-011-002.json"
    sample.rename(sample.with_suffix(".backup"))
    assert runner.run(run_id, llm, 0.2, approve, **options) == report
    assert executor.execute.call_count == llm.generate.call_count == approve.call_count == 2


def test_suite_declined_before_live_client(setup, monkeypatch):
    create = Mock()
    monkeypatch.setattr("src.llm.gemini_client.GeminiClient", create)
    monkeypatch.setattr("src.benchmarks.__main__.load", lambda _: {11: TASK})
    monkeypatch.setattr("builtins.input", lambda _: "no")
    main(["run", "mbpp"])
    create.assert_not_called()


@pytest.mark.parametrize("status,verdict", [
    (ExecutionStatus.SUCCESS, Verdict.WA),
    (ExecutionStatus.RUNTIME_ERROR, Verdict.RE),
    (ExecutionStatus.TIMEOUT, Verdict.TLE),
    (ExecutionStatus.OUTPUT_LIMIT_EXCEEDED, Verdict.OLE),
    (ExecutionStatus.SYSTEM_ERROR, Verdict.SE)
])
def test_error_mapping_and_early_exit(tmp_path, status, verdict):
    (tmp_path / "solution.py").write_text("raise SystemExit(0)", encoding="utf-8")
    executor = Mock()
    executor.execute.return_value = ExecutionResult(status, stdout="passed", stderr="secret")
    cases = BenchmarkTests(TASK).generate(TASK.problem, 1)
    report = FunctionEvaluator(TASK, executor).evaluate(tmp_path, cases)
    assert report.results[0].verdict == verdict
    assert "secret" not in str(report.to_dict())


@pytest.mark.skipif(
    os.getenv("RUN_DB_TESTS") != "1" or os.getenv("RUN_DOCKER_TESTS") != "1",
    reason="Requires Docker and PostgreSQL"
)
@pytest.mark.parametrize(("name", "number", "fixed_code"), [
    ("humaneval", 0,
     "def has_close_elements(numbers, threshold):\n"
     "    s = sorted(numbers)\n"
     "    return any(b-a < threshold for a,b in zip(s,s[1:]))"),
    ("mbpp", 11,
     "def remove_Occ(s, c):\n"
     "    return ''.join(ch for i,ch in enumerate(s) if i not in (s.find(c), s.rfind(c)))")
])
def test_official_docker_fixture(tmp_path, monkeypatch, name, number, fixed_code):
    # Only fixed test programs. Never fetch completions from Gemini here.
    if not (datasets.DATA / datasets.SOURCES[name].filename).exists():
        pytest.skip("Fetch official data first")
    task = datasets.load(name)[number]
    monkeypatch.chdir(tmp_path)
    llm = Mock(model="fixed-fixture")
    llm.generate.side_effect = [f"def {task.entry}(*args): return None", fixed_code]
    run_id = runner.create_run(name, [number], 1, 1, "optimized", llm.model, 0.2)
    thread = uuid5(run_id, f"{task.key}/1")
    approve = Mock(side_effect=[True, True])
    try:
        runner.run(run_id, llm, 0.2, approve, prepare_only=True, tasks={number: task})
        assert approve.call_count == 0
        report = runner.run(run_id, llm, 0.2, approve, tasks={number: task})
        assert report["summary"]["first_pass"] == {"pass@1": 0}
        assert report["summary"]["recovered_by_repair"] == 1
        assert report["summary"]["final_success_rate"] == 1
        assert approve.call_count == 2
        assert llm.generate.call_count == 2
        with postgres_checkpointer(thread) as saver:
            graph = runner.workflow_for(task, report["spec"], llm, saver, Mock())
            restored = graph.restore(thread)
            assert restored.result.success
        print(name, report["summary"]["evaluation_seconds"])
    finally:
        with postgres_checkpointer(thread) as saver:
            saver.delete_thread(str(thread))
