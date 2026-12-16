"""Durable test and code reviews around the existing solver loop."""

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Literal
from uuid import UUID

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from src.evaluation.models import TestCase
from src.orchestration.models import SolverResult, SolverStatus
from src.orchestration.pipeline import CodingPipeline, PipelineResult
from src.orchestration.state import SolverState
from src.utils.exceptions import ReviewError
from src.observability.tracing import observe, update
from src.observability.usage import track_node


class PipelineState(SolverState):
    started_at: str
    num_tests: int
    tests_approved: bool
    model_name: str
    patience: int


@dataclass(frozen=True)
class PendingReview:
    thread_id: UUID
    interrupt_id: str
    kind: Literal["tests", "code"]
    problem: str
    test_cases: list[TestCase]
    code: str
    attempt: int


@dataclass(frozen=True)
class CompletedRun:
    thread_id: UUID
    started_at: datetime
    result: PipelineResult


class CheckpointedPipeline:
    def __init__(
        self,
        pipeline: CodingPipeline,
        checkpointer: BaseCheckpointSaver,
        model_name: str
    ):
        self.pipeline = pipeline
        self.model_name = model_name

        builder = StateGraph(PipelineState)
        builder.add_node("generate_tests", self._generate_tests)
        builder.add_node("review_tests", self._review_tests)
        pipeline.solver.add_solver_nodes(builder)
        builder.add_edge(START, "generate_tests")
        builder.add_conditional_edges(
            "generate_tests",
            lambda state: END if state["status"] else "review_tests"
        )
        builder.add_conditional_edges(
            "review_tests",
            lambda state: "generate" if state["tests_approved"] else END
        )
        self.graph = builder.compile(checkpointer=checkpointer)

    @track_node("generate_tests")
    def _generate_tests(self, state: PipelineState):
        try:
            cases = self.pipeline.test_generator.generate(
                state["problem"], state["num_tests"]
            )
            if not cases:
                raise ValueError("Test cases cannot be empty")
            return {"test_cases": cases}
        except Exception as exc:
            return {
                "status": SolverStatus.SYSTEM_ERROR,
                "message": f"Test generation failed ({type(exc).__name__})"
            }

    @staticmethod
    def _review_tests(state: PipelineState):
        if interrupt({"kind": "tests"}) is True:
            return {"tests_approved": True}
        return {"message": "Generated tests rejected"}

    def _config(self, thread_id: UUID) -> dict:
        return {
            "configurable": {"thread_id": str(thread_id)},
            "recursion_limit": 3 * (self.pipeline.solver.max_repairs + 1) + 7
        }

    def start(
        self, thread_id: UUID, problem: str, num_tests: int = 6
    ) -> PendingReview | CompletedRun:
        self.pipeline.validate_request(problem, num_tests)
        if self.graph.get_state(self._config(thread_id)).values:
            raise ReviewError("Thread already exists")

        solver = self.pipeline.solver
        state = {
            **solver.initial_state(problem, []),
            "started_at": datetime.now(timezone.utc).isoformat(),
            "num_tests": num_tests,
            "tests_approved": False,
            "model_name": self.model_name,
            "patience": solver.patience
        }
        return self._invoke(thread_id, state)

    def pending(self, thread_id: UUID) -> PendingReview:
        snapshot = self.graph.get_state(self._config(thread_id))
        state = snapshot.values
        if not state:
            raise ReviewError("Unknown thread")
        if len(snapshot.interrupts) != 1:
            raise ReviewError("Thread is not waiting for approval")

        solver = self.pipeline.solver
        if (
            state["model_name"] != self.model_name
            or state["max_repairs"] != solver.max_repairs
            or state["patience"] != solver.patience
        ):
            raise ReviewError("Restore the original model and solver settings to resume")

        request = snapshot.interrupts[0]
        kind = request.value["kind"]
        if kind not in ("tests", "code"):
            raise ReviewError("Unknown approval request")
        return PendingReview(
            thread_id, request.id, kind, state["problem"], state["test_cases"],
            state["code"], state["attempt_number"]
        )

    def resume(
        self, review: PendingReview, approved: bool
    ) -> PendingReview | CompletedRun:
        if type(approved) is not bool:
            raise ReviewError("Approval must be a boolean")
        if self.pending(review.thread_id) != review:
            raise ReviewError("Approval request has changed")
        # Bind the decision to this interrupt, never to a subsequent repair.
        return self._invoke(
            review.thread_id, Command(resume={review.interrupt_id: approved})
        )

    def _invoke(self, thread_id: UUID, data: dict | Command):
        operation = "resume" if isinstance(data, Command) else "start"
        with observe(operation, thread_id=thread_id):
            state = self.graph.invoke(data, self._config(thread_id), durability="sync")
            outcome = "pending" if state.get("__interrupt__") else (
                state["status"].value if state["status"] else "tests_rejected"
            )
            update(metadata={"status": outcome, "attempt": state["attempt_number"]})
        if state.get("__interrupt__"):
            return self.pending(thread_id)
        return self._completed(thread_id, state)

    def restore(self, thread_id: UUID) -> PendingReview | CompletedRun | None:
        """Recover a review or a terminal result without replaying side effects."""
        snapshot = self.graph.get_state(self._config(thread_id))
        if not snapshot.values:
            return None
        if snapshot.interrupts:
            return self.pending(thread_id)
        if snapshot.next:
            raise ReviewError("Interrupted during execution. Automatic replay disabled")
        return self._completed(thread_id, snapshot.values)

    @staticmethod
    def _completed(thread_id, state):
        started_at = datetime.fromisoformat(state["started_at"])
        status = state["status"]
        if status is not None:
            status = SolverStatus(status)
        solution = None
        if state["tests_approved"]:
            solution = SolverResult(status, state["attempts"], state["message"])

        result = PipelineResult(
            problem=state["problem"],
            test_cases=state["test_cases"],
            status=status.value if status is not None else "tests_rejected",
            solver_result=solution,
            llm_calls=state.get("llm_calls", []),
            message=state["message"],
            execution_time=(datetime.now(timezone.utc) - started_at).total_seconds()
        )
        return CompletedRun(thread_id, started_at, result)
