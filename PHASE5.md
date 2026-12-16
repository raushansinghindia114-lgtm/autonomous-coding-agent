# Phase 5 benchmark guide

Run the following commands from the repository root in PowerShell. The benchmark uses the Phase 4 PostgreSQL checkpointer, Gemini client, usage tracking, graph solver and Docker restrictions. See [Phase 4 setup](PHASE4.md) for prerequisites.

## Data and protocol

```powershell
.\.venv\Scripts\python.exe -m src.benchmarks fetch
.\.venv\Scripts\python.exe -m src.benchmarks validate
```

The downloader verifies SHA-256 digests on every load. The cached upstream files stay in the ignored `outputs/benchmarks/data` directory. A digest mismatch stops the run. Upstream revision URLs and hashes are in [datasets.py](src/benchmarks/datasets.py).

| Dataset | Scored split | Model input | Grading |
| --- | --- | --- | --- |
| [OpenAI HumanEval](https://github.com/openai/human-eval) | IDs 0–163 | Published prompt including signature and docstring | Load the public preamble, then the candidate module, then call the published check on the entry point |
| [Google Research MBPP](https://github.com/google-research/google-research/tree/master/mbpp) | Original test IDs 11–510 | Problem text, required function name and positional argument count | Execute setup and all three standard assertions, excluding supplementary challenge cases |

These are **function-level, full-module** runs. HumanEval requests a complete function instead of a continuation. MBPP uses the function interface inferred from the tests and withholds the test examples. The setup for MBPP/367 also requires a Node class. Treat results as measurements of this protocol. Published papers may use different prompts, examples, sampling settings and timeouts.

Reference implementations are discarded when tasks are parsed. Only public task information enters the initial prompt. On repairs the agent gets its own last candidate and either a failure category or a syntax diagnostic. The hidden grading source, raw output and traceback stay out of model feedback. Public HumanEval docstrings can contain examples.

## Running and resuming

Start with one task. Each command creates a separate run ID. The default is one sample of the first task with no repairs.

```powershell
.\.venv\Scripts\python.exe -m src.benchmarks run humaneval --tasks 0
.\.venv\Scripts\python.exe -m src.benchmarks run mbpp --tasks 11
```

1. Check the dataset, profile, sample count and maximum Gemini request count. Type `APPROVE` to authorize the fixed suite and quota use.
2. Inspect the source shown at every review, including repaired code. Type `RUN` to execute only that candidate. Type `REJECT` to end the sample without executing it. Type `PAUSE` to leave the current review pending.
3. Use the printed run UUID to resume with the same model, temperature, data and project directory. Use the benchmark resume command for these threads.

```powershell
.\.venv\Scripts\python.exe -m src.benchmarks resume <run-id>
.\.venv\Scripts\python.exe -m src.benchmarks report <run-id>
```

Use `--prepare-only` to spend generation quota and leave candidates waiting in PostgreSQL without executing them. Use `--limit N` for the first N tasks, `--tasks 11 12 13` for specific IDs or `--all` for a full split. Each independent sample uses a separate checkpoint thread. The runner skips saved results and can reconstruct a completed sample from PostgreSQL if writing its local result was interrupted. Mid-node crashes are not automatically replayed. A system error stops the batch. Resuming continues past the recorded failed sample and preserves the incomplete score.

The run directory `outputs/benchmarks/runs/<run-id>/` contains the manifest, individual sample JSON files with attempts and usage, and the aggregate report. Reports can be regenerated from sample files. Keep the directory and PostgreSQL data private. The CLI does not add benchmark attempts to normal application run history.

## Comparing settings

```powershell
.\.venv\Scripts\python.exe -m src.benchmarks run mbpp --limit 5 --profile baseline --samples 2
.\.venv\Scripts\python.exe -m src.benchmarks run mbpp --limit 5 --profile optimized --samples 2
.\.venv\Scripts\python.exe -m src.benchmarks compare <baseline-id> <optimized-id>
```

The optimized profile asks for boundary and complexity checks and rejects a missing function definition before starting Docker. It is an experiment. Measure its effect with matched samples before selecting a default. To measure repair benefit separately, hold the profile constant and change `--repairs` from 0 to 1, 2 or 3. Only the initial generation contributes to pass@k. Retries depend on prior feedback.

- The [HumanEval estimator](https://github.com/openai/human-eval/blob/master/human_eval/evaluation.py) averages `1 - C(n-c,k)/C(n,k)` over tasks, where n counts independent generations and c counts correct initial candidates. Available k values include 1, 5, 10 and n when supported.
- A rejected or unscorable first attempt leaves aggregate pass@k unavailable. A rejected repair preserves an already scored initial attempt. Final success requires complete final outcomes. Check the planned, finished and scored counts.
- Comparison reports the second run minus the first. Scores are fractions. A change of 0.05 equals five percentage points. Model, temperature, dataset digest, task set, protocol version and sample count must match.
- Generation and evaluation time exclude manual review. Usage and estimated costs include repairs. Missing provider usage or unavailable pricing produces null fields.

## Local verification

The two official splits parsed successfully. Fixed test programs exercised HumanEval/0 and MBPP/11 with an intentional failure followed by a successful correction. These tests verify the harness and recovery path. They provide no estimate of Gemini accuracy.

On this Windows machine, one warm-up followed by four paired trials alternating execution order gave the following Docker times for the same fixed MBPP/11 program and three assertions.

| Strategy | Median time | Container launches per candidate |
| --- | ---: | ---: |
| Separate assertion runs | 1.972 s | 3 |
| Grouped suite | 0.611 s | 1 |

Grouping reduced the median by 69% in this fixture. Raw timings are stored locally in `outputs/benchmarks/fixture-timing.json`. Each grouped task shares one 10-second time budget and one module state. The sandbox checks for a fresh completion marker to catch an early exit. The candidate and checks share a Python process, so manual review remains important. This grader assumes cooperative submissions.

```powershell
$env:RUN_DB_TESTS = "1"
$env:RUN_DOCKER_TESTS = "1"
.\.venv\Scripts\python.exe -m pytest tests -q
```
