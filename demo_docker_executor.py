import json

from src.execution.docker_executor import DockerExecutor
from src.utils.workspace_manager import WorkspaceManager


manager = WorkspaceManager()
executor = DockerExecutor(timeout=10)

test_cases = [
    (
        "Successful execution",
        "print('Hello World')",
        ""
    ),
    (
        "Runtime error",
        "print(10 / 0)",
        ""
    ),
    (
        "Standard input",
        "a, b = map(int, input().split())\nprint(a + b)",
        "10 20\n"
    ),
    (
        "Execution timeout",
        "import time\nprint('Started')\ntime.sleep(30)",
        ""
    )
]

for name, code, stdin in test_cases:

    workspace = manager.create_workspace()

    manager.save_code(workspace, code)

    result = executor.execute(workspace, stdin)

    print(f"\nTest: {name}")
    print(json.dumps(result.to_dict(), indent=4))