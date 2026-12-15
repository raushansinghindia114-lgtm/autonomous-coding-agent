import code

from src.llm.base import BaseLLM
from src.utils.exceptions import InvalidGeneratedCode
from src.prompts.generation_prompt import build_generation_prompt

from src.utils.code_parser import (
    extract_code,
    validate_syntax
)


class CodeGenerator:

    def __init__(self, llm: BaseLLM):
        self.llm = llm

    def generate(self, problem: str) -> str:

        if not problem.strip():
            raise ValueError("Problem cannot be empty")

        prompt = build_generation_prompt(problem)

        response = self.llm.generate(prompt)

        code = extract_code(response)

        valid, error = validate_syntax(code)

        if not valid:
            raise InvalidGeneratedCode(code, error)

        return code