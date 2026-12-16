"""Shared CLI and API wiring."""
from src.agents.code_generator import CodeGenerator
from src.agents.code_repair_agent import CodeRepairAgent
from src.agents.test_generator_agent import TestGeneratorAgent
from src.evaluation.evaluator import TestCaseEvaluator
from src.orchestration.graph_solver import GraphSolver
from src.orchestration.pipeline import CodingPipeline
from src.utils.workspace_manager import WorkspaceManager


def build_pipeline(llm, executor):
    solver = GraphSolver(
        generator=CodeGenerator(llm),
        repair_agent=CodeRepairAgent(llm),
        evaluator=TestCaseEvaluator(executor),
        workspace_manager=WorkspaceManager(),
        max_repairs=3,
        patience=2
    )
    return CodingPipeline(TestGeneratorAgent(llm), solver)
