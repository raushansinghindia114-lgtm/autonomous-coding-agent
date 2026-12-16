"""PostgreSQL storage for LangGraph, separate from the final run repository."""

from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID

import psycopg
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from psycopg.rows import dict_row

from src.database.connection import build_database_url
from src.evaluation.models import EvaluationReport, TestCase, TestCaseResult, Verdict
from src.execution.execution_result import ExecutionResult, ExecutionStatus
from src.orchestration.models import Attempt, SolverStatus
from src.utils.exceptions import ReviewError


def checkpoint_serializer() -> JsonPlusSerializer:
    # Only restore the application's own domain types in addition to built-ins.
    return JsonPlusSerializer(allowed_msgpack_modules=[
        TestCase, TestCaseResult, Verdict, EvaluationReport,
        ExecutionResult, ExecutionStatus, Attempt, SolverStatus
    ])


@contextmanager
def postgres_checkpointer(thread_id: UUID) -> Iterator[PostgresSaver]:
    params = build_database_url().translate_connect_args(
        username="user", database="dbname"
    )
    with psycopg.connect(
        **params,
        connect_timeout=5,
        autocommit=True,
        prepare_threshold=0,
        row_factory=dict_row
    ) as connection:
        # A second CLI must not submit a simultaneous decision for this run.
        # Closing this session releases the lock, including after Ctrl+C.
        lock = connection.execute(
            "SELECT pg_try_advisory_lock(hashtextextended(%s, 0)) AS acquired",
            (f"coding-agent:{thread_id}",)
        ).fetchone()
        if not lock["acquired"]:
            raise ReviewError("This thread is already open in another session")
        saver = PostgresSaver(connection, serde=checkpoint_serializer())
        saver.setup()
        yield saver
