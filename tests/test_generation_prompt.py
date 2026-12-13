from src.prompts.generation_prompt import (
    build_generation_prompt
)


def test_problem_in_prompt():

    problem = "Implement binary search"

    prompt = build_generation_prompt(problem)

    assert problem in prompt


def test_prompt_contains_instructions():

    prompt = build_generation_prompt("Implement addition")

    assert "Python" in prompt
    assert "Return only Python source code" in prompt