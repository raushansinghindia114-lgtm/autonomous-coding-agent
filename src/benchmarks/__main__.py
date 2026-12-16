"""Run from the repository root with python -m src.benchmarks."""
import argparse
import json
from uuid import UUID

from src.benchmarks.agent import PROFILES
from src.benchmarks.datasets import SOURCES, fetch, load
from src.benchmarks.metrics import compare
from src.benchmarks.runner import create_run, read_report, run, run_path, save_json


def review(task, sample, step):
    print(f"\n{task.key} sample {sample} attempt {step.attempt}")
    print(task.problem)
    print("\nCandidate solution")
    # Escape terminal controls while preserving ordinary multiline Python.
    print("".join(c if c.isprintable() or c in "\n\t" else ascii(c)[1:-1]
                  for c in step.code))
    decision = input("Type RUN to execute, REJECT to decline or PAUSE to stop: ").strip()
    if decision == "RUN":
        return True
    if decision == "REJECT":
        return False
    return None


def parser():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="command", required=True)
    commands.add_parser("fetch", help="Download pinned official data only")
    commands.add_parser("validate", help="Check hashes and parse both test splits")
    start = commands.add_parser("run")
    start.add_argument("dataset", choices=SOURCES)
    selection = start.add_mutually_exclusive_group()
    selection.add_argument("--tasks", type=int, nargs="+")
    selection.add_argument("--limit", type=int)
    selection.add_argument("--all", action="store_true")
    start.add_argument("--samples", type=int, default=1)
    start.add_argument("--repairs", type=int, default=0)
    start.add_argument("--profile", choices=PROFILES, default="baseline")
    resume = commands.add_parser("resume")
    for command in (start, resume):
        command.add_argument("--prepare-only", action="store_true",
                             help="Generate candidates and stop before execution")
    for command in (resume, commands.add_parser("report")):
        command.add_argument("id", type=UUID)
    diff = commands.add_parser("compare")
    diff.add_argument("before", type=UUID)
    diff.add_argument("after", type=UUID)
    return cli


def main(argv=None):
    args = parser().parse_args(argv)
    if args.command in ("fetch", "validate"):
        for name in SOURCES:
            if args.command == "fetch":
                fetch(name)
            print(name, len(load(name)), "verified test tasks")
        return
    if args.command == "compare":
        print(json.dumps(compare(read_report(args.before), read_report(args.after)), indent=2))
        return
    if args.command == "report":
        report = read_report(args.id)
        save_json(run_path(args.id) / "report.json", report)
        print(json.dumps(report, indent=2))
        return

    from src.config import Config
    from src.llm.gemini_client import GeminiClient
    if args.command == "run":
        tasks = load(args.dataset)
        limit = len(tasks) if args.all else 1 if args.limit is None else args.limit
        if not 1 <= limit <= len(tasks):
            raise ValueError("Invalid task limit")
        numbers = args.tasks if args.tasks is not None else sorted(tasks)[:limit]
        run_id = create_run(args.dataset, numbers, args.samples, args.repairs,
                            args.profile, Config.GEMINI_MODEL, Config.TEMPERATURE)
    else:
        run_id = args.id
    print(f"Resume with python -m src.benchmarks resume {run_id}")
    report = read_report(run_id)
    spec = report["spec"]
    remaining = report["summary"]["planned"] - report["summary"]["finished"]
    print(f"{spec['dataset']} / {spec['profile']} / {remaining} unfinished samples")
    print(f"Up to {remaining * (1 + spec['repairs'])} Gemini requests including repairs.")
    if remaining:
        if input("Type APPROVE to use the verified test suite and Gemini quota: ").strip() != "APPROVE":
            return
        llm = GeminiClient()
        try:
            report = run(run_id, llm, Config.TEMPERATURE, review,
                         prepare_only=args.prepare_only)
        finally:
            llm.client.close()
    save_json(run_path(run_id) / "report.json", report)
    print(json.dumps(report["summary"], indent=2))


if __name__ == "__main__":
    try:
        main()
    except (EOFError, KeyboardInterrupt):
        print("Stopped. Pending approvals remain in PostgreSQL.")
    except Exception as exc:
        print(f"Benchmark stopped ({type(exc).__name__}). Check dataset, settings and PostgreSQL.")
        raise SystemExit(1) from None
