
import argparse

from datetime import datetime, timezone
from uuid import UUID, uuid4
from dotenv import load_dotenv

from src.database.checkpoint import postgres_checkpointer
from src.database.models import RunUsageModel
from src.llm.gemini_client import GeminiClient

from src.execution.docker_executor import DockerExecutor
from src.evaluation.models import TestCase

from src.utils.report_manager import ReportManager
from src.utils.exceptions import ReviewError
from src.observability.tracing import observe
from src.observability.usage import collect_calls

from src.orchestration.factory import build_pipeline
from src.orchestration.checkpointed_pipeline import (
    CheckpointedPipeline, CompletedRun, PendingReview
)

from src.database.connection import (
    create_database_engine,
    create_session_factory
)

from src.database.repositories.run_repository import (
    RunRepository
)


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


def read_decision(prompt: str, keyword: str, can_pause: bool) -> bool | None:
    if can_pause:
        print("Type PAUSE to save this review and exit.")
    answer = input(prompt).strip()
    if can_pause and answer == "PAUSE":
        return None
    return answer == keyword


def approve_tests(cases: list[TestCase], can_pause=False) -> bool | None:

    print("\nGenerated Test Cases")
    print("=" * 50)

    for i, case in enumerate(cases, 1):

        print(f"\nTest {i}: {case.name}")
        print("Input:", repr(case.input_data))
        print("Expected:", repr(case.expected_output))

    print("\nVerify inputs, constraints and expected outputs.")

    return read_decision(
        "Type APPROVE if all tests are correct: ", "APPROVE", can_pause
    )


def approve_code(code: str, can_pause=False) -> bool | None:

    print("\nCandidate Solution")
    print("=" * 50)

    print(code)

    print("=" * 50)

    return read_decision(
        "Type RUN only if the code is trusted: ", "RUN", can_pause
    )


def run_reviews(
    workflow: CheckpointedPipeline,
    thread_id: UUID,
    problem: str | None
) -> CompletedRun | None:
    if problem is None:
        step = workflow.pending(thread_id)
        print("\nResuming problem:", step.problem)
    else:
        step = workflow.start(thread_id, problem)

    while isinstance(step, PendingReview):
        print(f"\nResume command: python main.py --resume {thread_id}")
        try:
            if step.kind == "tests":
                approved = approve_tests(step.test_cases, can_pause=True)
            else:
                print("Attempt:", step.attempt)
                approved = approve_code(step.code, can_pause=True)
        except (KeyboardInterrupt, EOFError):
            approved = None

        if approved is None:
            print("\nPaused. The review remains pending in PostgreSQL.")
            return None
        step = workflow.resume(step, approved)
    return step


def main(argv=None):

    load_dotenv()
    parser = argparse.ArgumentParser(description="Autonomous Coding Agent")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--resume", type=UUID, metavar="THREAD_ID",
                      help="Reopen a pending PostgreSQL review")
    mode.add_argument("--no-checkpoint", action="store_true",
                      help="Run without resumable reviews when PostgreSQL is offline")
    args = parser.parse_args(argv)

    print("=" * 50)
    print("AUTONOMOUS CODING AGENT")
    print("=" * 50)

    problem = None
    if args.resume is None:
        problem = read_problem()
        if not problem:
            print("Problem cannot be empty.")
            return

    llm = GeminiClient()

    executor = DockerExecutor(
        timeout=10,
        max_output_bytes=65536
    )

    pipeline = build_pipeline(llm, executor)
    solver = pipeline.solver

    thread_id = args.resume or uuid4()
    if args.no_checkpoint:
        started_at = datetime.now(timezone.utc)
        with observe("run", thread_id=thread_id), collect_calls("generate_tests") as calls:
            result = pipeline.run(problem, approve_tests, approve_code)
        result.llm_calls = calls
    else:
        try:
            with postgres_checkpointer(thread_id) as saver:
                workflow = CheckpointedPipeline(pipeline, saver, llm.model)
                completed = run_reviews(workflow, thread_id, problem)
        except ReviewError as exc:
            print("Cannot open review:", exc)
            return
        except Exception as exc:
            print("Checkpointed run failed:", type(exc).__name__)
            print("Check PostgreSQL. Pending reviews can be reopened with")
            print(f"python main.py --resume {thread_id}")
            if args.resume is None:
                print("Use --no-checkpoint for a new run without resumable reviews.")
            return
        if completed is None:
            return
        result = completed.result
        started_at = completed.started_at

    print("\n" + "=" * 50)
    print("EXECUTION SUMMARY")
    print("=" * 50)

    print("Status:", result.status)
    print("Message:", result.message)
    usage = result.usage
    print("Gemini requests:", usage["request_count"])
    print("Total tokens:", usage["total_tokens"] if usage["total_tokens"] is not None else "N/A")
    print(f"Gemini latency: {usage['latency_seconds']:.2f}s")
    cost = usage["estimated_cost_usd"]
    print("Estimated cost:", f"USD {cost:.8f}" if cost is not None else "N/A")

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

    # Save local JSON report

    report_path = None

    try:

        report_path = ReportManager().save_report(
            result.to_dict(), run_id=thread_id
        )

        print("\nReport saved:", report_path)

    except Exception as e:

        print("\nCould not save JSON report:",
              type(e).__name__)

    # Save complete execution to PostgreSQL

    engine = None

    try:

        engine = create_database_engine()
        RunUsageModel.__table__.create(engine, checkfirst=True)

        repository = RunRepository(
            create_session_factory(engine)
        )

        run_id = repository.save_run(
            result=result,
            model_name=llm.model,
            max_repairs=solver.max_repairs,
            patience=solver.patience,
            started_at=started_at,
            run_id=thread_id
        )

        print("\nDatabase record saved successfully")
        print("Run ID:", run_id)

    except Exception as e:

        print("\nDatabase save failed:", type(e).__name__)
        print("Check PostgreSQL and database configuration.")

        if report_path is not None:
            print("The local JSON report remains available.")

    finally:

        if engine is not None:
            engine.dispose()


if __name__ == "__main__":

    try:

        main()

    except (KeyboardInterrupt, EOFError):

        print("\nExecution cancelled.")

    except Exception as e:

        print("\nApplication error:", type(e).__name__)
