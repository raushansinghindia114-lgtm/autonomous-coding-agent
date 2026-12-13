from src.utils.workspace_manager import WorkspaceManager


def test_base_directory_creation(tmp_path):

    base_dir = tmp_path / "workspaces"
    manager = WorkspaceManager(str(base_dir))

    assert manager.base_dir.exists()
    assert manager.base_dir.is_dir()


def test_create_workspace(tmp_path):

    manager = WorkspaceManager(str(tmp_path))
    workspace = manager.create_workspace()

    assert workspace.exists()
    assert workspace.is_dir()
    assert workspace.parent == tmp_path.resolve()


def test_unique_workspaces(tmp_path):

    manager = WorkspaceManager(str(tmp_path))

    first = manager.create_workspace()
    second = manager.create_workspace()

    assert first != second


def test_save_code(tmp_path):

    manager = WorkspaceManager(str(tmp_path))
    workspace = manager.create_workspace()

    code = "print('Hello World')"
    file = manager.save_code(workspace, code)

    assert file.exists()
    assert file.name == "solution.py"
    assert file.read_text(encoding="utf-8") == code


def test_save_problem(tmp_path):

    manager = WorkspaceManager(str(tmp_path))
    workspace = manager.create_workspace()

    problem = "Implement binary search"
    file = manager.save_problem(workspace, problem)

    assert file.exists()
    assert file.name == "problem.txt"
    assert file.read_text(encoding="utf-8") == problem