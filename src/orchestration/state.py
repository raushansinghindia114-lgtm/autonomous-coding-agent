from typing import TypedDict, Annotated
from operator import add

from src.evaluation.models import TestCase, EvaluationReport

from src.orchestration.models import (
    Attempt,
    SolverStatus
)


class SolverState(TypedDict):

    problem: str
    test_cases: list[TestCase]

    code: str
    report: EvaluationReport | None
    feedback: dict

    attempts: Annotated[list[Attempt], add]
    llm_calls: Annotated[list[dict], add]

    attempt_number: int
    max_repairs: int

    generation_time: float

    status: SolverStatus | None
    message: str
