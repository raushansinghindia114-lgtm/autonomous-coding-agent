import os
import pytest
import subprocess

from src.execution.docker_executor import DockerExecutor
from src.execution.execution_result import ExecutionStatus


pytestmark = pytest.mark.skipif(
    os.getenv("RUN_DOCKER_TESTS") != "1",
    reason="Docker integration tests disabled"
)


@pytest.mark.parametrize("code,stdin,status,expected", [
    (
        "a, b = map(int, input().split())\nprint(a+b)",
        "10 20\n",
        ExecutionStatus.SUCCESS,
        "30"
    ),
    (
        "print(10 / 0)",
        "",
        ExecutionStatus.RUNTIME_ERROR,
        None
    ),
    (
        "import time\ntime.sleep(30)",
        "",
        ExecutionStatus.TIMEOUT,
        None
    ),
    (
        "print('A' * 10000)",
        "",
        ExecutionStatus.OUTPUT_LIMIT_EXCEEDED,
        None
    ),
    (
        "import sys\nsys.stderr.write('E' * 10000)",
        "",
        ExecutionStatus.OUTPUT_LIMIT_EXCEEDED,
        None
    )
])
def test_real_docker_execution(
    tmp_path, code, stdin, status, expected, monkeypatch
):
    (tmp_path / "solution.py").write_text(
        code, encoding="utf-8"
    )

    executor = DockerExecutor(
        timeout=10,
        max_output_bytes=1024
    )

    names = []
    original = executor._build_command

    def record_command(workspace, container_name):
        names.append(container_name)
        return original(workspace, container_name)

    monkeypatch.setattr(
        executor, "_build_command", record_command
    )

    result = executor.execute(tmp_path, stdin)

    containers = subprocess.run(
        ["docker", "ps", "-a", "--format", "{{.Names}}"],
        capture_output=True,
        text=True,
        check=True,
        timeout=10
    )

    assert names
    assert names[0] not in containers.stdout.splitlines()
    assert result.status == status

    if expected is not None:
        assert result.stdout.strip() == expected


def test_streamed_source_preserves_stdin(tmp_path):
    code = (
        "# " + "x" * 50000 + "\n"
        "assert not {'_run','source','sys','base64'}.intersection(globals())\n"
        "import sys, os\n"
        "assert __name__ == '__main__' and sys.argv == ['solution.py']\n"
        "assert not os.path.exists('problem.txt')\n"
        "print('✓', input(), sys.stdin.read())"
    )
    (tmp_path / "solution.py").write_text(code, encoding="utf-8")
    (tmp_path / "problem.txt").write_text("private", encoding="utf-8")
    result = DockerExecutor(stream_source=True).execute(tmp_path, "hello\nworld\n")
    assert result.status == ExecutionStatus.SUCCESS
    assert result.stdout.strip() == "✓ hello world"
