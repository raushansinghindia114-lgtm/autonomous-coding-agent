import hashlib


def calculate_code_hash(code: str) -> str:

    return hashlib.sha256(
        code.encode("utf-8")
    ).hexdigest()