
import base64
import os
import subprocess

from pathlib import Path
from time import perf_counter
from uuid import uuid4
from threading import Thread
from tempfile import TemporaryFile

from src.execution.execution_result import (
    ExecutionResult,
    ExecutionStatus
)
from src.execution.output_buffer import OutputBuffer


# Runs only in the sandbox. A base64 line separates source from test stdin.
# Neither user-controlled value is interpolated into the command line.
_STREAM_RUNNER = """
__file__ = '/workspace/solution.py'
def _run():
    import base64, sys
    sys.argv = sys.argv[1:]
    source = base64.b64decode(sys.stdin.buffer.readline().strip(), validate=True)
    del globals()['_run']
    exec(compile(source, __file__, 'exec'), globals())
_run()
"""


class DockerExecutor:

    def __init__(
        self,
        timeout: float = 10.0,
        max_output_bytes: int = 65536,
        *,
        stream_source: bool = os.name == "nt"
    ):
        if timeout <= 0 or max_output_bytes <= 0:
            raise ValueError("Limits must be positive")

        self.image = "python:3.12-slim"
        self.timeout = timeout
        self.max_output_bytes = max_output_bytes
        self.stream_source = stream_source

    def _build_command(
        self,
        workspace: Path,
        container_name: str
    ) -> list[str]:

        command = [
            "docker", "run",
            "--rm",
            "-i",
            "--name", container_name,
            "--pull=never",
            "--memory=128m",
            "--memory-swap=128m",
            "--cpus=0.5",
            "--network=none",
            "--pids-limit=64",
            "--read-only",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--user=65534:65534",
            "--log-driver=none",
            "--workdir", "/workspace"
        ]
        if not self.stream_source:
            command.extend([
                "--mount",
                f"type=bind,source={workspace},target=/workspace,readonly"
            ])
        command.extend([self.image, "python", "-B", "-u"])
        if self.stream_source:
            command.extend(["-c", _STREAM_RUNNER])
        return [*command, "solution.py"]

    def _cleanup(self, container_name: str) -> str:

        try:
            result = subprocess.run(
                ["docker", "rm", "-f", container_name],
                capture_output=True,
                text=True,
                timeout=10
            )

            if result.returncode != 0:
                if "No such container" not in result.stderr:
                    return f"Cleanup failed: {result.stderr}"

        except (OSError, subprocess.TimeoutExpired) as e:
            return f"Cleanup failed: {e}"

        return ""

    def _read_stream(self, pipe, buffer, stream):

        with pipe:

            while True:

                chunk = pipe.read(4096)

                if not chunk:
                    break

                buffer.append(chunk, stream)

                if buffer.limit_exceeded.is_set():
                    break

    def execute(
        self,
        workspace: Path,
        stdin: str = ""
    ) -> ExecutionResult:

        workspace = Path(workspace).resolve()

        if not (workspace / "solution.py").is_file():
            return ExecutionResult(
                status=ExecutionStatus.SYSTEM_ERROR,
                stderr="solution.py not found"
            )

        container_name = f"coding-agent-{uuid4().hex}"

        command = self._build_command(
            workspace,
            container_name
        )

        buffer = OutputBuffer(self.max_output_bytes)

        start = perf_counter()

        process = None
        threads = []
        status = None
        exit_code = None
        error = ""

        try:

            with TemporaryFile() as input_file:

                if self.stream_source:
                    source = (workspace / "solution.py").read_bytes()
                    input_file.write(base64.b64encode(source) + b"\n")
                input_file.write(stdin.encode("utf-8"))
                input_file.seek(0)

                process = subprocess.Popen(
                    command,
                    stdin=input_file,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    bufsize=0,
                    shell=False
                )

                readers = [
                    Thread(
                        target=self._read_stream,
                        args=(
                            process.stdout,
                            buffer,
                            "stdout"
                        ),
                        daemon=True
                    ),
                    Thread(
                        target=self._read_stream,
                        args=(
                            process.stderr,
                            buffer,
                            "stderr"
                        ),
                        daemon=True
                    )
                ]

                for thread in readers:
                    thread.start()
                    threads.append(thread)

                while process.poll() is None:

                    if buffer.limit_exceeded.is_set():
                        status = ExecutionStatus.OUTPUT_LIMIT_EXCEEDED
                        error = "Output limit exceeded"
                        break

                    if perf_counter() - start >= self.timeout:
                        status = ExecutionStatus.TIMEOUT
                        error = "Execution time limit exceeded"
                        break

                    buffer.limit_exceeded.wait(0.02)

        except OSError as e:

            status = ExecutionStatus.SYSTEM_ERROR
            error = str(e)

        finally:

            if process is not None:

                needs_cleanup = (
                    process.poll() is None or status is not None
                )

                if process.poll() is None:

                    try:
                        process.kill()
                        process.wait(timeout=2)

                    except (OSError, subprocess.TimeoutExpired) as e:
                        error += f"\nProcess cleanup failed: {e}"

                if needs_cleanup:

                    cleanup_error = self._cleanup(container_name)

                    if cleanup_error:
                        error += f"\n{cleanup_error}"

                for thread in threads:
                    thread.join(timeout=2)

                if any(thread.is_alive() for thread in threads):
                    status = ExecutionStatus.SYSTEM_ERROR
                    error += "\nOutput reader cleanup failed"

        stdout, stderr = buffer.get_output()

        if status is None:

            if buffer.limit_exceeded.is_set():

                status = ExecutionStatus.OUTPUT_LIMIT_EXCEEDED
                error = "Output limit exceeded"

            else:

                exit_code = process.returncode

                if exit_code == 0:
                    status = ExecutionStatus.SUCCESS

                elif exit_code in (125, 126, 127):
                    status = ExecutionStatus.SYSTEM_ERROR

                else:
                    status = ExecutionStatus.RUNTIME_ERROR

        if error:
            stderr = f"{stderr}\n{error}".strip()

        return ExecutionResult(
            status=status,
            stdout=stdout,
            stderr=stderr,
            exit_code=exit_code,
            execution_time=perf_counter() - start
        )
