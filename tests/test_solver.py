
import pytest

from unittest.mock import Mock

from src.orchestration.solver import AutonomousSolver
from src.orchestration.models import SolverStatus

from src.utils.workspace_manager import WorkspaceManager
from src.utils.exceptions import InvalidGeneratedCode

from src.evaluation.models import (
    TestCase as Case,
    TestCaseResult as CaseResult,
    EvaluationReport,
    Verdict
)

from src.execution.execution_result import (
    ExecutionResult,
    ExecutionStatus
)


def make_report(verdict):

    status = (
        ExecutionStatus.SYSTEM_ERROR
        if verdict == Verdict.SE
        else ExecutionStatus.SUCCESS
    )

    return EvaluationReport([
        CaseResult(
            test_case=Case("10 20", "30"),
            verdict=verdict,
            execution_result=ExecutionResult(
                status=status,
                stdout="30" if verdict == Verdict.AC else "40"
            )
        )
    ])


@pytest.fixture
def setup(tmp_path):

    generator = Mock()
    repair = Mock()
    evaluator = Mock()

    generator.generate.return_value = "print(40)"
    repair.repair.return_value = "print(30)"

    solver = AutonomousSolver(
        generator,
        repair,
        evaluator,
        WorkspaceManager(str(tmp_path)),
        max_repairs=2
    )

    return solver, generator, repair, evaluator


def solve(solver):

    return solver.solve(
        "Add two integers",
        [Case("10 20", "30")],
        lambda code: True
    )


def test_initial_success(setup):

    solver, generator, repair, evaluator = setup

    evaluator.evaluate.return_value = make_report(Verdict.AC)

    result = solve(solver)

    assert result.success
    assert len(result.attempts) == 1

    repair.repair.assert_not_called()


def test_successful_repair(setup):

    solver, generator, repair, evaluator = setup

    evaluator.evaluate.side_effect = [
        make_report(Verdict.WA),
        make_report(Verdict.AC)
    ]

    result = solve(solver)

    assert result.success
    assert len(result.attempts) == 2

    repair.repair.assert_called_once()


def test_max_attempts(setup):

    solver, generator, repair, evaluator = setup

    evaluator.evaluate.return_value = make_report(Verdict.WA)

    result = solve(solver)

    assert result.status == SolverStatus.MAX_ATTEMPTS
    assert len(result.attempts) == 3
    assert repair.repair.call_count == 2


def test_system_error(setup):

    solver, generator, repair, evaluator = setup

    evaluator.evaluate.return_value = make_report(Verdict.SE)

    result = solve(solver)

    assert result.status == SolverStatus.SYSTEM_ERROR

    repair.repair.assert_not_called()


def test_rejected_code(setup):

    solver, generator, repair, evaluator = setup

    result = solver.solve(
        "Add two integers",
        [Case("10 20", "30")],
        lambda code: False
    )

    assert result.status == SolverStatus.REJECTED

    evaluator.evaluate.assert_not_called()


def test_syntax_error_recovery(setup):

    solver, generator, repair, evaluator = setup

    generator.generate.side_effect = InvalidGeneratedCode(
        "def invalid(",
        "Syntax error"
    )

    evaluator.evaluate.return_value = make_report(Verdict.AC)

    result = solve(solver)

    assert result.success
    assert len(result.attempts) == 2
    assert result.attempts[0].report is None
    assert evaluator.evaluate.call_count == 1


def test_invalid_repair_retried(setup):

    solver, generator, repair, evaluator = setup

    evaluator.evaluate.side_effect = [
        make_report(Verdict.WA),
        make_report(Verdict.AC)
    ]

    repair.repair.side_effect = [
        InvalidGeneratedCode("def invalid(", "Syntax error"),
        "print(30)"
    ]

    result = solve(solver)

    assert result.success
    assert len(result.attempts) == 3
    assert repair.repair.call_count == 2


def test_api_failure(setup):

    solver, generator, repair, evaluator = setup

    generator.generate.side_effect = RuntimeError(
        "API unavailable"
    )

    result = solve(solver)

    assert result.status == SolverStatus.SYSTEM_ERROR

    evaluator.evaluate.assert_not_called()


def test_empty_tests(setup):

    solver, generator, repair, evaluator = setup

    with pytest.raises(ValueError):

        solver.solve(
            "Add two integers",
            [],
            lambda code: True
        )

    generator.generate.assert_not_called()
