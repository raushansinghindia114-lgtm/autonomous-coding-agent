
import json

from src.llm.gemini_client import GeminiClient
from src.agents.code_generator import CodeGenerator
from src.utils.workspace_manager import WorkspaceManager
from src.execution.docker_executor import DockerExecutor
from src.evaluation.evaluator import TestCaseEvaluator
from src.evaluation.models import TestCase


def main():

    generator = CodeGenerator(GeminiClient())
    manager = WorkspaceManager()
    executor = DockerExecutor(timeout=10)
    evaluator = TestCaseEvaluator(executor)

    problem = """
    Given two integers a and b on a single line,
    print their sum.

    Use Python 3.12.
    Read input from stdin.
    Print only the answer.
    """

    test_cases = [
        TestCase("10 20\n", "30", "Positive"),
        TestCase("-10 5\n", "-5", "Negative"),
        TestCase("0 0\n", "0", "Zero"),
        TestCase("-5 -7\n", "-12", "Both negative"),
        TestCase("1000000 2000000\n", "3000000", "Large")
    ]

    print("Generating code...")

    code = generator.generate(problem)

    workspace = manager.create_workspace()

    manager.save_problem(workspace, problem)
    manager.save_code(workspace, code)

    print("\nGenerated code:\n")
    print(code)

    print("\nTask ID:", workspace.name)

    approval = input(
        "\nReview the code. Type RUN only if trusted: "
    )

    if approval != "RUN":
        print("Execution cancelled.")
        return

    report = evaluator.evaluate(
        workspace, test_cases
    )

    print("\nEvaluation Report:")
    print(json.dumps(report.to_dict(), indent=4))

    print(
        f"\nPassed: {report.passed_tests}"
        f"/{report.total_tests}"
    )

    print(f"Pass rate: {report.pass_percentage:.2f}%")

    if report.all_passed:
        print("Accepted")
    else:
        print("Solution failed evaluation")


if __name__ == "__main__":
    main()
