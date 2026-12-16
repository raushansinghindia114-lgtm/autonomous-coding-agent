"""ASGI entry point. Bind to loopback for the single-operator deployment."""
from contextlib import asynccontextmanager
import logging
from uuid import UUID

from fastapi import APIRouter, FastAPI, HTTPException, Query, Security
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyHeader
from starlette.middleware.trustedhost import TrustedHostMiddleware
from src.api.security import RequestLimits

from src.api.schemas import (
    AttemptView, Decision, JobSummary, JobView, NewJob, RunSummary, RunView
)
from src.utils.exceptions import JobConflict, JobNotFound, QueueFull

_header = APIKeyHeader(name="X-API-Key")


def create_app(backend=None, *, api_key: str | None = None):
    @asynccontextmanager
    async def lifespan(app):
        import os
        from dotenv import load_dotenv

        load_dotenv()
        key = api_key if api_key is not None else os.getenv("AGENT_API_KEY", "")
        if len(key) < 32 or not key.isascii() or not key.isprintable() or " " in key:
            raise RuntimeError("Set AGENT_API_KEY to a random printable key of at least 32 characters")
        app.state.key = key.encode()
        if backend is None:
            from src.api.backend import open_backend
            factory = open_backend
        else:
            factory = backend
        with factory() as services:
            app.state.services = services
            yield

    app = FastAPI(title="Autonomous Coding Agent", version="1.0", lifespan=lifespan)
    app.add_middleware(RequestLimits)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])
    router = APIRouter(prefix="/v1", dependencies=[Security(_header)])

    @app.middleware("http")
    async def safe_errors(request, call_next):
        try:
            return await call_next(request)
        except Exception as exc:
            logging.getLogger(__name__).error("API error (%s)", type(exc).__name__)
            return JSONResponse({"detail": "Internal server error"}, status_code=500,
                                headers={"Cache-Control": "no-store"})

    @app.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        return JSONResponse({"detail": "Invalid request"}, status_code=422)

    @app.exception_handler(JobNotFound)
    async def missing(request, exc):
        return JSONResponse({"detail": "Job not found"}, status_code=404)

    @app.exception_handler(JobConflict)
    async def conflict(request, exc):
        return JSONResponse({"detail": "Job state or review changed"}, status_code=409)

    @app.exception_handler(QueueFull)
    async def full(request, exc):
        return JSONResponse({"detail": "Queue full"}, status_code=429,
                            headers={"Retry-After": "10"})

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @router.get("/ready")
    def ready():
        if not app.state.services.ready():
            raise HTTPException(503, "Service unavailable")
        return {"status": "ready"}

    @router.post("/jobs", status_code=202, response_model=JobSummary)
    def submit(body: NewJob):
        return app.state.services.jobs.submit(body.problem, body.num_tests)

    @router.get("/jobs", response_model=list[JobSummary])
    def jobs(limit: int = Query(20, ge=1, le=100)):
        return app.state.services.jobs.list_jobs(limit)

    @router.get("/jobs/{job_id}", response_model=JobView)
    def job(job_id: UUID):
        return app.state.services.jobs.get(job_id)

    @router.post("/jobs/{job_id}/reviews", status_code=202, response_model=JobSummary)
    def review(job_id: UUID, body: Decision):
        return app.state.services.jobs.decide(job_id, body.review_id, body.approved)

    @router.post("/jobs/{job_id}/cancel", status_code=202, response_model=JobSummary)
    def cancel(job_id: UUID):
        return app.state.services.jobs.cancel(job_id)

    @router.get("/runs", response_model=list[RunSummary])
    def runs(limit: int = Query(20, ge=1, le=100)):
        return app.state.services.runs.list_runs(limit)

    def find_run(run_id):
        run = app.state.services.runs.get_run(run_id)
        if run is None:
            raise HTTPException(404, "Run not found")
        return run

    @router.get("/runs/{run_id}", response_model=RunView)
    def run(run_id: UUID):
        view = RunView.model_validate(find_run(run_id))
        view.usage = app.state.services.runs.get_usage(run_id)
        return view

    @router.get("/runs/{run_id}/attempts", response_model=list[AttemptView])
    def attempts(run_id: UUID):
        find_run(run_id)
        return app.state.services.runs.get_attempts(run_id)

    app.include_router(router)
    return app


app = create_app()
