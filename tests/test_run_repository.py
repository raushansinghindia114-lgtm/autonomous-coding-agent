
import os
import pytest

from uuid import uuid4

from sqlalchemy import delete, select

from src.database.connection import (
    create_database_engine,
    create_session_factory
)

from src.database.repositories.run_repository import (
    RunRepository
)

from src.database.models import (
    RunModel,
    AttemptModel,
    TestCaseModel as CaseModel,
    TestResultModel as ResultModel
)

from src.orchestration.pipeline import PipelineResult

from src.orchestration.models import (
    Attempt,
    SolverResult,
    SolverStatus
)

from src.evaluation.models import (
    TestCase as Case,
    TestCaseResult as CaseResult,
    EvaluationReport,
    Verdict
)

from src.execution.execution_result import (
    ExecutionResult,
    ExecutionStatus
)


pytestmark = pytest.mark.skipif(
    os.getenv("RUN_DB_TESTS") != "1",
    reason="Database integration tests disabled"
)


@pytest.fixture
def setup():

    engine = create_database_engine()

    factory = create_session_factory(engine)

    repository = RunRepository(factory)

    problem = f"repository-test-{uuid4().hex}"

    try:

        yield repository, factory, problem

    finally:

        try:

            with factory.begin() as session:

                session.execute(
                    delete(RunModel).where(
                        RunModel.problem == problem
                    )
                )

        finally:

            engine.dispose()


def make_result(problem):

    case = Case("10 20", "30", "Positive")

    report = EvaluationReport([
        CaseResult(
            test_case=case,
            verdict=Verdict.AC,
            execution_result=ExecutionResult(
                status=ExecutionStatus.SUCCESS,
                stdout="30",
                exit_code=0
            )
        )
    ])

    attempt = Attempt(
        number=1,
        code="print(30)",
        report=report,
        generation_time=1.0,
        evaluation_time=2.0
    )

    return PipelineResult(
        problem=problem,
        status="accepted",
        test_cases=[case],
        solver_result=SolverResult(
            status=SolverStatus.ACCEPTED,
            attempts=[attempt]
        ),
        execution_time=4.0
    )


def test_save_run(setup):

    repository, factory, problem = setup

    run_id = repository.save_run(
        make_result(problem),
        "test-model"
    )

    run = repository.get_run(run_id)

    assert run is not None
    assert run.status == "accepted"
    assert run.problem == problem

    with factory() as session:

        attempt = session.get(
            AttemptModel, (run_id, 1)
        )

        case = session.get(
            CaseModel, (run_id, 1)
        )

        result = session.get(
            ResultModel, (run_id, 1, 1)
        )

        assert attempt.score == 100.0
        assert case.expected_output == "30"
        assert result.verdict == "accepted"


def test_get_best_attempt(setup):

    repository, factory, problem = setup

    run_id = repository.save_run(
        make_result(problem),
        "test-model"
    )

    best = repository.get_best_attempt(run_id)

    assert best.attempt_number == 1
    assert best.score == 100.0


def test_get_attempts(setup):

    repository, factory, problem = setup

    run_id = repository.save_run(
        make_result(problem),
        "test-model"
    )

    attempts = repository.get_attempts(run_id)

    assert len(attempts) == 1
    assert attempts[0].code == "print(30)"


def test_transaction_rollback(setup):

    repository, factory, problem = setup

    result = make_result(problem)

    result.test_cases = []

    with pytest.raises(
        ValueError,
        match="Evaluation report length mismatch"
    ):

        repository.save_run(
            result,
            "test-model"
        )

    with factory() as session:

        statement = select(RunModel).where(
            RunModel.problem == problem
        )

        assert session.scalars(statement).first() is None


def test_rejected_tests_run(setup):

    repository, factory, problem = setup

    result = PipelineResult(
        problem=problem,
        status="tests_rejected",
        test_cases=[Case("10 20", "30")],
        message="Generated tests rejected"
    )

    run_id = repository.save_run(
        result,
        "test-model"
    )

    run = repository.get_run(run_id)

    assert run.status == "tests_rejected"
    assert repository.get_attempts(run_id) == []
    assert repository.get_best_attempt(run_id) is None
