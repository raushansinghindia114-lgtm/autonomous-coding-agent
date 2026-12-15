
import json
import re

from src.llm.base import BaseLLM
from src.evaluation.models import TestCase
from src.prompts.test_generation_prompt import (
    build_test_generation_prompt
)


class TestGeneratorAgent:

    def __init__(self, llm: BaseLLM):
        self.llm = llm

    def _parse_response(
        self,
        response: str
    ) -> list:

        if len(response) > 100000:
            raise ValueError("Test response too large")

        response = response.strip()

        match = re.fullmatch(
            r"```(?:json)?\s*(.*?)```",
            response,
            re.DOTALL | re.IGNORECASE
        )

        if match:
            response = match.group(1).strip()

        try:
            data = json.loads(response)

        except json.JSONDecodeError as e:
            raise ValueError(
                f"Invalid test case JSON: {e.msg}"
            ) from e

        if not isinstance(data, list):
            raise ValueError("Expected a JSON array")

        return data

    def _validate_test_cases(
        self,
        data: list,
        num_tests: int
    ) -> list[TestCase]:

        if len(data) != num_tests:
            raise ValueError(
                f"Expected {num_tests} test cases"
            )

        test_cases = []
        seen_inputs = set()

        for item in data:

            if not isinstance(item, dict):
                raise ValueError("Invalid test case object")

            required = {
                "name",
                "input_data",
                "expected_output"
            }

            if not required.issubset(item):
                raise ValueError("Missing test case fields")

            if not all(
                isinstance(item[key], str)
                for key in required
            ):
                raise ValueError("Fields must be strings")

            if not item["name"].strip():
                raise ValueError("Test name cannot be empty")

            if any(len(item[key]) > 4096 for key in required):
                raise ValueError("Test case field too large")

            input_data = item["input_data"]

            if input_data in seen_inputs:
                raise ValueError("Duplicate test case input")

            seen_inputs.add(input_data)

            test_cases.append(
                TestCase(
                    name=item["name"],
                    input_data=input_data,
                    expected_output=item["expected_output"]
                )
            )

        return test_cases

    def generate(
        self,
        problem: str,
        num_tests: int = 6
    ) -> list[TestCase]:

        if not problem.strip():
            raise ValueError("Problem cannot be empty")

        if not 1 <= num_tests <= 10:
            raise ValueError("Number of tests must be 1-10")

        prompt = build_test_generation_prompt(
            problem,
            num_tests
        )

        response = self.llm.generate(prompt)

        data = self._parse_response(response)

        return self._validate_test_cases(
            data,
            num_tests
        )
