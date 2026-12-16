"""First-sample correctness and feedback-assisted success are separate metrics."""
from collections import Counter, defaultdict
from math import comb
from statistics import mean

from src.observability.usage import summarize
from src.orchestration.models import SolverStatus


def pass_at_k(n: int, correct: int, k: int) -> float:
    if not 1 <= k <= n or not 0 <= correct <= n:
        raise ValueError("Require 1 <= k <= n and 0 <= correct <= n")
    return 1.0 - comb(n - correct, k) / comb(n, k)


def sample_record(task, sample, completed):
    result = completed.result
    solution = result.solver_result
    attempts = solution.attempts if solution else []
    first = None
    if attempts:
        attempt = attempts[0]
        if attempt.report is not None and attempt.score is not None:
            first = attempt.report.all_passed
        elif len(attempts) > 1 or result.status in ("max_attempts", "stalled"):
            first = False
    invalid = (SolverStatus.REJECTED, SolverStatus.SYSTEM_ERROR)
    final = solution.success if solution and solution.status not in invalid else None
    return {
        "task": task.key, "sample": sample, "thread_id": str(completed.thread_id),
        "first_correct": first, "final_correct": final, "status": result.status,
        "attempts": len(attempts),
        "generation_seconds": sum(a.generation_time for a in attempts),
        "evaluation_seconds": sum(a.evaluation_time for a in attempts),
        "calls": result.llm_calls,
        "history": [a.to_dict() for a in attempts]
    }


def summary(spec, rows):
    expected = {(f"{spec['dataset']}/{number}", i)
                for number in spec["tasks"] for i in range(1, spec["samples"] + 1)}
    seen = {(row["task"], row["sample"]) for row in rows}
    if not seen <= expected or len(seen) != len(rows):
        raise ValueError("Unexpected or duplicate sample")
    first = defaultdict(list)
    for row in rows:
        if row["first_correct"] is not None:
            first[row["task"]].append(row["first_correct"])
    valid = sum(map(len, first.values()))
    final = [row["final_correct"] for row in rows if row["final_correct"] is not None]
    n = spec["samples"]
    scores = {}
    if valid == len(expected):
        for k in sorted({1, 5, 10, n}):
            if k <= n:
                scores[f"pass@{k}"] = mean(pass_at_k(n, sum(v), k) for v in first.values())
    usage = summarize([c for row in rows for c in row["calls"]])
    del usage["calls"]
    return {
        "planned": len(expected), "finished": len(rows), "scored_first": valid,
        "scored_final": len(final), "status_counts": dict(Counter(r["status"] for r in rows)),
        "first_passes": sum(sum(v) for v in first.values()), "first_pass": scores,
        "final_success_rate": mean(final) if len(final) == len(expected) else None,
        "recovered_by_repair": sum(r["first_correct"] is False and r["final_correct"] is True
                                   for r in rows),
        "attempts": sum(r["attempts"] for r in rows),
        "generation_seconds": sum(r["generation_seconds"] for r in rows),
        "evaluation_seconds": sum(r["evaluation_seconds"] for r in rows),
        "usage": usage
    }


def compare(left, right):
    a, b = left["spec"], right["spec"]
    for field in ("dataset", "sha256", "tasks", "samples", "model", "temperature", "version"):
        if a[field] != b[field]:
            raise ValueError(f"Unmatched benchmark setting: {field}")
    x, y = left["summary"], right["summary"]
    if x["final_success_rate"] is None or y["final_success_rate"] is None:
        raise ValueError("Comparison requires complete scored runs")
    result = {
        "first_pass_delta": y["first_pass"]["pass@1"] - x["first_pass"]["pass@1"],
        "final_success_delta": y["final_success_rate"] - x["final_success_rate"],
        "evaluation_seconds_delta": y["evaluation_seconds"] - x["evaluation_seconds"]
    }
    for field in ("total_tokens", "estimated_cost_usd", "latency_seconds"):
        before, after = x["usage"][field], y["usage"][field]
        result[field + "_delta"] = after - before if None not in (before, after) else None
    return result
