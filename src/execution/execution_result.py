from dataclasses import dataclass, asdict
from enum import Enum


class ExecutionStatus(str, Enum):

    SUCCESS = "success"
    RUNTIME_ERROR = "runtime_error"
    TIMEOUT = "timeout"
    SYSTEM_ERROR = "system_error"
    OUTPUT_LIMIT_EXCEEDED = "output_limit_exceeded"


@dataclass
class ExecutionResult:

    status: ExecutionStatus

    stdout: str = ""
    stderr: str = ""

    exit_code: int | None = None

    execution_time: float = 0.0

    @property
    def success(self) -> bool:
        return self.status == ExecutionStatus.SUCCESS

    @property
    def timed_out(self) -> bool:
        return self.status == ExecutionStatus.TIMEOUT

    def to_dict(self) -> dict:
        result = asdict(self)
        result["status"] = self.status.value
        return result