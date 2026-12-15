
import pytest

from unittest.mock import Mock

from src.llm.base import BaseLLM
from src.agents.code_repair_agent import CodeRepairAgent


@pytest.mark.parametrize("response", [
    "print(a + b)",
    "```python\nprint(a + b)\n```"
])
def test_successful_repair(response):

    llm = Mock(spec=BaseLLM)
    llm.generate.return_value = response

    agent = CodeRepairAgent(llm)

    repaired = agent.repair(
        "Add two integers",
        "print(abs(a + b))",
        {"verdict": "wrong_answer"}
    )

    assert repaired == "print(a + b)"


@pytest.mark.parametrize("response", [
    "def invalid(",
    ""
])
def test_invalid_repair(response):

    llm = Mock(spec=BaseLLM)
    llm.generate.return_value = response

    agent = CodeRepairAgent(llm)

    with pytest.raises(
        ValueError,
        match="Repaired code is invalid"
    ):
        agent.repair(
            "Add two integers",
            "print(a - b)",
            {"verdict": "wrong_answer"}
        )


def test_empty_problem():

    llm = Mock(spec=BaseLLM)
    agent = CodeRepairAgent(llm)

    with pytest.raises(ValueError):
        agent.repair("", "print(10)", {"error": "WA"})

    llm.generate.assert_not_called()


def test_empty_feedback():

    llm = Mock(spec=BaseLLM)
    agent = CodeRepairAgent(llm)

    with pytest.raises(ValueError):
        agent.repair("Print 10", "print(20)", {})

    llm.generate.assert_not_called()


def test_feedback_passed_to_llm():

    llm = Mock(spec=BaseLLM)
    llm.generate.return_value = "print(a + b)"

    agent = CodeRepairAgent(llm)

    agent.repair(
        "Add two integers",
        "print(abs(a + b))",
        {
            "input": "-10 5",
            "expected_output": "-5",
            "actual_output": "5"
        }
    )

    prompt = llm.generate.call_args.args[0]

    assert "Add two integers" in prompt
    assert "print(abs(a + b))" in prompt
    assert "-10 5" in prompt
    assert "expected_output" in prompt


def test_llm_failure():

    llm = Mock(spec=BaseLLM)
    llm.generate.side_effect = RuntimeError("API unavailable")

    agent = CodeRepairAgent(llm)

    with pytest.raises(RuntimeError, match="API unavailable"):
        agent.repair(
            "Add two integers",
            "print(a - b)",
            {"verdict": "wrong_answer"}
        )
