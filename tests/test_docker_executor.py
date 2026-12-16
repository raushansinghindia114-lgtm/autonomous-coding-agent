import pytest

from src.execution.docker_executor import DockerExecutor
from src.execution.execution_result import ExecutionStatus


def test_missing_solution(tmp_path):
    executor = DockerExecutor()

    result = executor.execute(tmp_path)

    assert result.status == ExecutionStatus.SYSTEM_ERROR
    assert "solution.py not found" in result.stderr


@pytest.mark.parametrize("stream", [False, True])
def test_docker_command(tmp_path, stream):
    executor = DockerExecutor(stream_source=stream)

    command = executor._build_command(
        tmp_path, "test-container"
    )

    assert command[:2] == ["docker", "run"]
    assert "--rm" in command
    assert "--network=none" in command
    assert "--memory=128m" in command
    assert "--cpus=0.5" in command
    assert "--read-only" in command
    assert "--cap-drop=ALL" in command
    assert "--user=65534:65534" in command
    assert "--pull=never" in command
    assert executor.image in command
    assert "solution.py" in command
    assert "--pids-limit=64" in command
    assert "--security-opt=no-new-privileges" in command
    assert "--memory-swap=128m" in command
    assert "--log-driver=none" in command

    if stream:
        assert "--mount" not in command
        assert str(tmp_path) not in str(command)
        assert "-c" in command
        return

    mount = command[command.index("--mount") + 1]

    assert str(tmp_path) in mount
    assert "readonly" in mount


def test_docker_unavailable(tmp_path, monkeypatch):
    executor = DockerExecutor()

    (tmp_path / "solution.py").write_text(
        "print('Hello')",
        encoding="utf-8"
    )

    def mock_popen(*args, **kwargs):
        raise FileNotFoundError("Docker not found")

    monkeypatch.setattr(
        "src.execution.docker_executor.subprocess.Popen",
        mock_popen
    )

    result = executor.execute(tmp_path)

    assert result.status == ExecutionStatus.SYSTEM_ERROR
    assert "Docker not found" in result.stderr
