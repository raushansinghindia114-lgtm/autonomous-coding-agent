import pytest

from src.utils.code_parser import (
    extract_code,
    validate_syntax
)


@pytest.mark.parametrize("response,expected", [

    ("print('Hello')", "print('Hello')"),

    ("```python\nx = 10\n```", "x = 10"),

    ("```py\nx = 10\n```", "x = 10"),

    ("```\nx = 10\n```", "x = 10"),

    (
        "Here is your code:\n"
        "```python\nx = 10\n```\n"
        "Hope this helps!",
        "x = 10"
    ),

    ("", "")

])
def test_extract_code(response, expected):

    assert extract_code(response) == expected


@pytest.mark.parametrize("code,expected", [

    ("print('Hello')", True),

    ("def add(a, b):\n    return a + b", True),

    ("def add(a, b)\n    return a + b", False),

    ("x = ", False),

    ("", False),

    ("return 10", False),

    ("while True:\n    pass", True),

    ("print(10 / 0)", True)

])
def test_validate_syntax(code, expected):

    valid, error = validate_syntax(code)

    assert valid == expected

    if valid:
        assert error == ""
    else:
        assert error != ""