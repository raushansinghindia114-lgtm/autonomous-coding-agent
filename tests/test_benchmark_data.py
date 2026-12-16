import gzip
import hashlib
import json
from unittest.mock import Mock

import pytest

from src.benchmarks import datasets
from src.benchmarks.agent import FunctionAgent
from src.utils.exceptions import InvalidGeneratedCode


def human():
    return {
        "task_id": "HumanEval/0", "entry_point": "double",
        "prompt": 'import math\ndef double(x):\n    """Return twice x."""\n',
        "test": "def check(candidate):\n    assert candidate(491) == 982",
        "canonical_solution": "SOLUTION_SENTINEL"
    }


def mbpp(n=11):
    return {
        "task_id": n, "text": "Double a number.", "code": "SOLUTION_SENTINEL",
        "test_list": ["assert sorted(double(491)) == [982]"],
        "test_setup_code": "extra = 91", "challenge_test_list": ["assert False"]
    }


@pytest.mark.parametrize("name", ["humaneval", "mbpp"])
def test_verified_splits_and_isolation(tmp_path, monkeypatch, name):
    if name == "humaneval":
        raw = gzip.compress(json.dumps(human()).encode())
        ids = range(1)
    else:
        raw = b"\n".join(json.dumps(mbpp(i)).encode() for i in [1, 11, 511, 974])
        ids = range(11, 12)
    entry = datasets.SOURCES[name]
    src = datasets.Dataset(entry.url, hashlib.sha256(raw).hexdigest(), ids)
    monkeypatch.setitem(datasets.SOURCES, name, src)
    path = tmp_path / src.filename
    path.write_bytes(raw)
    task, = datasets.load(name, tmp_path).values()
    assert task.entry == "double"
    assert "SOLUTION_SENTINEL" not in repr(task)
    assert "491" not in task.problem
    if name == "mbpp":
        assert task.checks.startswith("extra = 91")
        assert "False" not in task.checks
    else:
        assert "check(double)" in task.checks
        assert task.preamble.strip() == "import math"
    path.write_bytes(b"modified")
    with pytest.raises(ValueError, match="Checksum"):
        datasets.load(name, tmp_path)
    with pytest.raises(ValueError, match="Checksum"):
        datasets.fetch(name, tmp_path)


def test_duplicate_and_missing_tasks(tmp_path, monkeypatch):
    raw = (json.dumps(mbpp()) + "\n").encode()
    for data, error in [(raw * 2, "Duplicate"), (raw, "Incomplete")]:
        src = datasets.Dataset("https://example.invalid/file", hashlib.sha256(data).hexdigest(),
                               range(11, 13))
        monkeypatch.setitem(datasets.SOURCES, "mbpp", src)
        (tmp_path / "file").write_bytes(data)
        with pytest.raises(ValueError, match=error):
            datasets.load("mbpp", tmp_path)


def test_shadowed_builtin():
    row = mbpp(126)
    row["test_list"] = ["assert sum(10, 15) == 6"]
    assert datasets.parse_task("mbpp", row).entry == "sum"


def test_prompts_do_not_include_checks_or_solutions():
    task = datasets.parse_task("humaneval", human())
    llm = Mock()
    llm.generate.return_value = "```python\ndef double(x): return x * 2\n```"
    agent = FunctionAgent(llm, task.entry, "optimized")
    code = agent.generate(task.problem)
    assert code.startswith("def double")
    agent.repair(task.problem, code, {"failures": [
        {"verdict": "wrong_answer", "stderr": "traceback containing hidden input"}
    ]})
    for call in llm.generate.call_args_list:
        prompt = call.args[0]
        assert all(secret not in prompt for secret in ("491", "982", "SOLUTION_SENTINEL", "hidden input"))
    assert "wrong_answer" in llm.generate.call_args.args[0]


@pytest.mark.parametrize("source", ["def other(): pass", "def double(", ""])
def test_optimized_rejects_invalid_function(source):
    llm = Mock()
    llm.generate.return_value = source
    with pytest.raises(InvalidGeneratedCode):
        FunctionAgent(llm, "double", "optimized").generate("Double a number")


@pytest.mark.skipif(not all((datasets.DATA / src.filename).is_file()
                            for src in datasets.SOURCES.values()), reason="Run benchmark fetch")
def test_all_official_test_splits_parse():
    for name in datasets.SOURCES:
        tasks = datasets.load(name)
        assert set(tasks) == set(datasets.SOURCES[name].ids)
        for task in tasks.values():
            compile(task.preamble, "<context>", "exec")
            compile(task.checks, "<checks>", "exec")
