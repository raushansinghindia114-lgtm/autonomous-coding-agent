import pytest
from unittest.mock import Mock

from src.execution.docker_executor import DockerExecutor
from src.execution.execution_result import (
    ExecutionResult,
    ExecutionStatus
)

from src.evaluation.evaluator import (
    TestCaseEvaluator as Evaluator
)

from src.evaluation.models import (
    TestCase as Case,
    Verdict
)


@pytest.mark.parametrize("status,stdout,verdict", [
    (ExecutionStatus.SUCCESS, "30\n", Verdict.AC),
    (ExecutionStatus.SUCCESS, "40\n", Verdict.WA),
    (ExecutionStatus.RUNTIME_ERROR, "", Verdict.RE),
    (ExecutionStatus.TIMEOUT, "", Verdict.TLE),
    (ExecutionStatus.OUTPUT_LIMIT_EXCEEDED, "", Verdict.OLE),
    (ExecutionStatus.SYSTEM_ERROR, "", Verdict.SE)
])
def test_verdict(status, stdout, verdict, tmp_path):

    executor = Mock(spec=DockerExecutor)

    executor.execute.return_value = ExecutionResult(
        status=status,
        stdout=stdout
    )

    evaluator = Evaluator(executor)

    test_case = Case(
        input_data="10 20\n",
        expected_output="30"
    )

    result = evaluator.evaluate_test_case(
        tmp_path, test_case
    )

    assert result.verdict == verdict

    executor.execute.assert_called_once_with(
        tmp_path,
        stdin="10 20\n"
    )


def test_output_normalization():
    normalize = Evaluator.normalize_output

    assert normalize("30 \n\n") == "30"
    assert normalize("10  20") == "10  20"
    assert normalize(" 30") == " 30"


def test_evaluation_report(tmp_path):

    executor = Mock(spec=DockerExecutor)

    executor.execute.side_effect = [
        ExecutionResult(
            status=ExecutionStatus.SUCCESS,
            stdout="30"
        ),
        ExecutionResult(
            status=ExecutionStatus.SUCCESS,
            stdout="5"
        )
    ]

    evaluator = Evaluator(executor)

    test_cases = [
        Case("10 20\n", "30"),
        Case("-10 5\n", "-5")
    ]

    report = evaluator.evaluate(
        tmp_path, test_cases
    )

    assert report.total_tests == 2
    assert report.passed_tests == 1
    assert report.failed_tests == 1
    assert report.pass_percentage == 50.0
    assert not report.all_passed
    assert report.to_dict()["passed_tests"] == 1


def test_empty_test_cases(tmp_path):

    executor = Mock(spec=DockerExecutor)
    evaluator = Evaluator(executor)

    with pytest.raises(ValueError):
        evaluator.evaluate(tmp_path, [])

    executor.execute.assert_not_called()