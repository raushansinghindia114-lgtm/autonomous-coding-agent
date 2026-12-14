import json

from src.execution.docker_executor import DockerExecutor
from src.utils.workspace_manager import WorkspaceManager
from src.evaluation.evaluator import TestCaseEvaluator
from src.evaluation.models import TestCase


manager = WorkspaceManager()
executor = DockerExecutor(timeout=10)
evaluator = TestCaseEvaluator(executor)

workspace = manager.create_workspace()

code = """
a, b = map(int, input().split())
print(a + b)
"""

manager.save_code(workspace, code)

test_cases = [
    TestCase(
        input_data="10 20\n",
        expected_output="30",
        name="Positive numbers"
    ),
    TestCase(
        input_data="-10 5\n",
        expected_output="-5",
        name="Negative numbers"
    ),
    TestCase(
        input_data="0 0\n",
        expected_output="0",
        name="Zero values"
    ),
    TestCase(
        input_data="1000000 2000000\n",
        expected_output="3000000",
        name="Large numbers"
    )
]

report = evaluator.evaluate(workspace, test_cases)

print(json.dumps(report.to_dict(), indent=4))
