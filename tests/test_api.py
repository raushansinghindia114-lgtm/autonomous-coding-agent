from contextlib import nullcontext
from datetime import datetime, timezone
from unittest.mock import Mock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from src.api.app import create_app
from src.utils.exceptions import JobConflict, JobNotFound, QueueFull

KEY = "test" * 12
HEADERS = {"X-API-Key": KEY}


@pytest.fixture
def services():
    return Mock()


@pytest.fixture
def client(services):
    with TestClient(create_app(lambda: nullcontext(services), api_key=KEY),
                    headers=HEADERS, base_url="http://127.0.0.1") as session:
        yield session


def test_submit_and_approve(client, services):
    now = datetime.now(timezone.utc)
    job_id = uuid4()
    summary = dict(id=job_id, status="queued", created_at=now, updated_at=now)
    services.jobs.submit.return_value = summary
    response = client.post("/v1/jobs", json={"problem": " Echo "})
    assert response.status_code == 202
    services.jobs.submit.assert_called_once_with("Echo", 6)
    assert response.json()["id"] == str(job_id)
    services.jobs.decide.return_value = summary
    request = {"review_id": "a" * 32, "approved": False}
    assert client.post(f"/v1/jobs/{job_id}/reviews", json=request).status_code == 202
    services.jobs.decide.assert_called_once_with(job_id, "a" * 32, False)


def test_api_status_codes(client, services):
    job = f"/v1/jobs/{uuid4()}"
    services.jobs.get.side_effect = JobNotFound()
    services.jobs.cancel.side_effect = JobConflict()
    services.jobs.submit.side_effect = QueueFull()
    services.runs.get_run.return_value = None
    assert client.get(job).status_code == 404
    assert client.post(job + "/cancel").status_code == 409
    assert client.post("/v1/jobs", json={"problem": "test"}).status_code == 429
    assert client.get(f"/v1/runs/{uuid4()}").status_code == 404
    assert client.get("/health").status_code == 200
    services.ready.return_value = False
    assert client.get("/v1/ready").status_code == 503


@pytest.mark.parametrize("key", ["", "short", "A" * 31, " " * 40, "ç" * 32])
def test_no_weak_default_key(key):
    with pytest.raises(RuntimeError, match="AGENT_API_KEY"):
        with TestClient(create_app(lambda: nullcontext(Mock()), api_key=key)):
            pytest.fail("Invalid key accepted")


def test_all_private_routes_require_key(client, services):
    client.headers.pop("X-API-Key")
    for path, methods in client.get("/openapi.json").json()["paths"].items():
        if path.startswith("/v1/"):
            for method in methods:
                assert client.request(method, path).status_code == 401
    assert client.get("/v1/jobs", headers={"X-API-Key": "wrong"}).status_code == 401
    assert client.get("/v1/jobs", headers=[("X-API-Key", KEY)] * 2).status_code == 401
    assert client.get("/health").status_code == 200
    assert client.get("/health", headers={"Host": "other.invalid"}).status_code == 400
    services.jobs.submit.assert_not_called()


@pytest.mark.parametrize("body", [
    {"problem": " "}, {"problem": "x" * 16001}, {"problem": "a\x00b"},
    {"problem": "Echo", "num_tests": 11}, {"problem": "Echo", "num_tests": True},
    {"problem": "Echo", "approved": True}, {"problem": "Echo", "num_tests": "2"}
])
def test_invalid_jobs_never_queued(client, services, body):
    response = client.post("/v1/jobs", json=body)
    assert response.status_code == 422
    assert response.json() == {"detail": "Invalid request"}
    services.jobs.submit.assert_not_called()


@pytest.mark.parametrize("decision", ["true", 1, None, {}, "RUN"])
def test_strict_approval(client, services, decision):
    path = f"/v1/jobs/{uuid4()}/reviews"
    assert client.post(path, json={"review_id": "a" * 32, "approved": decision}).status_code == 422
    services.jobs.decide.assert_not_called()


def test_request_limits_and_headers(client, services):
    assert client.post("/v1/jobs", content="abc").status_code == 415
    assert client.post("/v1/jobs", json={"problem": "x" * 65536}).status_code == 413
    response = client.post("/v1/jobs", content=iter([b"x" * 33000] * 2),
                           headers={"Content-Type": "application/json"})
    assert response.status_code == 413
    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert client.get("/v1/jobs?limit=999").status_code == 422
    services.jobs.submit.assert_not_called()


def test_rate_limit(client):
    for _ in range(60):
        assert client.post("/v1/jobs", json={}).status_code == 422
    response = client.post("/v1/jobs", json={})
    assert response.status_code == 429
    assert "Retry-After" in response.headers


def test_unexpected_errors_are_private(client, services, caplog):
    services.jobs.get.side_effect = RuntimeError("sensitive-value")
    response = client.get(f"/v1/jobs/{uuid4()}")
    assert response.status_code == 500
    assert "sensitive-value" not in response.text + caplog.text
    assert KEY not in response.text + caplog.text
