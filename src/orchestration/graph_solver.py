
from collections.abc import Callable
from time import perf_counter

from langgraph.graph import StateGraph, START, END
from langgraph.types import interrupt

from src.agents.code_generator import CodeGenerator
from src.agents.code_repair_agent import CodeRepairAgent

from src.evaluation.evaluator import TestCaseEvaluator
from src.evaluation.models import TestCase, Verdict

from src.utils.workspace_manager import WorkspaceManager
from src.utils.exceptions import InvalidGeneratedCode
from src.utils.code_hash import calculate_code_hash

from src.prompts.debugging_prompt import (
    build_evaluation_feedback
)

from src.orchestration.state import SolverState
from src.observability.tracing import observe
from src.observability.usage import track_node

from src.orchestration.models import (
    Attempt,
    SolverResult,
    SolverStatus
)


class GraphSolver:

    def __init__(
        self,
        generator: CodeGenerator,
        repair_agent: CodeRepairAgent,
        evaluator: TestCaseEvaluator,
        workspace_manager: WorkspaceManager,
        max_repairs: int = 2,
        patience: int = 2
    ):

        if max_repairs < 0:
            raise ValueError("Invalid repair limit")

        if patience <= 0:
            raise ValueError("Patience must be positive")

        self.generator = generator
        self.repair_agent = repair_agent
        self.evaluator = evaluator
        self.workspace_manager = workspace_manager

        self.max_repairs = max_repairs
        self.patience = patience

    def _is_duplicate(self, code, attempts):

        current_hash = calculate_code_hash(code)

        return any(
            calculate_code_hash(a.code) == current_hash
            for a in attempts
        )

    def _no_improvement(self, attempts):

        best = -1.0
        stagnant = 0

        for attempt in attempts:

            score = attempt.score

            if score is None:
                continue

            if score > best:
                best = score
                stagnant = 0
            else:
                stagnant += 1

        return stagnant >= self.patience

    def _failure_update(self, state, number, feedback):

        exhausted = number >= state["max_repairs"] + 1

        return {
            "feedback": feedback,
            "status": (
                SolverStatus.MAX_ATTEMPTS
                if exhausted else None
            ),
            "message": (
                "Maximum repair attempts reached"
                if exhausted else "Repair required"
            )
        }

    def _candidate_node(self, state, repair=False):

        number = state["attempt_number"] + 1
        start = perf_counter()
        error = ""

        try:

            if repair:

                code = self.repair_agent.repair(
                    state["problem"],
                    state["code"],
                    state["feedback"]
                )

            else:

                code = self.generator.generate(
                    state["problem"]
                )

        except InvalidGeneratedCode as e:

            code = e.code
            error = str(e)

        except Exception as e:

            return {
                "status": SolverStatus.SYSTEM_ERROR,
                "message": f"Candidate generation failed ({type(e).__name__})"
            }

        elapsed = perf_counter() - start

        update = {
            "code": code,
            "attempt_number": number,
            "report": None,
            "feedback": {},
            "status": None,
            "message": "",
            "generation_time": elapsed
        }

        if self._is_duplicate(code, state["attempts"]):

            update.update({
                "status": SolverStatus.STALLED,
                "message": "Duplicate code detected",
                "attempts": [
                    Attempt(
                        number=number,
                        code=code,
                        error="Duplicate code",
                        generation_time=elapsed
                    )
                ]
            })

            return update

        if error:

            update.update(
                self._failure_update(
                    state,
                    number,
                    {
                        "error_type": "syntax_error",
                        "message": error
                    }
                )
            )

            update["attempts"] = [
                Attempt(
                    number=number,
                    code=code,
                    error=error,
                    generation_time=elapsed
                )
            ]

        return update

    @track_node("generate_code")
    def _generate_node(self, state: SolverState):
        with observe("generate_code"):
            return self._candidate_node(state)

    @track_node("repair_code")
    def _repair_node(self, state: SolverState):
        with observe("repair_code"):
            return self._candidate_node(state, repair=True)

    def _review_node(
        self,
        state: SolverState,
        approve_code: Callable[[str], bool] | None
    ):

        status = SolverStatus.REJECTED
        error = "Code execution rejected"

        if approve_code is None:
            # LangGraph replays this node on resume. Keep it side-effect free.
            if interrupt({"kind": "code", "attempt": state["attempt_number"]}) is True:
                return {}
        else:
            try:
                if approve_code(state["code"]) is True:
                    return {}
            except Exception as e:
                status = SolverStatus.SYSTEM_ERROR
                error = str(e)

        return {
            "status": status,
            "message": error,
            "attempts": [
                Attempt(
                    number=state["attempt_number"],
                    code=state["code"],
                    error=error,
                    generation_time=state["generation_time"]
                )
            ]
        }

    def _evaluate_node(self, state: SolverState):

        number = state["attempt_number"]
        code = state["code"]

        start = perf_counter()

        try:

            workspace = (
                self.workspace_manager.create_workspace()
            )

            self.workspace_manager.save_problem(
                workspace, state["problem"]
            )

            self.workspace_manager.save_code(
                workspace, code
            )

            with observe("evaluate"):
                report = self.evaluator.evaluate(workspace, state["test_cases"])

            attempt = Attempt(
                number=number,
                code=code,
                report=report,
                generation_time=state["generation_time"],
                evaluation_time=perf_counter() - start
            )

            update = {
                "report": report,
                "attempts": [attempt]
            }

            if any(
                r.verdict == Verdict.SE
                for r in report.results
            ):

                update["status"] = SolverStatus.SYSTEM_ERROR
                update["message"] = "Infrastructure failure"

            elif report.all_passed:

                update["status"] = SolverStatus.ACCEPTED
                update["message"] = "All test cases passed"

            else:

                feedback = build_evaluation_feedback(report)

                update.update(
                    self._failure_update(
                        state,
                        number,
                        feedback
                    )
                )

                history = state["attempts"] + [attempt]

                if (
                    update["status"] is None
                    and self._no_improvement(history)
                ):

                    update["status"] = SolverStatus.STALLED
                    update["message"] = (
                        "No improvement across recent attempts"
                    )

            return update

        except Exception as e:

            error = f"Evaluation failed ({type(e).__name__})"
            return {
                "status": SolverStatus.SYSTEM_ERROR,
                "message": error,
                "attempts": [
                    Attempt(
                        number=number,
                        code=code,
                        error=error,
                        generation_time=state["generation_time"],
                        evaluation_time=perf_counter() - start
                    )
                ]
            }

    @staticmethod
    def _route_candidate(state: SolverState):

        if state["status"] is not None:
            return "stop"

        if state["feedback"]:
            return "repair"

        return "review"

    @staticmethod
    def _route_review(state: SolverState):

        if state["status"] is not None:
            return "stop"

        return "evaluate"

    @staticmethod
    def _route_evaluation(state: SolverState):

        if state["status"] is not None:
            return "stop"

        return "repair"

    def add_solver_nodes(
        self,
        builder: StateGraph,
        approve_code: Callable[[str], bool] | None = None
    ):
        """Attach the generation, review, evaluation and repair loop."""

        builder.add_node("generate", self._generate_node)
        builder.add_node("repair", self._repair_node)
        builder.add_node("evaluate", self._evaluate_node)

        def review(state: SolverState):
            return self._review_node(state, approve_code)

        builder.add_node("review", review)

        candidate_routes = {
            "review": "review",
            "repair": "repair",
            "stop": END
        }

        builder.add_conditional_edges(
            "generate",
            self._route_candidate,
            candidate_routes
        )

        builder.add_conditional_edges(
            "repair",
            self._route_candidate,
            candidate_routes
        )

        builder.add_conditional_edges(
            "review",
            self._route_review,
            {
                "evaluate": "evaluate",
                "stop": END
            }
        )

        builder.add_conditional_edges(
            "evaluate",
            self._route_evaluation,
            {
                "repair": "repair",
                "stop": END
            }
        )

    def build_graph(self, approve_code):
        builder = StateGraph(SolverState)
        self.add_solver_nodes(builder, approve_code)
        builder.add_edge(START, "generate")
        return builder.compile()

    def initial_state(
        self,
        problem: str,
        test_cases: list[TestCase]
    ) -> SolverState:
        return {
            "problem": problem,
            "test_cases": test_cases,
            "code": "",
            "report": None,
            "feedback": {},
            "attempts": [],
            "llm_calls": [],
            "attempt_number": 0,
            "max_repairs": self.max_repairs,
            "generation_time": 0.0,
            "status": None,
            "message": ""
        }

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

        graph = self.build_graph(approve_code)
        result = graph.invoke(
            self.initial_state(problem, test_cases),
            config={
                "recursion_limit": (
                    3 * (self.max_repairs + 1) + 5
                )
            }
        )

        return SolverResult(
            status=result["status"],
            attempts=result["attempts"],
            message=result["message"]
        )
