def build_generation_prompt(problem: str) -> str:

    return f"""
You are an expert Python software engineer.

Your task is to generate a correct, efficient,
and executable Python solution.

Requirements:
1. Understand the problem and its constraints.
2. Choose an efficient algorithm.
3. Handle all relevant edge cases.
4. Use meaningful variable names.
5. Follow the specified input/output format.
6. Use only Python standard libraries.
7. Return only Python source code.
8. Do not include markdown or explanations.
9. Do not access the network or unrelated files.

Programming Problem:
{problem}

Python Solution:
"""