from src.utils.code_hash import calculate_code_hash


def test_identical_code():

    assert calculate_code_hash("print(10)") == \
           calculate_code_hash("print(10)")


def test_different_code():

    assert calculate_code_hash("print(10)") != \
           calculate_code_hash("print(20)")


def test_hash_length():

    assert len(calculate_code_hash("print(10)")) == 64