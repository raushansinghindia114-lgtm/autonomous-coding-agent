import re
import ast


def extract_code(response: str) -> str:

    pattern = r"```(?:python|py)?[ \t]*\r?\n(.*?)```"

    match = re.search(
        pattern,
        response,
        re.DOTALL | re.IGNORECASE
    )

    if match:
        return match.group(1).strip()

    return response.strip()


def validate_syntax(code: str) -> tuple[bool, str]:

    if not code.strip():
        return False, "Generated code is empty"

    try:
        ast.parse(code)
        compile(code, "<generated_code>", "exec")

        return True, ""

    except SyntaxError as e:

        error = (
            f"Syntax error at line {e.lineno}, "
            f"column {e.offset}: {e.msg}"
        )

        return False, error