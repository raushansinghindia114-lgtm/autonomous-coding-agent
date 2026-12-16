"""A task's checks run once in the existing sandbox, never in the host process."""
from pathlib import Path
from secrets import token_hex
from tempfile import TemporaryDirectory

from src.benchmarks.datasets import Task
from src.evaluation.models import EvaluationReport, TestCase, TestCaseResult, Verdict
from src.execution.execution_result import ExecutionResult, ExecutionStatus


def harness(task: Task, candidate: str, marker: str) -> str:
    # Compiled as separate modules inside Docker to support future imports and
    # keep the student's top-level variables out of the harness namespace.
    return (
        "namespace = {'__name__': 'candidate'}\n"
        f"exec(compile({task.preamble!r}, 'context.py', 'exec'), namespace)\n"
        f"exec(compile({candidate!r}, 'candidate.py', 'exec'), namespace)\n"
        f"assert callable(namespace.get({task.entry!r}))\n"
        f"exec(compile({task.checks!r}, 'checks.py', 'exec'), namespace)\n"
        f"print({marker!r})\n"
    )


class BenchmarkTests:
    def __init__(self, task):
        self.task = task

    def generate(self, problem, num_tests):
        if num_tests != 1 or problem != self.task.problem:
            raise ValueError("Mismatched benchmark request")
        return [TestCase("", "passed", self.task.key)]


class FunctionEvaluator:
    def __init__(self, task: Task, executor):
        self.task = task
        self.executor = executor

    def evaluate(self, workspace: Path, test_cases):
        if test_cases != [TestCase("", "passed", self.task.key)]:
            raise ValueError("Mismatched benchmark suite")
        candidate = (workspace / "solution.py").read_text(encoding="utf-8")
        marker = token_hex(24)
        with TemporaryDirectory(dir=workspace) as directory:
            script = Path(directory) / "solution.py"
            script.write_text(harness(self.task, candidate, marker), encoding="utf-8")
            raw = self.executor.execute(Path(directory))

        if raw.success:
            verdict = Verdict.AC if raw.stdout.rstrip().endswith(marker) else Verdict.WA
        elif raw.status == ExecutionStatus.RUNTIME_ERROR:
            verdict = Verdict.WA if "AssertionError" in raw.stderr else Verdict.RE
        else:
            verdict = {
                ExecutionStatus.TIMEOUT: Verdict.TLE,
                ExecutionStatus.OUTPUT_LIMIT_EXCEEDED: Verdict.OLE,
                ExecutionStatus.SYSTEM_ERROR: Verdict.SE
            }[raw.status]

        # No traceback, literal test inputs or captured program output in feedback.
        safe = ExecutionResult(
            status=raw.status, stdout="passed" if verdict == Verdict.AC else "",
            stderr="" if verdict == Verdict.AC else verdict.value,
            exit_code=raw.exit_code, execution_time=raw.execution_time
        )
        return EvaluationReport([TestCaseResult(test_cases[0], verdict, safe)])
