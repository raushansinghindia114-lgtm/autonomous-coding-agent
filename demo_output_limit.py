from src.execution.docker_executor import DockerExecutor
from src.utils.workspace_manager import WorkspaceManager


manager = WorkspaceManager()

executor = DockerExecutor(
    timeout=10,
    max_output_bytes=1024
)

tests = [
    ("Normal output", "print('Hello')"),

    ("Large output", "print('A' * 10000)"),

    (
        "Large stderr",
        "import sys\nsys.stderr.write('E' * 10000)"
    ),

    (
        "Timeout",
        "import time\ntime.sleep(30)"
    )
]

for name, code in tests:

    workspace = manager.create_workspace()

    manager.save_code(workspace, code)

    result = executor.execute(workspace)

    print(f"\nTest: {name}")
    print("Status:", result.status.value)
    print("Stdout size:", len(result.stdout))
    print("Stderr size:", len(result.stderr))
    print("Time:", result.execution_time)