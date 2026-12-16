"""Single local worker with a durable queue and per-review database checkpoints."""
import logging
from contextlib import contextmanager
from threading import Event, Thread

import psycopg

from src.database.checkpoint import postgres_checkpointer
from src.database.connection import (
    build_database_url, check_connection, create_database_engine, create_session_factory
)
from src.database.models import JobModel, RunUsageModel
from src.database.repositories.job_repository import JobRepository
from src.database.repositories.run_repository import RunRepository
from src.execution.docker_executor import DockerExecutor
from src.llm.gemini_client import GeminiClient
from src.orchestration.checkpointed_pipeline import CheckpointedPipeline
from src.orchestration.factory import build_pipeline
from src.utils.exceptions import JobConflict

log = logging.getLogger(__name__)


class JobExecutor:
    """Check cancellation between tests without changing Docker's restrictions."""
    def __init__(self, executor, check):
        self.executor = executor
        self.check = check

    def execute(self, workspace, stdin=""):
        self.check()
        return self.executor.execute(workspace, stdin=stdin)


class JobLLM:
    def __init__(self, client, check):
        self.client = client
        self.check = check

    def generate(self, prompt):
        self.check()
        return self.client.generate(prompt)


class Backend:
    def __init__(self, engine, llm, executor, checkpointer=postgres_checkpointer):
        self.engine = engine
        factory = create_session_factory(engine)
        self.jobs = JobRepository(factory)
        self.runs = RunRepository(factory)
        self.llm = llm
        self.executor = executor
        self.checkpointer = checkpointer
        self.stop = Event()
        self.worker = None

    def ready(self):
        try:
            return self.worker.is_alive() and check_connection(self.engine)
        except Exception:
            return False

    def process_one(self):
        job = self.jobs.claim()
        if job is None:
            return False

        def check():
            if self.jobs.get(job.id).status != "running":
                raise JobConflict()

        def save(db, completed):
            self.runs.save_run(
                completed.result, self.llm.model, pipeline.solver.max_repairs,
                pipeline.solver.patience, completed.started_at, job.id, session=db
            )

        try:
            pipeline = build_pipeline(JobLLM(self.llm, check), JobExecutor(self.executor, check))
            with self.checkpointer(job.id) as saver:
                workflow = CheckpointedPipeline(pipeline, saver, self.llm.model)
                if job.review is None:
                    step = workflow.start(job.id, job.problem, job.num_tests)
                else:
                    pending = workflow.pending(job.id)
                    if pending.interrupt_id != job.review["id"]:
                        raise JobConflict()
                    step = workflow.resume(pending, job.decision)
                self.jobs.finish(job.id, step, save=save)
        except Exception as exc:
            log.error("Job %s failed (%s)", job.id, type(exc).__name__)
            self.jobs.finish(job.id)
        return True

    def run(self, guard):
        while not self.stop.is_set():
            try:
                guard.execute("SELECT 1")
                if not self.process_one():
                    self.stop.wait(0.5)
            except Exception as exc:
                log.error("Worker stopped (%s)", type(exc).__name__)
                return


@contextmanager
def open_backend():
    params = build_database_url().translate_connect_args(username="user", database="dbname")
    with psycopg.connect(**params, connect_timeout=5, autocommit=True) as guard:
        if not guard.execute("SELECT pg_try_advisory_lock(483002)").fetchone()[0]:
            raise RuntimeError("Another API worker is already active")
        engine = create_database_engine()
        try:
            for table in (RunUsageModel.__table__, JobModel.__table__):
                table.create(engine, checkfirst=True)
            llm = GeminiClient()
            service = Backend(engine, llm, DockerExecutor(timeout=10, max_output_bytes=65536))
            service.jobs.recover()
            service.worker = Thread(target=service.run, args=(guard,), name="job-worker")
            service.worker.start()
            try:
                yield service
            finally:
                service.stop.set()
                service.worker.join()
                llm.client.close()
        finally:
            engine.dispose()
