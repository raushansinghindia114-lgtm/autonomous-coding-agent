
from pathlib import Path

from src.execution.docker_executor import DockerExecutor
from src.execution.execution_result import (
    ExecutionResult,
    ExecutionStatus
)

from src.evaluation.models import (
    TestCase,
    TestCaseResult,
    EvaluationReport,
    Verdict
)


class TestCaseEvaluator:

    def __init__(self, executor: DockerExecutor):
        self.executor = executor

    @staticmethod
    def normalize_output(output: str) -> str:

        lines = output.splitlines()

        return "\n".join(
            line.rstrip() for line in lines
        ).rstrip("\n")

    def _get_verdict(
        self,
        test_case: TestCase,
        result: ExecutionResult
    ) -> Verdict:

        status_mapping = {
            ExecutionStatus.RUNTIME_ERROR: Verdict.RE,
            ExecutionStatus.TIMEOUT: Verdict.TLE,
            ExecutionStatus.OUTPUT_LIMIT_EXCEEDED: Verdict.OLE,
            ExecutionStatus.SYSTEM_ERROR: Verdict.SE
        }

        if result.status != ExecutionStatus.SUCCESS:
            return status_mapping[result.status]

        actual = self.normalize_output(result.stdout)

        expected = self.normalize_output(
            test_case.expected_output
        )

        if actual == expected:
            return Verdict.AC

        return Verdict.WA

    def evaluate_test_case(
        self,
        workspace: Path,
        test_case: TestCase
    ) -> TestCaseResult:

        result = self.executor.execute(
            workspace,
            stdin=test_case.input_data
        )

        verdict = self._get_verdict(
            test_case,
            result
        )

        return TestCaseResult(
            test_case=test_case,
            verdict=verdict,
            execution_result=result
        )

    def evaluate(
        self,
        workspace: Path,
        test_cases: list[TestCase]
    ) -> EvaluationReport:

        if not test_cases:
            raise ValueError("Test cases cannot be empty")

        results = []

        for test_case in test_cases:

            result = self.evaluate_test_case(
                workspace,
                test_case
            )

            results.append(result)

        return EvaluationReport(results=results)
