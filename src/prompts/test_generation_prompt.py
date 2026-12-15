
def build_test_generation_prompt(
    problem: str,
    num_tests: int = 6
) -> str:

    return f"""
You are an expert software testing engineer
and competitive programming problem setter.

Generate exactly {num_tests} distinct test cases
for the given programming problem.

Requirements:
1. Include normal test cases.
2. Include edge cases and boundary values.
3. Include challenging cases where appropriate.
4. Follow all problem constraints.
5. Follow the specified input and output format.
6. Calculate expected outputs independently.
7. Verify each expected output carefully.
8. Avoid duplicate test cases.
9. Keep test cases reasonably small.
10. Return only a valid JSON array.
11. Do not include markdown or explanations.

Each test case must contain:
- name: descriptive test case name
- input_data: standard input as a string
- expected_output: expected output as a string

Example JSON format:

[
    {{
        "name": "Normal case",
        "input_data": "10 20\\n",
        "expected_output": "30"
    }}
]

The example illustrates format only.
Generate test cases for the actual problem below.

Programming Problem:
{problem}

Test Cases:
"""
