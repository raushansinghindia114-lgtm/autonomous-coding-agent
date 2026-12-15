
from dataclasses import dataclass, field
from enum import Enum

from src.evaluation.models import EvaluationReport, Verdict


class SolverStatus(str, Enum):

    ACCEPTED = "accepted"
    MAX_ATTEMPTS = "max_attempts"
    SYSTEM_ERROR = "system_error"
    REJECTED = "rejected"
    STALLED = "stalled"


@dataclass
class Attempt:

    number: int
    code: str
    report: EvaluationReport | None = None
    error: str = ""

    generation_time: float = 0.0
    evaluation_time: float = 0.0

    @property
    def total_time(self) -> float:
        return self.generation_time + self.evaluation_time

    @property
    def score(self) -> float | None:

        if self.report is None:
            return None

        if any(r.verdict == Verdict.SE
               for r in self.report.results):
            return None

        return self.report.pass_percentage

    def to_dict(self) -> dict:

        return {
            "number": self.number,
            "code": self.code,
            "error": self.error,
            "score": self.score,
            "generation_time": self.generation_time,
            "evaluation_time": self.evaluation_time,
            "total_time": self.total_time,
            "report": (
                self.report.to_dict()
                if self.report is not None
                else None
            )
        }


@dataclass
class SolverResult:

    status: SolverStatus
    attempts: list[Attempt] = field(default_factory=list)
    message: str = ""

    @property
    def success(self) -> bool:
        return self.status == SolverStatus.ACCEPTED

    @property
    def best_attempt(self) -> Attempt | None:

        evaluated = [
            a for a in self.attempts
            if a.score is not None
        ]

        return max(
            evaluated,
            key=lambda a: a.score,
            default=None
        )

    @property
    def best_score(self) -> float | None:

        best = self.best_attempt

        return best.score if best is not None else None

    @property
    def final_code(self) -> str:

        best = self.best_attempt

        return best.code if best is not None else ""

    @property
    def total_time(self) -> float:

        return sum(
            a.total_time for a in self.attempts
        )

    @property
    def regression_count(self) -> int:

        evaluated = [
            a for a in self.attempts
            if a.score is not None
        ]

        count = 0

        for previous, current in zip(
            evaluated, evaluated[1:]
        ):

            if any(
                old.passed and not new.passed
                for old, new in zip(
                    previous.report.results,
                    current.report.results
                )
            ):
                count += 1

        return count

    def to_dict(self) -> dict:

        best = self.best_attempt

        return {
            "status": self.status.value,
            "success": self.success,
            "total_attempts": len(self.attempts),
            "best_attempt": best.number if best else None,
            "best_score": self.best_score,
            "regression_count": self.regression_count,
            "total_time": self.total_time,
            "message": self.message,
            "final_code": self.final_code,
            "attempts": [
                a.to_dict() for a in self.attempts
            ]
        }
