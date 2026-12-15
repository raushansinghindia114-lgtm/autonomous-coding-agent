
import pytest

from unittest.mock import Mock

from src.orchestration.graph_solver import GraphSolver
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
    evaluator = Mock()

    generator.generate.return_value = "print(30)"

    solver = GraphSolver(
        generator=generator,
        repair_agent=Mock(),
        evaluator=evaluator,
        workspace_manager=WorkspaceManager(str(tmp_path)),
        max_repairs=0
    )

    return solver, generator, evaluator


@pytest.fixture
def repair_setup(tmp_path):

    generator = Mock()
    repair = Mock()
    evaluator = Mock()

    generator.generate.return_value = "print(40)"
    repair.repair.return_value = "print(30)"

    solver = GraphSolver(
        generator=generator,
        repair_agent=repair,
        evaluator=evaluator,
        workspace_manager=WorkspaceManager(str(tmp_path)),
        max_repairs=2
    )

    return solver, generator, repair, evaluator


def solve(solver, approve=lambda code: True):

    return solver.solve(
        "Add two integers",
        [Case("10 20", "30")],
        approve
    )


def test_graph_success(setup):

    solver, generator, evaluator = setup

    evaluator.evaluate.return_value = make_report(Verdict.AC)

    result = solve(solver)

    assert result.success
    assert len(result.attempts) == 1


def test_wrong_answer(setup):

    solver, generator, evaluator = setup

    evaluator.evaluate.return_value = make_report(Verdict.WA)

    result = solve(solver)

    assert result.status == SolverStatus.MAX_ATTEMPTS
    assert len(result.attempts) == 1


def test_syntax_error(setup):

    solver, generator, evaluator = setup

    generator.generate.side_effect = InvalidGeneratedCode(
        "def invalid(",
        "Syntax error"
    )

    result = solve(solver)

    assert result.status == SolverStatus.MAX_ATTEMPTS
    assert result.attempts[0].error == "Syntax error"

    evaluator.evaluate.assert_not_called()


def test_rejected_code(setup):

    solver, generator, evaluator = setup

    result = solve(
        solver,
        approve=lambda code: False
    )

    assert result.status == SolverStatus.REJECTED

    evaluator.evaluate.assert_not_called()


def test_system_error(setup):

    solver, generator, evaluator = setup

    evaluator.evaluate.return_value = make_report(Verdict.SE)

    result = solve(solver)

    assert result.status == SolverStatus.SYSTEM_ERROR


def test_api_failure(setup):

    solver, generator, evaluator = setup

    generator.generate.side_effect = RuntimeError(
        "API unavailable"
    )

    result = solve(solver)

    assert result.status == SolverStatus.SYSTEM_ERROR

    evaluator.evaluate.assert_not_called()


def test_empty_tests(setup):

    solver, generator, evaluator = setup

    with pytest.raises(ValueError):

        solver.solve(
            "Add two integers",
            [],
            lambda code: True
        )

    generator.generate.assert_not_called()


def test_successful_repair(repair_setup):

    solver, generator, repair, evaluator = repair_setup

    evaluator.evaluate.side_effect = [
        make_report(Verdict.WA),
        make_report(Verdict.AC)
    ]

    result = solve(solver)

    assert result.success
    assert len(result.attempts) == 2
    assert result.final_code == "print(30)"

    generator.generate.assert_called_once()
    repair.repair.assert_called_once()

    feedback = repair.repair.call_args.args[2]

    assert feedback["failed_tests"] == 1


def test_repair_limit(repair_setup):

    solver, generator, repair, evaluator = repair_setup

    repair.repair.side_effect = [
        "print(30)",
        "print(31)"
    ]

    evaluator.evaluate.return_value = make_report(
        Verdict.WA
    )

    result = solve(solver)

    assert result.status == SolverStatus.MAX_ATTEMPTS
    assert len(result.attempts) == 3
    assert repair.repair.call_count == 2
    assert evaluator.evaluate.call_count == 3


def test_syntax_error_recovery(repair_setup):

    solver, generator, repair, evaluator = repair_setup

    generator.generate.side_effect = InvalidGeneratedCode(
        "def invalid(",
        "Syntax error"
    )

    evaluator.evaluate.return_value = make_report(
        Verdict.AC
    )

    result = solve(solver)

    assert result.success
    assert len(result.attempts) == 2
    assert result.attempts[0].report is None
    assert evaluator.evaluate.call_count == 1

    feedback = repair.repair.call_args.args[2]

    assert feedback["error_type"] == "syntax_error"


def test_invalid_repair(repair_setup):

    solver, generator, repair, evaluator = repair_setup

    evaluator.evaluate.side_effect = [
        make_report(Verdict.WA),
        make_report(Verdict.AC)
    ]

    repair.repair.side_effect = [
        InvalidGeneratedCode(
            "def invalid(",
            "Syntax error"
        ),
        "print(30)"
    ]

    result = solve(solver)

    assert result.success
    assert len(result.attempts) == 3
    assert repair.repair.call_count == 2
    assert evaluator.evaluate.call_count == 2


def test_no_repair_on_system_error(repair_setup):

    solver, generator, repair, evaluator = repair_setup

    evaluator.evaluate.return_value = make_report(
        Verdict.SE
    )

    result = solve(solver)

    assert result.status == SolverStatus.SYSTEM_ERROR

    repair.repair.assert_not_called()


def test_repaired_code_rejected(repair_setup):

    solver, generator, repair, evaluator = repair_setup

    evaluator.evaluate.return_value = make_report(
        Verdict.WA
    )

    approve = Mock(side_effect=[True, False])

    result = solve(solver, approve=approve)

    assert result.status == SolverStatus.REJECTED
    assert len(result.attempts) == 2
    assert approve.call_count == 2
    assert evaluator.evaluate.call_count == 1


def make_score_report(passed):

    results = []

    for i in range(3):

        success = i < passed

        results.append(
            CaseResult(
                test_case=Case(str(i), str(i)),
                verdict=Verdict.AC if success else Verdict.WA,
                execution_result=ExecutionResult(
                    status=ExecutionStatus.SUCCESS,
                    stdout=str(i) if success else "wrong"
                )
            )
        )

    return EvaluationReport(results)


def solve_scores(solver):

    return solver.solve(
        "Print the input integer",
        [Case(str(i), str(i)) for i in range(3)],
        lambda code: True
    )


def test_duplicate_code(repair_setup):

    solver, generator, repair, evaluator = repair_setup

    repair.repair.return_value = "print(40)"

    evaluator.evaluate.return_value = make_report(
        Verdict.WA
    )

    result = solve(solver)

    assert result.status == SolverStatus.STALLED
    assert "Duplicate" in result.message
    assert len(result.attempts) == 2
    assert evaluator.evaluate.call_count == 1


def test_best_solution_retained(repair_setup):

    solver, generator, repair, evaluator = repair_setup

    solver.max_repairs = 1

    evaluator.evaluate.side_effect = [
        make_score_report(2),
        make_score_report(1)
    ]

    result = solve_scores(solver)

    assert result.status == SolverStatus.MAX_ATTEMPTS
    assert result.best_attempt.number == 1
    assert result.best_score == pytest.approx(200 / 3)
    assert result.final_code == "print(40)"
    assert result.regression_count == 1


def test_early_stopping(repair_setup):

    solver, generator, repair, evaluator = repair_setup

    solver.max_repairs = 5
    solver.patience = 2

    repair.repair.side_effect = [
        "print(30)",
        "print(31)"
    ]

    evaluator.evaluate.side_effect = [
        make_score_report(2),
        make_score_report(1),
        make_score_report(2)
    ]

    result = solve_scores(solver)

    assert result.status == SolverStatus.STALLED
    assert "No improvement" in result.message
    assert len(result.attempts) == 3
    assert result.best_attempt.number == 1


def test_patience_reset(repair_setup):

    solver, generator, repair, evaluator = repair_setup

    solver.max_repairs = 5
    solver.patience = 2

    repair.repair.side_effect = [
        "print(30)",
        "print(31)",
        "print(32)",
        "print(33)"
    ]

    evaluator.evaluate.side_effect = [
        make_score_report(1),
        make_score_report(1),
        make_score_report(2),
        make_score_report(2),
        make_score_report(3)
    ]

    result = solve_scores(solver)

    assert result.success
    assert len(result.attempts) == 5
    assert result.best_score == 100.0

    assert result.total_time >= 0


def test_no_evaluated_candidate(repair_setup):

    solver, generator, repair, evaluator = repair_setup

    result = solve(
        solver,
        approve=lambda code: False
    )

    assert result.status == SolverStatus.REJECTED
    assert result.best_attempt is None
    assert result.best_score is None
    assert result.final_code == ""
