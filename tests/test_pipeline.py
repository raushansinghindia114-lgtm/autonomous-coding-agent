
import json
import pytest

from unittest.mock import Mock

from src.orchestration.pipeline import CodingPipeline

from src.orchestration.models import (
    SolverResult,
    SolverStatus
)

from src.orchestration.graph_solver import GraphSolver

from src.agents.code_generator import CodeGenerator
from src.agents.code_repair_agent import CodeRepairAgent
from src.agents.test_generator_agent import TestGeneratorAgent as CaseGenerator

from src.evaluation.models import TestCase as Case
from src.evaluation.evaluator import TestCaseEvaluator as Evaluator

from src.execution.execution_result import (
    ExecutionResult,
    ExecutionStatus
)

from src.utils.workspace_manager import WorkspaceManager


@pytest.fixture
def setup():

    test_generator = Mock()
    solver = Mock()

    test_generator.generate.return_value = [
        Case("10 20", "30")
    ]

    solver.solve.return_value = SolverResult(
        status=SolverStatus.ACCEPTED,
        message="All tests passed"
    )

    pipeline = CodingPipeline(
        test_generator,
        solver
    )

    return pipeline, test_generator, solver


def run(pipeline):

    return pipeline.run(
        "Add two integers",
        lambda cases: True,
        lambda code: True
    )


def test_pipeline_success(setup):

    pipeline, generator, solver = setup

    result = run(pipeline)

    assert result.success
    assert result.status == "accepted"
    assert len(result.test_cases) == 1

    generator.generate.assert_called_once()
    solver.solve.assert_called_once()


def test_rejected_tests(setup):

    pipeline, generator, solver = setup

    result = pipeline.run(
        "Add two integers",
        lambda cases: False,
        lambda code: True
    )

    assert result.status == "tests_rejected"
    assert not result.success

    solver.solve.assert_not_called()


def test_test_generation_failure(setup):

    pipeline, generator, solver = setup

    generator.generate.side_effect = RuntimeError(
        "API unavailable"
    )

    result = run(pipeline)

    assert result.status == "system_error"
    assert "API unavailable" in result.message

    solver.solve.assert_not_called()


def test_review_failure(setup):

    pipeline, generator, solver = setup

    approve = Mock(
        side_effect=RuntimeError("Review failed")
    )

    result = pipeline.run(
        "Add two integers",
        approve,
        lambda code: True
    )

    assert result.status == "system_error"

    solver.solve.assert_not_called()


def test_solver_failure(setup):

    pipeline, generator, solver = setup

    solver.solve.side_effect = RuntimeError(
        "Graph failed"
    )

    result = run(pipeline)

    assert result.status == "system_error"
    assert not result.success


def test_empty_problem(setup):

    pipeline, generator, solver = setup

    with pytest.raises(ValueError):

        pipeline.run(
            "",
            lambda cases: True,
            lambda code: True
        )

    generator.generate.assert_not_called()


def test_invalid_test_count(setup):

    pipeline, generator, solver = setup

    with pytest.raises(ValueError):

        pipeline.run(
            "Add two integers",
            lambda cases: True,
            lambda code: True,
            num_tests=0
        )

    generator.generate.assert_not_called()


def test_complete_integration(tmp_path):

    llm = Mock()

    llm.generate.side_effect = [

        json.dumps([
            {
                "name": "Positive",
                "input_data": "10 20",
                "expected_output": "30"
            },
            {
                "name": "Negative",
                "input_data": "-10 5",
                "expected_output": "-5"
            }
        ]),

        "a,b=map(int,input().split())\nprint(abs(a+b))",

        "a,b=map(int,input().split())\nprint(a+b)"
    ]

    executor = Mock()

    executor.execute.side_effect = [

        ExecutionResult(
            status=ExecutionStatus.SUCCESS,
            stdout="30"
        ),

        ExecutionResult(
            status=ExecutionStatus.SUCCESS,
            stdout="5"
        ),

        ExecutionResult(
            status=ExecutionStatus.SUCCESS,
            stdout="30"
        ),

        ExecutionResult(
            status=ExecutionStatus.SUCCESS,
            stdout="-5"
        )
    ]

    solver = GraphSolver(
        generator=CodeGenerator(llm),
        repair_agent=CodeRepairAgent(llm),
        evaluator=Evaluator(executor),
        workspace_manager=WorkspaceManager(str(tmp_path)),
        max_repairs=2
    )

    pipeline = CodingPipeline(
        CaseGenerator(llm),
        solver
    )

    result = pipeline.run(
        "Read two integers and print their sum.",
        lambda cases: True,
        lambda code: True,
        num_tests=2
    )

    assert result.success

    solution = result.solver_result

    assert len(solution.attempts) == 2
    assert solution.attempts[0].score == 50.0
    assert solution.best_score == 100.0

    assert llm.generate.call_count == 3
    assert executor.execute.call_count == 4

    json.dumps(result.to_dict())
