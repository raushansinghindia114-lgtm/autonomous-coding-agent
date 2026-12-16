
from dataclasses import dataclass, field
from collections.abc import Callable
from time import perf_counter

from src.agents.test_generator_agent import TestGeneratorAgent
from src.orchestration.graph_solver import GraphSolver
from src.orchestration.models import SolverResult
from src.evaluation.models import TestCase
from src.observability.usage import summarize


@dataclass
class PipelineResult:

    problem: str
    status: str

    test_cases: list[TestCase] = field(
        default_factory=list
    )

    solver_result: SolverResult | None = None

    message: str = ""
    execution_time: float = 0.0
    llm_calls: list[dict] = field(default_factory=list)

    @property
    def usage(self) -> dict:
        return summarize(self.llm_calls)

    @property
    def success(self) -> bool:

        return (
            self.solver_result is not None
            and self.solver_result.success
        )

    def to_dict(self) -> dict:

        return {
            "problem": self.problem,
            "status": self.status,
            "success": self.success,
            "message": self.message,
            "execution_time": self.execution_time,
            "usage": self.usage,

            "test_cases": [
                {
                    "name": case.name,
                    "input_data": case.input_data,
                    "expected_output": case.expected_output
                }
                for case in self.test_cases
            ],

            "solver_result": (
                self.solver_result.to_dict()
                if self.solver_result is not None
                else None
            )
        }


class CodingPipeline:

    def __init__(
        self,
        test_generator: TestGeneratorAgent,
        solver: GraphSolver
    ):

        self.test_generator = test_generator
        self.solver = solver

    @staticmethod
    def validate_request(problem: str, num_tests: int):

        if not problem.strip():
            raise ValueError("Problem cannot be empty")

        if not 1 <= num_tests <= 10:
            raise ValueError("Number of tests must be 1-10")

    def run(
        self,
        problem: str,
        approve_tests: Callable[[list[TestCase]], bool],
        approve_code: Callable[[str], bool],
        num_tests: int = 6
    ) -> PipelineResult:

        self.validate_request(problem, num_tests)
        start = perf_counter()

        result = PipelineResult(
            problem=problem,
            status="running"
        )

        try:

            result.test_cases = self.test_generator.generate(
                problem,
                num_tests
            )

            if not approve_tests(result.test_cases):

                result.status = "tests_rejected"
                result.message = "Generated tests rejected"

                return result

            result.solver_result = self.solver.solve(
                problem,
                result.test_cases,
                approve_code
            )

            result.status = (
                result.solver_result.status.value
            )

            result.message = (
                result.solver_result.message
            )

        except Exception as e:

            result.status = "system_error"
            result.message = str(e)

        finally:

            result.execution_time = (
                perf_counter() - start
            )

        return result
