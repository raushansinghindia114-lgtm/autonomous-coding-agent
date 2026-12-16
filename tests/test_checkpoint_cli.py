import json
import os
from datetime import datetime, timezone
from unittest.mock import Mock
from uuid import uuid4

import pytest
from sqlalchemy import delete

import main as cli
from src.database.checkpoint import postgres_checkpointer
from src.database.connection import create_database_engine, create_session_factory
from src.database.models import RunModel
from src.database.repositories.run_repository import RunRepository


@pytest.fixture
def model(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    llm = Mock(model="test-model")
    llm.generate.side_effect = [
        json.dumps([
            {"name": str(i), "input_data": str(i), "expected_output": str(i)}
            for i in range(6)
        ]),
        "print(input())"
    ]
    monkeypatch.setattr(cli, "GeminiClient", lambda: llm)
    return llm


def test_resume_never_falls_back_on_database_failure(model, monkeypatch, capsys):
    def unavailable(thread_id):
        raise ValueError("private connection details")

    monkeypatch.setattr(cli, "postgres_checkpointer", unavailable)
    cli.main(["--resume", str(uuid4())])
    output = capsys.readouterr().out
    assert "Checkpointed run failed" in output
    assert "private connection details" not in output
    model.generate.assert_not_called()


def test_offline_mode_retains_manual_review_and_report(
    model, monkeypatch, tmp_path
):
    checkpoint = Mock()
    monkeypatch.setattr(cli, "postgres_checkpointer", checkpoint)
    monkeypatch.setattr(cli, "create_database_engine", Mock(side_effect=OSError))
    monkeypatch.setattr(
        "builtins.input", Mock(side_effect=["Echo", "END", "APPROVE", "no"])
    )
    cli.main(["--no-checkpoint"])
    checkpoint.assert_not_called()
    report, = (tmp_path / "outputs").glob("*.json")
    assert json.loads(report.read_text(encoding="utf-8"))["result"]["status"] == "rejected"
    assert not list((tmp_path / "workspaces").iterdir())


@pytest.mark.skipif(
    os.getenv("RUN_DB_TESTS") != "1" or os.getenv("RUN_DOCKER_TESTS") != "1",
    reason="Requires PostgreSQL and Docker"
)
def test_cli_resume_to_real_docker_and_final_repository(
    model, monkeypatch, tmp_path, capsys
):
    thread = uuid4()
    monkeypatch.setattr(cli, "uuid4", lambda: thread)
    engine = create_database_engine()
    factory = create_session_factory(engine)
    repository = RunRepository(factory)
    try:
        monkeypatch.setattr(
            "builtins.input", Mock(side_effect=["Echo", "END", "APPROVE", "PAUSE"])
        )
        cli.main([])
        paused_at = datetime.now(timezone.utc)
        assert f"--resume {thread}" in capsys.readouterr().out
        assert repository.get_run(thread) is None
        assert not (tmp_path / "outputs").exists()
        assert not list((tmp_path / "workspaces").iterdir())

        monkeypatch.setattr("builtins.input", Mock(side_effect=["RUN"]))
        cli.main(["--resume", str(thread)])
        assert f"Run ID: {thread}" in capsys.readouterr().out
        row = repository.get_run(thread)
        assert row.created_at <= paused_at <= row.finished_at
        assert row.status == "accepted"
        assert row.model_name == "test-model"
        assert repository.get_best_attempt(thread).score == 100
        report = tmp_path / "outputs" / f"{thread}.json"
        payload = json.loads(report.read_text(encoding="utf-8"))
        assert payload["run_id"] == str(thread)
        assert payload["result"]["status"] == row.status
        assert model.generate.call_count == 2

        cli.main(["--resume", str(thread)])
        assert "not waiting" in capsys.readouterr().out
        assert len(list((tmp_path / "workspaces").iterdir())) == 1
    finally:
        try:
            with factory.begin() as session:
                session.execute(delete(RunModel).where(RunModel.id == thread))
            with postgres_checkpointer(thread) as saver:
                saver.delete_thread(str(thread))
        finally:
            engine.dispose()
