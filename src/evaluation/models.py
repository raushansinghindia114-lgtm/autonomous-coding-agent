
from dataclasses import dataclass
from enum import Enum

from src.execution.execution_result import ExecutionResult


class Verdict(str, Enum):

    AC = "accepted"
    WA = "wrong_answer"
    RE = "runtime_error"
    TLE = "time_limit_exceeded"
    OLE = "output_limit_exceeded"
    SE = "system_error"


@dataclass
class TestCase:

    input_data: str
    expected_output: str
    name: str = ""


@dataclass
class TestCaseResult:

    test_case: TestCase
    verdict: Verdict
    execution_result: ExecutionResult

    @property
    def passed(self) -> bool:
        return self.verdict == Verdict.AC

    def to_dict(self) -> dict:

        return {
            "name": self.test_case.name,
            "input": self.test_case.input_data,
            "expected_output": self.test_case.expected_output,
            "verdict": self.verdict.value,
            "execution": self.execution_result.to_dict()
        }


@dataclass
class EvaluationReport:

    results: list[TestCaseResult]

    @property
    def total_tests(self) -> int:
        return len(self.results)

    @property
    def passed_tests(self) -> int:
        return sum(result.passed for result in self.results)

    @property
    def failed_tests(self) -> int:
        return self.total_tests - self.passed_tests

    @property
    def pass_percentage(self) -> float:

        if self.total_tests == 0:
            return 0.0

        return self.passed_tests / self.total_tests * 100

    @property
    def all_passed(self) -> bool:
        return self.total_tests > 0 and self.failed_tests == 0

    def to_dict(self) -> dict:

        return {
            "total_tests": self.total_tests,
            "passed_tests": self.passed_tests,
            "failed_tests": self.failed_tests,
            "pass_percentage": self.pass_percentage,
            "all_passed": self.all_passed,
            "results": [
                result.to_dict()
                for result in self.results
            ]
        }
