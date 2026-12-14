import pytest

from src.execution.execution_result import (
    ExecutionResult,
    ExecutionStatus
)


@pytest.mark.parametrize("status,success,timed_out", [
    (ExecutionStatus.SUCCESS, True, False),
    (ExecutionStatus.RUNTIME_ERROR, False, False),
    (ExecutionStatus.TIMEOUT, False, True),
    (ExecutionStatus.SYSTEM_ERROR, False, False),
    (ExecutionStatus.OUTPUT_LIMIT_EXCEEDED, False, False)
])
def test_execution_status(status, success, timed_out):

    result = ExecutionResult(status=status)

    assert result.success == success
    assert result.timed_out == timed_out


def test_default_values():

    result = ExecutionResult(
        status=ExecutionStatus.SYSTEM_ERROR
    )

    assert result.stdout == ""
    assert result.stderr == ""
    assert result.exit_code is None
    assert result.execution_time == 0.0


def test_to_dict():

    result = ExecutionResult(
        status=ExecutionStatus.SUCCESS,
        stdout="Hello",
        exit_code=0,
        execution_time=0.5
    )

    assert result.to_dict() == {
        "status": "success",
        "stdout": "Hello",
        "stderr": "",
        "exit_code": 0,
        "execution_time": 0.5
    }