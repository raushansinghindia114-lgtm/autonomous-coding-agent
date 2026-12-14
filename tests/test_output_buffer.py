import pytest
from concurrent.futures import ThreadPoolExecutor

from src.execution.output_buffer import OutputBuffer


def test_normal_output():
    buffer = OutputBuffer(1024)

    buffer.append(b"Hello", "stdout")
    buffer.append(b"Error", "stderr")

    assert buffer.get_output() == ("Hello", "Error")
    assert not buffer.limit_exceeded.is_set()


def test_output_limit():
    buffer = OutputBuffer(100)

    buffer.append(b"A" * 200, "stdout")

    stdout, stderr = buffer.get_output()

    assert len(stdout) == 100
    assert buffer.limit_exceeded.is_set()


def test_combined_output_limit():
    buffer = OutputBuffer(100)

    buffer.append(b"A" * 60, "stdout")
    buffer.append(b"B" * 60, "stderr")

    stdout, stderr = buffer.get_output()

    assert len(stdout) == 60
    assert len(stderr) == 40
    assert buffer.limit_exceeded.is_set()


def test_exact_output_limit():
    buffer = OutputBuffer(100)

    buffer.append(b"A" * 100, "stdout")

    assert not buffer.limit_exceeded.is_set()


def test_concurrent_output():
    buffer = OutputBuffer(1000)

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(
            buffer.append, b"A" * 800, "stdout"
        )
        second = pool.submit(
            buffer.append, b"B" * 800, "stderr"
        )

        first.result()
        second.result()

    stdout, stderr = buffer.get_output()

    assert len(stdout) + len(stderr) == 1000
    assert buffer.limit_exceeded.is_set()