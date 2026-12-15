
import json
import pytest

from unittest.mock import Mock

from src.llm.base import BaseLLM
from src.agents.test_generator_agent import (
    TestGeneratorAgent
)


VALID_CASES = [
    {
        "name": "Positive",
        "input_data": "10 20\n",
        "expected_output": "30"
    },
    {
        "name": "Negative",
        "input_data": "-10 5\n",
        "expected_output": "-5"
    }
]


@pytest.mark.parametrize("fenced", [True, False])
def test_valid_generation(fenced):

    llm = Mock(spec=BaseLLM)

    response = json.dumps(VALID_CASES)

    if fenced:
        response = f"```json\n{response}\n```"

    llm.generate.return_value = response

    agent = TestGeneratorAgent(llm)

    cases = agent.generate("Add two integers", 2)

    assert len(cases) == 2
    assert cases[0].expected_output == "30"
    assert cases[1].expected_output == "-5"

    prompt = llm.generate.call_args.args[0]

    assert "Add two integers" in prompt
    assert "exactly 2" in prompt


@pytest.mark.parametrize("response", [
    "Invalid JSON",

    "{}",

    json.dumps([
        {"name": "Missing fields"},
        VALID_CASES[1]
    ]),

    json.dumps([
        {**VALID_CASES[0], "input_data": 123},
        VALID_CASES[1]
    ]),

    json.dumps([
        VALID_CASES[0],
        VALID_CASES[0]
    ]),

    json.dumps([VALID_CASES[0]])
])
def test_invalid_response(response):

    llm = Mock(spec=BaseLLM)
    llm.generate.return_value = response

    agent = TestGeneratorAgent(llm)

    with pytest.raises(ValueError):
        agent.generate("Add two integers", 2)


def test_empty_problem():

    llm = Mock(spec=BaseLLM)
    agent = TestGeneratorAgent(llm)

    with pytest.raises(ValueError):
        agent.generate("")

    llm.generate.assert_not_called()


def test_invalid_test_count():

    llm = Mock(spec=BaseLLM)
    agent = TestGeneratorAgent(llm)

    with pytest.raises(ValueError):
        agent.generate("Add two integers", 0)

    llm.generate.assert_not_called()
