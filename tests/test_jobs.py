import json
import os
from contextlib import nullcontext
from threading import Thread
from time import monotonic, sleep
from unittest.mock import Mock
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.schema import CreateSchema, DropSchema

from src.api.app import create_app
from src.api import backend as runtime
from src.api.backend import Backend
from src.database.checkpoint import postgres_checkpointer
from src.database.connection import build_database_url
from src.database.models import Base
from src.execution.execution_result import ExecutionResult, ExecutionStatus
from src.llm.gemini_client import GeminiClient
from src.utils.exceptions import JobConflict, QueueFull

pytestmark = pytest.mark.skipif(os.getenv("RUN_DB_TESTS") != "1", reason="PostgreSQL disabled")
KEY = "test" * 12


@pytest.fixture
def backend(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    schema = "agent_test_" + uuid4().hex
    engine = create_engine(build_database_url(), hide_parameters=True,
                           connect_args={"options": f"-csearch_path={schema}"})
    with engine.begin() as db:
        db.execute(CreateSchema(schema))
    try:
        Base.metadata.create_all(engine)
        llm = GeminiClient.__new__(GeminiClient)
        llm.model = "gemini-3.5-flash-lite"
        llm.client = Mock()
        llm.client.models.generate_content.side_effect = [
            Mock(text=text, usage_metadata=Mock(prompt_token_count=20, candidates_token_count=5))
            for text in (json.dumps([{"name": "echo", "input_data": "1", "expected_output": "1"}]),
                         "print(0)", "print(input())")
        ]
        executor = Mock()
        executor.execute.side_effect = [
            ExecutionResult(ExecutionStatus.SUCCESS, stdout="0"),
            ExecutionResult(ExecutionStatus.SUCCESS, stdout="1")
        ]
        service = Backend(engine, llm, executor)
        yield service
    finally:
        if "service" in locals():
            service.stop.set()
            if service.worker:
                service.worker.join(timeout=10)
            for job in service.jobs.list_jobs(100):
                with postgres_checkpointer(job.id) as saver:
                    saver.delete_thread(str(job.id))
        with engine.begin() as db:
            db.execute(DropSchema(schema, cascade=True))
        engine.dispose()


def wait_for(client, path, status):
    deadline = monotonic() + 15
    while monotonic() < deadline:
        job = client.get(path).json()
        if job["status"] == status:
            return job
        assert job["status"] in ("queued", "running")
        sleep(0.05)
    pytest.fail(f"Timed out waiting for {status}")


def test_async_api_to_postgres_with_repair(backend):
    backend.worker = Thread(target=backend.run, args=(Mock(),))
    backend.worker.start()
    with TestClient(create_app(lambda: nullcontext(backend), api_key=KEY),
                    headers={"X-API-Key": KEY}, base_url="http://127.0.0.1") as client:
        assert client.get("/v1/ready").status_code == 200
        response = client.post("/v1/jobs", json={"problem": "Echo", "num_tests": 1})
        assert response.status_code == 202
        job_id = response.json()["id"]
        path = "/v1/jobs/" + job_id
        assert client.get("/v1/jobs").json()[0]["id"] == job_id
        for index, expected in enumerate(("waiting_tests", "waiting_code", "waiting_code")):
            job = wait_for(client, path, expected)
            review = job["review"]
            assert review["attempt"] == index
            assert backend.executor.execute.call_count == max(index - 1, 0)
            assert backend.runs.get_run(UUID(job_id)) is None
            if index:
                assert review["code"] == ("print(0)" if index == 1 else "print(input())")
            decision = {"review_id": review["id"], "approved": True}
            assert client.post(path + "/reviews", json=decision).status_code == 202
            assert client.post(path + "/reviews", json=decision).status_code == 409
        job = wait_for(client, path, "completed")
        assert job["result"]["status"] == "accepted"
        assert job["review"] is None
        assert backend.executor.execute.call_count == 2
        run = "/v1/runs/" + job_id
        assert client.get("/v1/runs").json()[0]["id"] == job_id
        assert client.get(run).json()["usage"]["total_tokens"] == 75
        assert [a["score"] for a in client.get(run + "/attempts").json()] == [0, 100]
        assert client.post(path + "/cancel").status_code == 409


def test_cancel_and_restart(backend):
    jobs = backend.jobs
    jobs.capacity = 1
    first = jobs.submit("Echo", 1)
    with pytest.raises(QueueFull):
        jobs.submit("blocked", 1)
    assert jobs.cancel(first.id).status == "cancelled"
    assert not backend.process_one()
    second = jobs.submit("Echo", 1)
    backend.process_one()
    jobs.recover()
    assert jobs.get(second.id).status == "waiting_tests"
    assert jobs.cancel(second.id).status == "cancelled"
    with pytest.raises(JobConflict):
        jobs.decide(second.id, "expired", True)
    third = jobs.submit("Echo", 1)
    jobs.claim()
    assert jobs.cancel(third.id).status == "cancelling"
    jobs.recover()
    assert jobs.get(third.id).status == "cancelled"
    fourth = jobs.submit("Echo", 1)
    jobs.claim()
    jobs.recover()
    assert jobs.get(fourth.id).status == "failed"
    backend.executor.execute.assert_not_called()


def test_rejection_after_worker_restart(backend):
    job = backend.jobs.submit("Echo", 1)
    backend.process_one()
    new_worker = Backend(backend.engine, backend.llm, backend.executor)
    review = new_worker.jobs.get(job.id).review
    new_worker.jobs.decide(job.id, review["id"], False)
    new_worker.process_one()
    assert new_worker.jobs.get(job.id).result["status"] == "tests_rejected"
    assert new_worker.runs.get_run(job.id).status == "tests_rejected"
    backend.executor.execute.assert_not_called()


def test_final_save_rollback(backend, monkeypatch):
    job = backend.jobs.submit("Echo", 1)
    backend.process_one()
    review = backend.jobs.get(job.id).review
    backend.jobs.decide(job.id, review["id"], False)
    save = backend.runs.save_run

    def fail(*args, **kwargs):
        save(*args, **kwargs)
        raise RuntimeError("failed after insert")

    monkeypatch.setattr(backend.runs, "save_run", fail)
    backend.process_one()
    assert backend.jobs.get(job.id).status == "failed"
    assert backend.runs.get_run(job.id) is None


def test_api_lifespan_and_single_worker(backend, monkeypatch):
    monkeypatch.setattr(runtime, "create_database_engine", lambda: backend.engine)
    monkeypatch.setattr(runtime, "GeminiClient", lambda: backend.llm)
    app = create_app(api_key=KEY)
    with TestClient(app, base_url="http://localhost", headers={"X-API-Key": KEY}) as client:
        assert client.get("/v1/ready").status_code == 200
        with pytest.raises(RuntimeError, match="already active"):
            with runtime.open_backend():
                pytest.fail("Duplicate worker admitted")
        service = app.state.services
    assert not service.worker.is_alive()
    backend.llm.client.close.assert_called_once()


def test_running_cancellation_stops_next_test(backend):
    job = backend.jobs.submit("Echo", 1)
    backend.process_one()
    for _ in range(2):
        review = backend.jobs.get(job.id).review
        backend.jobs.decide(job.id, review["id"], True)
        if review["kind"] == "code":
            def cancel_during_execution(*args, **kwargs):
                backend.jobs.cancel(job.id)
                return ExecutionResult(ExecutionStatus.SUCCESS, stdout="0")
            backend.executor.execute.side_effect = cancel_during_execution
        backend.process_one()
    assert backend.jobs.get(job.id).status == "cancelled"
    assert backend.llm.client.models.generate_content.call_count == 2
    backend.executor.execute.assert_called_once()
    assert backend.runs.get_run(job.id) is None
