
import pytest

from src.prompts.debugging_prompt import (
    build_debugging_prompt,
    build_evaluation_feedback
)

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


def make_result(verdict, stdout=""):

    status = (
        ExecutionStatus.SYSTEM_ERROR
        if verdict == Verdict.SE
        else ExecutionStatus.SUCCESS
    )

    return CaseResult(
        test_case=Case("-10 5", "-5"),
        verdict=verdict,
        execution_result=ExecutionResult(
            status=status,
            stdout=stdout
        )
    )


def test_debugging_prompt():

    prompt = build_debugging_prompt(
        "Add two integers",
        "print(abs(a+b))",
        {"actual_output": "5", "expected_output": "-5"}
    )

    assert "Add two integers" in prompt
    assert "print(abs(a+b))" in prompt
    assert "expected_output" in prompt
    assert "wrong_answer" not in prompt
    assert "corrected Python source code" in prompt


def test_syntax_error_feedback():

    prompt = build_debugging_prompt(
        "Implement addition",
        "def add(a,b)",
        {"error": "SyntaxError: expected ':'"}
    )

    assert "SyntaxError" in prompt


def test_failed_case_feedback():

    report = EvaluationReport([
        make_result(Verdict.AC, "-5"),
        make_result(Verdict.WA, "5")
    ])

    feedback = build_evaluation_feedback(report)

    assert feedback["total_tests"] == 2
    assert feedback["passed_tests"] == 1
    assert feedback["pass_percentage"] == 50.0
    assert len(feedback["failures"]) == 1
    assert feedback["failures"][0]["actual_output"] == "5"


def test_feedback_limit():

    report = EvaluationReport([
        make_result(Verdict.WA, "A" * 5000)
        for _ in range(10)
    ])

    feedback = build_evaluation_feedback(report)

    assert len(feedback["failures"]) == 5
    assert len(feedback["failures"][0]["actual_output"]) == 2000


def test_system_error():

    report = EvaluationReport([
        make_result(Verdict.SE)
    ])

    with pytest.raises(ValueError):
        build_evaluation_feedback(report)
