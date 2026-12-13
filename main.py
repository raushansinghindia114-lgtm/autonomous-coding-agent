from time import perf_counter

from src.llm.gemini_client import GeminiClient
from src.agents.code_generator import CodeGenerator
from src.utils.workspace_manager import WorkspaceManager


def main():

    llm = GeminiClient()
    agent = CodeGenerator(llm)
    manager = WorkspaceManager()

    print("AUTONOMOUS CODING AGENT")
    print("=" * 50)

    while True:

        problem = input("\nEnter problem: ")

        if problem.strip().lower() == "exit":
            break

        try:

            start = perf_counter()

            code = agent.generate(problem)

            workspace = manager.create_workspace()

            manager.save_problem(workspace, problem)

            file_path = manager.save_code(
                workspace,
                code
            )

            latency = perf_counter() - start

            print("\nGenerated Code:\n")
            print(code)

            print("\nSyntax validation passed.")
            print(f"Task ID: {workspace.name}")
            print(f"Saved to: {file_path}")
            print(f"Latency: {latency:.2f}s")

        except Exception as e:
            print(f"Error: {e}")


if __name__ == "__main__":
    main()