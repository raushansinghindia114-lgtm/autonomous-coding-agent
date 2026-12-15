
from collections.abc import Callable

from src.agents.code_generator import CodeGenerator
from src.agents.code_repair_agent import CodeRepairAgent

from src.evaluation.evaluator import TestCaseEvaluator
from src.evaluation.models import TestCase, Verdict

from src.prompts.debugging_prompt import (
    build_evaluation_feedback
)

from src.utils.workspace_manager import WorkspaceManager
from src.utils.exceptions import InvalidGeneratedCode

from src.orchestration.models import (
    Attempt,
    SolverResult,
    SolverStatus
)


class AutonomousSolver:

    def __init__(
        self,
        generator: CodeGenerator,
        repair_agent: CodeRepairAgent,
        evaluator: TestCaseEvaluator,
        workspace_manager: WorkspaceManager,
        max_repairs: int = 2
    ):

        if max_repairs < 0:
            raise ValueError("Invalid repair limit")

        self.generator = generator
        self.repair_agent = repair_agent
        self.evaluator = evaluator
        self.workspace_manager = workspace_manager
        self.max_repairs = max_repairs

    def solve(
        self,
        problem: str,
        test_cases: list[TestCase],
        approve_code: Callable[[str], bool]
    ) -> SolverResult:

        if not problem.strip():
            raise ValueError("Problem cannot be empty")

        if not test_cases:
            raise ValueError("Test cases cannot be empty")

        attempts = []
        feedback = {}
        code = ""

        for number in range(1, self.max_repairs + 2):

            try:

                if number == 1:

                    code = self.generator.generate(problem)

                else:

                    code = self.repair_agent.repair(
                        problem,
                        code,
                        feedback
                    )

            except InvalidGeneratedCode as e:

                code = e.code

                attempts.append(
                    Attempt(
                        number=number,
                        code=code,
                        error=str(e)
                    )
                )

                feedback = {
                    "error_type": "syntax_error",
                    "message": str(e)
                }

                continue

            except Exception as e:

                return SolverResult(
                    status=SolverStatus.SYSTEM_ERROR,
                    attempts=attempts,
                    message=str(e)
                )

            if not approve_code(code):

                attempts.append(
                    Attempt(number, code, error="Code rejected")
                )

                return SolverResult(
                    status=SolverStatus.REJECTED,
                    attempts=attempts,
                    message="Code execution rejected"
                )

            try:

                workspace = (
                    self.workspace_manager.create_workspace()
                )

                self.workspace_manager.save_problem(
                    workspace, problem
                )

                self.workspace_manager.save_code(
                    workspace, code
                )

                report = self.evaluator.evaluate(
                    workspace, test_cases
                )

            except Exception as e:

                attempts.append(
                    Attempt(number, code, error=str(e))
                )

                return SolverResult(
                    status=SolverStatus.SYSTEM_ERROR,
                    attempts=attempts,
                    message=str(e)
                )

            attempts.append(
                Attempt(
                    number=number,
                    code=code,
                    report=report
                )
            )

            if any(
                r.verdict == Verdict.SE
                for r in report.results
            ):

                return SolverResult(
                    status=SolverStatus.SYSTEM_ERROR,
                    attempts=attempts,
                    message="Execution infrastructure failed"
                )

            if report.all_passed:

                return SolverResult(
                    status=SolverStatus.ACCEPTED,
                    attempts=attempts,
                    message="All test cases passed"
                )

            feedback = build_evaluation_feedback(report)

        return SolverResult(
            status=SolverStatus.MAX_ATTEMPTS,
            attempts=attempts,
            message="Maximum repair attempts reached"
        )
