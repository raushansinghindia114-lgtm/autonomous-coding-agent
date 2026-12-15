
import json

from src.utils.report_manager import ReportManager


def test_save_report(tmp_path):

    manager = ReportManager(str(tmp_path))

    path = manager.save_report({
        "status": "accepted",
        "score": 100
    })

    assert path.exists()
    assert path.suffix == ".json"

    data = json.loads(
        path.read_text(encoding="utf-8")
    )

    assert data["result"]["status"] == "accepted"
    assert data["result"]["score"] == 100

    assert "run_id" in data
    assert "created_at" in data


def test_unique_reports(tmp_path):

    manager = ReportManager(str(tmp_path))

    first = manager.save_report({"score": 50})
    second = manager.save_report({"score": 100})

    assert first != second
    assert first.exists()
    assert second.exists()


def test_directory_creation(tmp_path):

    directory = tmp_path / "outputs" / "reports"

    manager = ReportManager(str(directory))

    assert directory.exists()
    assert manager.base_dir == directory.resolve()


def test_unicode_report(tmp_path):

    manager = ReportManager(str(tmp_path))

    path = manager.save_report({
        "message": "Score: 100% ✓"
    })

    data = json.loads(
        path.read_text(encoding="utf-8")
    )

    assert data["result"]["message"] == "Score: 100% ✓"
