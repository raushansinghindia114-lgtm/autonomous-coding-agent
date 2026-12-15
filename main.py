
from src.llm.gemini_client import GeminiClient

from src.agents.code_generator import CodeGenerator
from src.agents.code_repair_agent import CodeRepairAgent
from src.agents.test_generator_agent import TestGeneratorAgent

from src.execution.docker_executor import DockerExecutor
from src.evaluation.evaluator import TestCaseEvaluator
from src.evaluation.models import TestCase

from src.utils.workspace_manager import WorkspaceManager
from src.utils.report_manager import ReportManager

from src.orchestration.graph_solver import GraphSolver
from src.orchestration.pipeline import CodingPipeline


def read_problem() -> str:

    print("\nEnter your programming problem.")
    print("Type END on a separate line to finish.\n")

    lines = []

    while True:

        line = input()

        if line.strip() == "END":
            break

        lines.append(line)

    return "\n".join(lines).strip()


def approve_tests(cases: list[TestCase]) -> bool:

    print("\nGenerated Test Cases")
    print("=" * 50)

    for i, case in enumerate(cases, 1):

        print(f"\nTest {i}: {case.name}")
        print("Input:", repr(case.input_data))
        print("Expected:", repr(case.expected_output))

    print("\nVerify inputs, constraints and expected outputs.")

    return input(
        "Type APPROVE if all tests are correct: "
    ).strip() == "APPROVE"


def approve_code(code: str) -> bool:

    print("\nCandidate Solution")
    print("=" * 50)

    print(code)

    print("=" * 50)

    return input(
        "Type RUN only if the code is trusted: "
    ).strip() == "RUN"


def main():

    print("=" * 50)
    print("AUTONOMOUS CODING AGENT")
    print("=" * 50)

    problem = read_problem()

    if not problem:
        print("Problem cannot be empty.")
        return

    llm = GeminiClient()

    generator = CodeGenerator(llm)
    repair_agent = CodeRepairAgent(llm)
    test_generator = TestGeneratorAgent(llm)

    executor = DockerExecutor(
        timeout=10,
        max_output_bytes=65536
    )

    evaluator = TestCaseEvaluator(executor)

    solver = GraphSolver(
        generator=generator,
        repair_agent=repair_agent,
        evaluator=evaluator,
        workspace_manager=WorkspaceManager(),
        max_repairs=3,
        patience=2
    )

    pipeline = CodingPipeline(
        test_generator=test_generator,
        solver=solver
    )

    result = pipeline.run(
        problem=problem,
        approve_tests=approve_tests,
        approve_code=approve_code,
        num_tests=6
    )

    print("\n" + "=" * 50)
    print("EXECUTION SUMMARY")
    print("=" * 50)

    print("Status:", result.status)
    print("Message:", result.message)

    print(
        f"Pipeline time: "
        f"{result.execution_time:.2f}s"
    )

    if result.solver_result is not None:

        solution = result.solver_result

        print("Attempts:", len(solution.attempts))
        print("Regressions:", solution.regression_count)

        print(
            f"Recorded solver time: "
            f"{solution.total_time:.2f}s"
        )

        if solution.best_score is not None:

            print(
                f"Best score: "
                f"{solution.best_score:.2f}%"
            )

        print("\nAttempt History")

        for attempt in solution.attempts:

            score = (
                f"{attempt.score:.2f}%"
                if attempt.score is not None
                else "N/A"
            )

            print(
                f"Attempt {attempt.number}: "
                f"Score={score}, "
                f"Generation={attempt.generation_time:.2f}s, "
                f"Evaluation={attempt.evaluation_time:.2f}s"
            )

            if attempt.error:
                print("Error:", attempt.error)

        if solution.final_code:

            if solution.success:
                print("\nAccepted Solution:")
            else:
                print("\nBest Evaluated Candidate (not accepted):")

            print(solution.final_code)

    try:

        report_path = ReportManager().save_report(
            result.to_dict()
        )

        print("\nReport saved:", report_path)

    except OSError as e:

        print("\nCould not save report:", e)


if __name__ == "__main__":

    try:
        main()

    except (KeyboardInterrupt, EOFError):
        print("\nExecution cancelled.")

    except Exception as e:
        print("\nApplication error:", e)
