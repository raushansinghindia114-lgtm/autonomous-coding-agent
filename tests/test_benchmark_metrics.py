import pytest

from src.benchmarks.metrics import compare, pass_at_k, summary


def test_estimator():
    assert pass_at_k(5, 1, 1) == pytest.approx(0.2)
    assert pass_at_k(5, 2, 2) == pytest.approx(0.7)
    assert pass_at_k(3, 0, 3) == 0
    assert pass_at_k(3, 3, 2) == 1


@pytest.mark.parametrize("n,c,k", [(2, 3, 1), (5, -1, 1), (3, 1, 4), (3, 1, 0)])
def test_bad_estimator(n, c, k):
    with pytest.raises(ValueError):
        pass_at_k(n, c, k)


def settings():
    return dict(dataset="mbpp", tasks=[11, 12], samples=2, model="mock", version=1,
                sha256="test", temperature=0.2)


def rows():
    return [
        dict(task=f"mbpp/{n}", sample=i, first_correct=n == 11 and i == 1,
             final_correct=n == 11, status="accepted" if n == 11 else "max_attempts",
             attempts=1, generation_seconds=0.1, evaluation_seconds=0.2, calls=[])
        for n in (11, 12) for i in (1, 2)
    ]


def test_separate_first_and_repaired_scores():
    report = summary(settings(), rows())
    assert report["first_pass"] == {"pass@1": 0.25, "pass@2": 0.5}
    assert report["final_success_rate"] == 0.5
    assert report["recovered_by_repair"] == 1
    assert report["first_passes"] == 1


def test_incomplete_invalid_and_duplicate_samples():
    data = rows()
    assert summary(settings(), data[:-1])["first_pass"] == {}
    data[0].update(first_correct=None, final_correct=None, status="rejected")
    result = summary(settings(), data)
    assert result["first_pass"] == {}
    assert result["final_success_rate"] is None
    assert result["scored_first"] == 3
    with pytest.raises(ValueError, match="duplicate"):
        summary(settings(), data + [data[0]])


def test_paired_comparison():
    left = dict(spec=settings(), summary=summary(settings(), rows()))
    improved = rows()
    improved[1]["first_correct"] = True
    right = dict(spec=settings(), summary=summary(settings(), improved))
    assert compare(left, right)["first_pass_delta"] == 0.25
    right["spec"]["temperature"] = 0.7
    with pytest.raises(ValueError, match="temperature"):
        compare(left, right)
    right = dict(spec=settings(), summary=summary(settings(), improved[:-1]))
    with pytest.raises(ValueError, match="complete"):
        compare(left, right)
