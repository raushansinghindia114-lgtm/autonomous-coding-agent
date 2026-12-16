# Run the agent locally

The CLI and API share the same Gemini client, review graph, Docker sandbox and PostgreSQL run history. Keep the API on loopback. One trusted operator with the API key can read every job, inspect generated code and approve execution. This configuration has no per-user isolation.

## Windows setup

Use the existing Python 3.14 virtual environment and Docker Desktop. From the project directory run

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
docker compose up -d postgres
```

Keep the existing Gemini and PostgreSQL settings in the ignored `.env` file. The database settings use `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, `POSTGRES_HOST` and `POSTGRES_PORT`. The agent reads `GEMINI_API_KEY`, `GEMINI_MODEL` and `TEMPERATURE`. Ensure the existing application tables from `database/schema.sql` are present. On startup the API creates missing `agent_jobs` and `run_usage` tables. The checkpointer manages LangGraph tables. No volume reset is needed.

The sandbox requires the local `python:3.12-slim` image. Docker execution uses `--pull=never`.

On Windows the executor streams a framed copy of the approved source followed by test stdin into the read-only container. No host directory is mounted. Programs should use standard input and output. The virtual filename in tracebacks cannot be opened as a file. Other platforms use the original read-only bind mount by default. The executor constructor accepts `stream_source=False` to explicitly select that mount where Docker file sharing works.

## CLI

Run `.\.venv\Scripts\python.exe main.py`. Finish the problem with `END` on its own line. Use `APPROVE` for tests and `RUN` for each trusted candidate. Use `PAUSE` at a review and save the printed resume command. Resume with `python main.py --resume <thread-id>` in the activated environment. The optional `--no-checkpoint` mode works without resumable reviews. CLI reports are written under `outputs`.

## REST service

Set `AGENT_API_KEY` to a random printable ASCII value of at least 32 characters without spaces. Use a separate key from Gemini. The following PowerShell commands generate a temporary key without printing it and start the API. A new key is generated each time you run the first command. Omit it if you have configured a persistent key in your environment.

```powershell
$env:AGENT_API_KEY = .\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"
.\.venv\Scripts\python.exe -m uvicorn src.api.app:app --host 127.0.0.1 --port 8000 --workers 1 --no-access-log
```

The service uses a single background worker and a database lock. Use one Uvicorn process. The OpenAPI schema and interactive docs are available at [localhost](http://127.0.0.1:8000/docs). Supply the key in the `X-API-Key` header for all `/v1` routes. Never put credentials in a URL. For a client in another terminal, configure the same key securely in both processes.

| Method | Path | Purpose |
| --- | --- | --- |
| GET | /health | Process health |
| GET | /v1/ready | Worker and database readiness |
| POST | /v1/jobs | Queue a problem and receive a UUID with HTTP 202 |
| GET | /v1/jobs | Recent jobs, with optional limit of 1 to 100 |
| GET | /v1/jobs/{id} | Current state, pending review or completed result |
| POST | /v1/jobs/{id}/reviews | Decide the current review |
| POST | /v1/jobs/{id}/cancel | Request cancellation |
| GET | /v1/runs | Recent finished runs |
| GET | /v1/runs/{id} | Run details and recorded usage |
| GET | /v1/runs/{id}/attempts | Candidate code, scores and timings |

Submit a JSON object such as `{"problem":"Read an integer and print its square.","num_tests":3}`. Problem length is limited to 16,000 characters and the test count to 1 through 10. Poll the returned job ID. When status is `waiting_tests` or `waiting_code`, inspect the full `review`. Send `{"review_id":"<current review.id>","approved":false}` to reject. Use the boolean `true` only after checking the tests or code. Each repair requires a fresh decision. A stale decision returns HTTP 409. Use the API for API jobs and the CLI for CLI threads.

Queued and waiting jobs survive restart. Running jobs cancelled during a model call or test stop at the next check. Interrupted running jobs become `failed` on restart to avoid silently replaying side effects. A `completed` job has a final solver or pipeline outcome in `result.status`, which can include rejection or system error. Job completion and run history commit in one database transaction. Cancelled and failed jobs remain in the queue history. PostgreSQL keeps problems, code, test outputs and checkpoint data, so control database access and retention accordingly.

Requests support uncompressed JSON up to 64 KiB. The service allows 60 authenticated writes per minute and 100 active jobs including pending reviews. Polling is read-only. The service returns HTTP 429 when a limit is reached.

## Metrics and tracing

Each Gemini request records latency, status and reported token counts. Pipeline wall time includes review delays. Total Gemini latency excludes operator wait time. Missing counts or unpriced models produce a null estimate. Estimates use the [Google standard pricing table](https://ai.google.dev/gemini-api/docs/pricing) for `gemini-3.5-flash-lite`, including cache hits and thinking tokens. Adjust `src/observability/usage.py` for pricing changes or other models. Actual invoices depend on plan, discounts and free allowances.

Langfuse export defaults to off. To enable it set `AGENT_LANGFUSE_ENABLED=1`, `LANGFUSE_BASE_URL`, `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY` in the local environment and restart. Choose a trusted endpoint. The application sends operation names, model, numeric usage, timing, status and identifiers. It omits prompts, generated content and exception text. Search Langfuse using the run UUID without hyphens.

## Verification

```powershell
.\.venv\Scripts\python.exe -m pytest tests -q
$env:RUN_DB_TESTS = "1"
$env:RUN_DOCKER_TESTS = "1"
.\.venv\Scripts\python.exe -m pytest tests -q
```

Database integration tests require permission to create temporary test schemas. Docker tests use fixed test programs. Tests use simulated Gemini responses and local trace collection. The standalone Gemini demonstration outside `tests` can make a real API call.
