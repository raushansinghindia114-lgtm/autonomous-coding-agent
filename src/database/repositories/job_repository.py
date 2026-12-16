"""PostgreSQL job state transitions. Never hold a row lock during model or Docker work."""
from dataclasses import asdict
from uuid import uuid4

from sqlalchemy import func, select, text, update

from src.database.models import JobModel
from src.orchestration.checkpointed_pipeline import PendingReview
from src.utils.exceptions import JobConflict, JobNotFound, QueueFull

WAITING = ("waiting_tests", "waiting_code")
ACTIVE = ("queued", "running", "cancelling", *WAITING)


class JobRepository:
    def __init__(self, factory, capacity=100):
        self.factory = factory
        self.capacity = capacity

    def submit(self, problem, num_tests):
        with self.factory.begin() as db:
            db.execute(text("SELECT pg_advisory_xact_lock(483001)"))
            count = db.scalar(select(func.count()).select_from(JobModel).where(
                JobModel.status.in_(ACTIVE)
            ))
            if count >= self.capacity:
                raise QueueFull()
            job = JobModel(id=uuid4(), problem=problem, num_tests=num_tests, status="queued")
            db.add(job)
            db.flush()
            return job

    @staticmethod
    def _find(db, job_id, lock=False):
        job = db.get(JobModel, job_id, with_for_update=lock)
        if job is None:
            raise JobNotFound()
        return job

    def get(self, job_id):
        with self.factory() as db:
            return self._find(db, job_id)

    def list_jobs(self, limit):
        with self.factory() as db:
            return list(db.scalars(select(JobModel).order_by(
                JobModel.created_at.desc()).limit(limit)))

    def decide(self, job_id, review_id, approved):
        with self.factory.begin() as db:
            job = self._find(db, job_id, True)
            if (job.status not in WAITING or type(approved) is not bool
                    or job.review["id"] != review_id):
                raise JobConflict()
            job.decision = approved
            job.status = "queued"
            db.flush()
            return job

    def cancel(self, job_id):
        with self.factory.begin() as db:
            job = self._find(db, job_id, True)
            if job.status not in ACTIVE:
                raise JobConflict()
            job.status = "cancelling" if job.status in ("running", "cancelling") else "cancelled"
            job.review = job.decision = None
            db.flush()
            return job

    def claim(self):
        with self.factory.begin() as db:
            job = db.scalar(select(JobModel).where(JobModel.status == "queued")
                            .order_by(JobModel.updated_at, JobModel.id)
                            .limit(1).with_for_update(skip_locked=True))
            if job:
                job.status = "running"
                db.flush()
            return job

    def recover(self):
        # Called only after acquiring the exclusive worker lock.
        with self.factory.begin() as db:
            for before, after in (("running", "failed"), ("cancelling", "cancelled")):
                db.execute(update(JobModel).where(JobModel.status == before)
                           .values(status=after, review=None, decision=None))

    def finish(self, job_id, step=None, *, save=None):
        with self.factory.begin() as db:
            job = self._find(db, job_id, True)
            job.review = job.decision = None
            if job.status == "cancelling":
                job.status = "cancelled"
            elif job.status != "running":
                raise JobConflict()
            elif step is None:
                job.status = "failed"
            elif isinstance(step, PendingReview):
                job.status = "waiting_" + step.kind
                job.review = {
                    "id": step.interrupt_id, "kind": step.kind, "attempt": step.attempt,
                    "test_cases": [asdict(case) for case in step.test_cases],
                    "code": step.code
                }
            else:
                save(db, step)
                job.status = "completed"
                job.result = step.result.to_dict()
