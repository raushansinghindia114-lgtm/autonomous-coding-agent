
from datetime import datetime
from uuid import UUID, uuid4
from sqlalchemy.dialects.postgresql import JSONB

from sqlalchemy import (
    String,
    Text,
    Integer,
    Double,
    DateTime,
    Uuid,
    ForeignKey,
    ForeignKeyConstraint,
    func,
    text
)

from sqlalchemy.orm import (
    DeclarativeBase,
    Mapped,
    mapped_column
)


class Base(DeclarativeBase):
    pass


class JobModel(Base):
    __tablename__ = "agent_jobs"
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    problem: Mapped[str] = mapped_column(Text)
    num_tests: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(24), index=True)
    review: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    decision: Mapped[bool | None]
    result: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class RunModel(Base):

    __tablename__ = "runs"

    id: Mapped[UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid4
    )

    problem: Mapped[str] = mapped_column(Text)

    status: Mapped[str] = mapped_column(
        String(30),
        default="running"
    )

    model_name: Mapped[str] = mapped_column(String(100))

    message: Mapped[str] = mapped_column(
        Text, default=""
    )

    max_repairs: Mapped[int] = mapped_column(
        Integer, default=3
    )

    patience: Mapped[int] = mapped_column(
        Integer, default=2
    )

    execution_time: Mapped[float | None] = mapped_column(
        Double, nullable=True
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now()
    )

    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True
    )


class RunUsageModel(Base):
    __tablename__ = "run_usage"

    run_id: Mapped[UUID] = mapped_column(
        ForeignKey("runs.id", ondelete="CASCADE"), primary_key=True
    )
    usage: Mapped[dict] = mapped_column(JSONB)


class AttemptModel(Base):

    __tablename__ = "attempts"

    run_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("runs.id", ondelete="CASCADE"),
        primary_key=True
    )

    attempt_number: Mapped[int] = mapped_column(
        Integer,
        primary_key=True
    )

    code: Mapped[str] = mapped_column(Text)

    error: Mapped[str] = mapped_column(
        Text, default=""
    )

    score: Mapped[float | None] = mapped_column(
        Double, nullable=True
    )

    generation_time: Mapped[float] = mapped_column(
        Double, default=0.0
    )

    evaluation_time: Mapped[float] = mapped_column(
        Double, default=0.0
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now()
    )


class TestCaseModel(Base):

    __tablename__ = "test_cases"

    run_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("runs.id", ondelete="CASCADE"),
        primary_key=True
    )

    test_number: Mapped[int] = mapped_column(
        Integer,
        primary_key=True
    )

    name: Mapped[str] = mapped_column(
        Text, default=""
    )

    input_data: Mapped[str] = mapped_column(Text)

    expected_output: Mapped[str] = mapped_column(Text)


class TestResultModel(Base):

    __tablename__ = "test_results"

    __table_args__ = (

        ForeignKeyConstraint(
            ["run_id", "attempt_number"],
            ["attempts.run_id", "attempts.attempt_number"],
            ondelete="CASCADE"
        ),

        ForeignKeyConstraint(
            ["run_id", "test_number"],
            ["test_cases.run_id", "test_cases.test_number"],
            ondelete="CASCADE"
        )
    )

    run_id: Mapped[UUID] = mapped_column(
        Uuid, primary_key=True
    )

    attempt_number: Mapped[int] = mapped_column(
        Integer, primary_key=True
    )

    test_number: Mapped[int] = mapped_column(
        Integer, primary_key=True
    )

    verdict: Mapped[str] = mapped_column(String(30))

    execution_status: Mapped[str] = mapped_column(
        String(30)
    )

    stdout: Mapped[str] = mapped_column(
        Text, default=""
    )

    stderr: Mapped[str] = mapped_column(
        Text, default=""
    )

    exit_code: Mapped[int | None] = mapped_column(
        Integer, nullable=True
    )

    execution_time: Mapped[float] = mapped_column(
        Double, default=0.0
    )
