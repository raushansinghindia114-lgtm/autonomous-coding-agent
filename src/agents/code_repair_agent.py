
from src.llm.base import BaseLLM

from src.prompts.debugging_prompt import (
    build_debugging_prompt
)

from src.utils.code_parser import (
    extract_code,
    validate_syntax
)
from src.utils.exceptions import InvalidGeneratedCode


class CodeRepairAgent:

    def __init__(self, llm: BaseLLM):
        self.llm = llm

    def repair(
        self,
        problem: str,
        code: str,
        feedback: dict
    ) -> str:

        if not problem.strip():
            raise ValueError("Problem cannot be empty")

        if not feedback:
            raise ValueError("Feedback cannot be empty")

        prompt = build_debugging_prompt(
            problem,
            code,
            feedback
        )

        response = self.llm.generate(prompt)

        repaired_code = extract_code(response)

        valid, error = validate_syntax(repaired_code)

        if not valid:
            raise InvalidGeneratedCode(
            repaired_code,
            f"Repaired code is invalid: {error}"
        )

        return repaired_code
