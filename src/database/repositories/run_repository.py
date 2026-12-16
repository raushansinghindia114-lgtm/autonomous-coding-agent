
from datetime import datetime, timezone
from contextlib import nullcontext
from uuid import UUID, uuid4

from sqlalchemy import select

from src.database.models import (
    RunModel,
    RunUsageModel,
    AttemptModel,
    TestCaseModel,
    TestResultModel
)

from src.orchestration.pipeline import PipelineResult


class RunRepository:

    def __init__(self, session_factory):

        self.session_factory = session_factory

    def save_run(
        self,
        result: PipelineResult,
        model_name: str,
        max_repairs: int = 3,
        patience: int = 2,
        started_at: datetime | None = None,
        run_id: UUID | None = None,
        *,
        session=None
    ) -> UUID:

        if result.status == "running":
            raise ValueError("Cannot save an unfinished run")

        run_id = run_id or uuid4()
        finished_at = datetime.now(timezone.utc)

        transaction = self.session_factory.begin() if session is None else nullcontext(session)
        with transaction as session:

            run = RunModel(
                id=run_id,
                problem=result.problem,
                status=result.status,
                model_name=model_name,
                message=result.message,
                max_repairs=max_repairs,
                patience=patience,
                execution_time=result.execution_time,
                created_at=started_at or finished_at,
                finished_at=finished_at
            )

            session.add(run)
            session.flush()
            if result.llm_calls:
                session.add(RunUsageModel(run_id=run_id, usage=result.usage))

            for number, case in enumerate(
                result.test_cases, start=1
            ):

                session.add(
                    TestCaseModel(
                        run_id=run_id,
                        test_number=number,
                        name=case.name,
                        input_data=case.input_data,
                        expected_output=case.expected_output
                    )
                )

            session.flush()

            if result.solver_result is not None:

                for attempt in result.solver_result.attempts:

                    session.add(
                        AttemptModel(
                            run_id=run_id,
                            attempt_number=attempt.number,
                            code=attempt.code,
                            error=attempt.error,
                            score=attempt.score,
                            generation_time=attempt.generation_time,
                            evaluation_time=attempt.evaluation_time
                        )
                    )

                    session.flush()

                    if attempt.report is None:
                        continue

                    results = attempt.report.results

                    if len(results) != len(result.test_cases):
                        raise ValueError(
                            "Evaluation report length mismatch"
                        )

                    for number, case_result in enumerate(
                        results, start=1
                    ):

                        original_case = result.test_cases[number - 1]

                        if case_result.test_case != original_case:
                            raise ValueError(
                                "Evaluation test case mismatch"
                            )

                        execution = case_result.execution_result

                        session.add(
                            TestResultModel(
                                run_id=run_id,
                                attempt_number=attempt.number,
                                test_number=number,
                                verdict=case_result.verdict.value,
                                execution_status=execution.status.value,
                                stdout=execution.stdout,
                                stderr=execution.stderr,
                                exit_code=execution.exit_code,
                                execution_time=execution.execution_time
                            )
                        )

        return run_id

    def get_run(self, run_id: UUID):

        with self.session_factory() as session:

            return session.get(RunModel, run_id)

    def get_usage(self, run_id: UUID):
        with self.session_factory() as session:
            record = session.get(RunUsageModel, run_id)
            return record.usage if record else None

    def list_runs(self, limit: int = 10):

        if not 1 <= limit <= 100:
            raise ValueError("Limit must be between 1 and 100")

        with self.session_factory() as session:

            statement = (
                select(RunModel)
                .order_by(RunModel.created_at.desc())
                .limit(limit)
            )

            return list(session.scalars(statement).all())

    def get_attempts(self, run_id: UUID):

        with self.session_factory() as session:

            statement = (
                select(AttemptModel)
                .where(AttemptModel.run_id == run_id)
                .order_by(AttemptModel.attempt_number)
            )

            return list(session.scalars(statement).all())

    def get_best_attempt(self, run_id: UUID):

        with self.session_factory() as session:

            statement = (
                select(AttemptModel)
                .where(
                    AttemptModel.run_id == run_id,
                    AttemptModel.score.is_not(None)
                )
                .order_by(
                    AttemptModel.score.desc(),
                    AttemptModel.attempt_number.asc()
                )
                .limit(1)
            )

            return session.scalars(statement).first()
