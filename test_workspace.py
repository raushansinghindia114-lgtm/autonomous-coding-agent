from src.utils.workspace_manager import WorkspaceManager

manager = WorkspaceManager()

workspace = manager.create_workspace()

manager.save_problem(
    workspace,
    "Implement addition in Python"
)

file_path = manager.save_code(
    workspace,
    "def add(a, b):\n    return a + b"
)

print("Task ID:", workspace.name)
print("Workspace:", workspace)
print("Code file:", file_path)

print("\nSaved code:")
print(file_path.read_text(encoding="utf-8"))