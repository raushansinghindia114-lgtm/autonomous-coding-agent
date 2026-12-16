"""Load verified upstream data without importing or executing dataset code."""
import ast
import builtins
import gzip
import hashlib
import json
import urllib.request
from dataclasses import dataclass
from pathlib import Path

ROOT = Path("outputs/benchmarks")
DATA = ROOT / "data"


@dataclass(frozen=True)
class Dataset:
    url: str
    sha256: str
    ids: range

    @property
    def filename(self):
        return self.url.rsplit("/", 1)[1]


SOURCES = {
    "humaneval": Dataset(
        "https://raw.githubusercontent.com/openai/human-eval/"
        "463c980b59e818ace59f6f9803cd92c749ceae61/data/HumanEval.jsonl.gz",
        "b796127e635a67f93fb35c04f4cb03cf06f38c8072ee7cee8833d7bee06979ef",
        range(164)
    ),
    "mbpp": Dataset(
        "https://raw.githubusercontent.com/google-research/google-research/"
        "f82046ba5aabbbb427dbfd38a254d26bff08b533/mbpp/mbpp.jsonl",
        "ccf64ceae9c5403bf50a044cb6d505bfd2a2963ee58338ba268fd65beab92a9f",
        range(11, 511)
    )
}


@dataclass(frozen=True)
class Task:
    dataset: str
    number: int
    entry: str
    problem: str
    preamble: str
    checks: str

    @property
    def key(self):
        return f"{self.dataset}/{self.number}"


def parse_task(dataset: str, row: dict) -> Task:
    if dataset == "humaneval":
        number = int(row["task_id"].removeprefix("HumanEval/"))
        entry = row["entry_point"]
        prompt = row["prompt"]
        tree = ast.parse(prompt)
        definition = next(node for node in tree.body
                          if isinstance(node, ast.FunctionDef) and node.name == entry)
        preamble = "".join(prompt.splitlines(keepends=True)[:definition.lineno - 1])
        checks = row["test"] + "\ncheck(" + entry + ")\n"
    elif dataset == "mbpp":
        number = row["task_id"]
        tests = row["test_list"]
        if not tests:
            raise ValueError("Missing MBPP checks")
        nodes = [node for node in ast.walk(ast.parse(tests[0]))
                 if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)]
        # Task 126 intentionally shadows the built-in sum.
        target = next((node for node in nodes if not hasattr(builtins, node.func.id)), nodes[0])
        entry = target.func.id
        prompt = (row["text"] + f"\nRequired function: {entry} "
                  f"({len(target.args)} positional arguments in the example call).")
        if number == 367:
            prompt += "\nProvide Node(value) with left and right child attributes."
        preamble = ""
        checks = "\n".join([row.get("test_setup_code", ""), *tests])
    else:
        raise ValueError("Unsupported dataset")
    if not entry.isidentifier() or not any(isinstance(node, ast.Assert)
                                           for node in ast.walk(ast.parse(checks))):
        raise ValueError("Invalid benchmark task")
    return Task(dataset, number, entry, prompt, preamble, checks)


def _verify(source, data):
    if hashlib.sha256(data).hexdigest() != source.sha256:
        raise ValueError(f"Checksum mismatch for {source.filename}")


def fetch(dataset: str, directory: Path = DATA):
    source = SOURCES[dataset]
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / source.filename
    if path.exists():
        _verify(source, path.read_bytes())
        return
    with urllib.request.urlopen(source.url, timeout=30) as response:
        data = response.read(2_000_000)
    _verify(source, data)
    with path.open("xb") as file:
        file.write(data)


def load(dataset: str, directory: Path = DATA) -> dict[int, Task]:
    source = SOURCES[dataset]
    data = (directory / source.filename).read_bytes()
    _verify(source, data)
    if source.filename.endswith(".gz"):
        data = gzip.decompress(data)
    tasks = {}
    for line in data.splitlines():
        row = json.loads(line)
        if dataset == "mbpp" and row["task_id"] not in source.ids:
            continue
        task = parse_task(dataset, row)
        if task.number in tasks:
            raise ValueError("Duplicate task")
        tasks[task.number] = task
    if set(tasks) != set(source.ids):
        raise ValueError("Incomplete test split")
    return tasks
