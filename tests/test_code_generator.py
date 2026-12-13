import pytest

from src.llm.base import BaseLLM
from src.agents.code_generator import CodeGenerator


class MockLLM(BaseLLM):

    def __init__(self, response: str):
        self.response = response
        self.last_prompt = None

    def generate(self, prompt: str) -> str:

        self.last_prompt = prompt

        return self.response


def test_valid_code_generation():

    llm = MockLLM("print('Hello')")

    agent = CodeGenerator(llm)

    code = agent.generate("Print Hello")

    assert code == "print('Hello')"


def test_markdown_code_generation():

    llm = MockLLM("```python\nx = 10\n```")

    agent = CodeGenerator(llm)

    assert agent.generate("Assign x") == "x = 10"


def test_invalid_generated_code():

    llm = MockLLM("def invalid(")

    agent = CodeGenerator(llm)

    with pytest.raises(ValueError):

        agent.generate("Generate a function")


def test_empty_problem():

    llm = MockLLM("print('Hello')")

    agent = CodeGenerator(llm)

    with pytest.raises(
        ValueError,
        match="Problem cannot be empty"
    ):

        agent.generate("")

    assert llm.last_prompt is None


def test_empty_llm_response():

    llm = MockLLM("")

    agent = CodeGenerator(llm)

    with pytest.raises(ValueError):

        agent.generate("Generate code")


def test_prompt_passed_to_llm():

    llm = MockLLM("x = 10")

    agent = CodeGenerator(llm)

    problem = "Assign 10 to x"

    agent.generate(problem)

    assert problem in llm.last_prompt