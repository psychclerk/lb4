"""Run the bundled example programs end to end (headless)."""

from pathlib import Path

import pytest

from liberty_basic import capture

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


def run(name, inputs=None):
    source = (EXAMPLES / name).read_text(encoding="utf-8")
    return capture(source, inputs=inputs)


def test_hello_example():
    assert run("hello.bas") == (
        "Hello from Liberty BASIC 4\n"
        "Hello, world!\n"
        "counting 1\ncounting 2\ncounting 3\ncounting 4\ncounting 5\n"
    )


def test_loops_example():
    output = run("loops.bas")
    assert "for/next sum: 55" in output
    assert "while/wend reached 128" in output
    assert "do/loop until: 3" in output
    assert "do while/loop: 4" in output
    assert "sum is big" in output


def test_subfunctions_example():
    output = run("subfunctions.bas")
    assert "factorial(6) = 720" in output
    assert "reverse$ = CISAB ytrebiL" in output
    assert "== SUB WITH AN ARGUMENT ==" in output
    assert "inside a gosub subroutine" in output
    assert "back from the gosub" in output


def test_sieve_example():
    output = run("sieve.bas")
    assert "primes below 100: 25" in output
    assert output.strip().splitlines()[-1].startswith("2 3 5 7 11 13")


def test_files_example(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    output = run("files.bas")
    assert "wrote numbers.txt" in output
    assert "read: 3 9 1" in output
    assert "pi is  3.14159" in output
    assert (tmp_path / "numbers.txt").exists()


def test_graphics_example_is_headless_safe():
    assert "The window is drawn" in run("graphics.bas")


def test_every_example_parses():
    from liberty_basic.parser import parse

    for path in sorted(EXAMPLES.glob("*.bas")):
        program = parse(path.read_text(encoding="utf-8"))
        assert program.code, path.name
        assert program.code[-1].op == "end", path.name


@pytest.mark.parametrize("path", sorted(EXAMPLES.glob("*.bas")), ids=lambda p: p.name)
def test_example_command_line_run(path):
    from liberty_basic.cli import main

    assert main(["--check", str(path)]) == 0
