"""Liberty BASIC 4 interpreter, graphics engine and wxPython IDE.

Quick start::

    from liberty_basic import capture
    print(capture('for i = 1 to 3 : print i : next i'))

The command line entry points are ``lb4py`` (runner) and ``lbide`` (IDE).
"""

from __future__ import annotations

from .errors import LBCompileError, LBError, LBRuntimeError, LBStopped
from .parser import Parser, parse
from .program import Instr, Program, Routine
from .runtime import ConsoleIO, Interpreter, ProgramIO, run_source

__version__ = "0.1.0"

__all__ = [
    "ConsoleIO",
    "Instr",
    "Interpreter",
    "LBCompileError",
    "LBError",
    "LBRuntimeError",
    "LBStopped",
    "Parser",
    "Program",
    "ProgramIO",
    "Routine",
    "capture",
    "parse",
    "run_source",
]


def capture(
    source: str,
    inputs: list[str] | None = None,
    max_steps: int = 40_000_000,
    program_dir: str | None = None,
) -> str:
    """Run *source* headlessly and return everything it printed."""
    io = ProgramIO()
    pending = list(inputs or [])

    def read_line(prompt: str = "") -> str:
        io.write(prompt)
        return pending.pop(0) if pending else ""

    def read_chars(count: int) -> str:
        if not pending:
            return ""
        return pending.pop(0)[:count]

    io.read_line = read_line  # type: ignore[assignment]
    io.read_chars = read_chars  # type: ignore[assignment]
    run_source(source, io, max_steps=max_steps, program_dir=program_dir)
    return io.get_text()
