"""Resumable runs. Each independent sample owns one PostgreSQL graph thread."""
import json
import os
from uuid import UUID, uuid4, uuid5

from src.benchmarks.agent import FunctionAgent, PROFILES
from src.benchmarks.datasets import ROOT, SOURCES, load
from src.benchmarks.evaluation import BenchmarkTests, FunctionEvaluator
from src.benchmarks.metrics import sample_record, summary
from src.database.checkpoint import postgres_checkpointer
from src.execution.docker_executor import DockerExecutor
from src.orchestration.checkpointed_pipeline import CheckpointedPipeline, PendingReview
from src.orchestration.graph_solver import GraphSolver
from src.orchestration.pipeline import CodingPipeline
from src.utils.workspace_manager import WorkspaceManager

VERSION = 1


def save_json(path, data):
    temp = path.with_suffix(f".{uuid4().hex}.tmp")
    temp.write_text(json.dumps(data, indent=2, allow_nan=False), encoding="utf-8")
    os.replace(temp, path)


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def run_path(run_id: UUID):
    return ROOT / "runs" / str(UUID(str(run_id)))


def create_run(dataset, numbers, samples, repairs, profile, model, temperature):
    source = SOURCES[dataset]
    numbers = sorted(numbers)
    if (not numbers or not set(numbers) <= set(source.ids)
            or len(numbers) != len(set(numbers))):
        raise ValueError("Choose unique tasks from the official test split")
    if not 1 <= samples <= 100 or not 0 <= repairs <= 3 or profile not in PROFILES:
        raise ValueError("Use 1-100 samples, 0-3 repairs and a known profile")
    run_id = uuid4()
    path = run_path(run_id)
    path.mkdir(parents=True)
    spec = {
        "version": VERSION, "run_id": str(run_id), "dataset": dataset,
        "sha256": source.sha256, "tasks": numbers, "samples": samples,
        "repairs": repairs, "profile": profile, "model": model, "temperature": temperature
    }
    save_json(path / "manifest.json", spec)
    return run_id


def read_report(run_id):
    path = run_path(run_id)
    spec = read_json(path / "manifest.json")
    rows = [read_json(file) for file in sorted(path.glob("sample-*.json"))]
    return {"spec": spec, "summary": summary(spec, rows)}


def workflow_for(task, spec, llm, saver, executor):
    agent = FunctionAgent(llm, task.entry, spec["profile"])
    solver = GraphSolver(
        agent, agent, FunctionEvaluator(task, executor), WorkspaceManager(),
        max_repairs=spec["repairs"]
    )
    return CheckpointedPipeline(CodingPipeline(BenchmarkTests(task), solver), saver, llm.model)


def run(run_id, llm, temperature, review, *, prepare_only=False,
        checkpointer=postgres_checkpointer, executor=None, tasks=None):
    path = run_path(run_id)
    spec = read_json(path / "manifest.json")
    dataset = spec["dataset"]
    if (spec["run_id"] != str(run_id) or spec["version"] != VERSION
            or spec["sha256"] != SOURCES[dataset].sha256
            or spec["model"] != llm.model or spec["temperature"] != temperature):
        raise ValueError("Restore original model, temperature and dataset settings")
    if tasks is None:
        tasks = load(dataset)
    if executor is None:
        executor = DockerExecutor(timeout=10, max_output_bytes=65536)

    for number in spec["tasks"]:
        task = tasks[number]
        for sample in range(1, spec["samples"] + 1):
            output = path / f"sample-{number:03d}-{sample:03d}.json"
            if output.exists():
                continue
            thread = uuid5(run_id, f"{task.key}/{sample}")
            with checkpointer(thread) as saver:
                workflow = workflow_for(task, spec, llm, saver, executor)
                step = workflow.restore(thread)
                if step is None:
                    step = workflow.start(thread, task.problem, 1)
                if isinstance(step, PendingReview) and step.kind == "tests":
                    expected = BenchmarkTests(task).generate(task.problem, 1)
                    if step.problem != task.problem or step.test_cases != expected:
                        raise ValueError("Checkpoint does not match the verified suite")
                    # A fixed checksum-verified suite was selected at launch.
                    # No model-generated tests or code are approved here.
                    step = workflow.resume(step, True)
                if prepare_only and isinstance(step, PendingReview):
                    continue
                while isinstance(step, PendingReview):
                    if step.kind != "code" or step.problem != task.problem:
                        raise ValueError("Unexpected approval request")
                    decision = review(task, sample, step)
                    if decision is None:
                        return read_report(run_id)
                    step = workflow.resume(step, decision)
                record = sample_record(task, sample, step)
                save_json(output, record)
                print(f"{task.key} sample {sample} -> {record['status']}")
                if record["status"] == "system_error":
                    return read_report(run_id)
    return read_report(run_id)
