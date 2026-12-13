from pathlib import Path
from uuid import uuid4


class WorkspaceManager:

    def __init__(self, base_dir: str = "workspaces"):

        self.base_dir = Path(base_dir).resolve()

        self.base_dir.mkdir(
            parents=True,
            exist_ok=True
        )

    def create_workspace(self) -> Path:

        task_id = str(uuid4())

        workspace = self.base_dir / task_id

        workspace.mkdir()

        return workspace

    def save_code(self, workspace: Path, code: str) -> Path:

        file_path = workspace / "solution.py"

        file_path.write_text(
            code,
            encoding="utf-8"
        )

        return file_path

    def save_problem(self, workspace: Path, problem: str) -> Path:

        file_path = workspace / "problem.txt"

        file_path.write_text(
            problem,
            encoding="utf-8"
        )

        return file_path