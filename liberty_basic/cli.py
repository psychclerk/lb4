"""Command line runner: ``lb4py program.bas``."""

from __future__ import annotations

import argparse
import os
import sys

from . import __version__
from .errors import LBError
from .parser import parse
from .runtime import ConsoleIO, Interpreter


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="lb4py",
        description="Run Liberty BASIC 4 programs (Python interpreter, wxPython graphics).",
    )
    parser.add_argument("program", nargs="?", help="path to a .bas program")
    parser.add_argument("-e", "--eval", metavar="CODE", help="run a statement string instead")
    parser.add_argument("--check", action="store_true", help="parse only, then exit")
    parser.add_argument("--dump", action="store_true", help="print the compiled instruction list")
    parser.add_argument(
        "--max-steps",
        type=int,
        default=40_000_000,
        metavar="N",
        help="instruction budget, protects against endless loops",
    )
    parser.add_argument("--version", action="version", version=f"lb4py {__version__}")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    options = parser.parse_args(argv)

    program_dir: str | None = None
    if options.eval:
        source = options.eval
        name = "<eval>"
    elif options.program:
        name = options.program
        program_dir = os.path.dirname(os.path.abspath(options.program))
        try:
            with open(options.program, "r", encoding="utf-8", errors="replace") as handle:
                source = handle.read()
        except OSError as error:
            print(f"lb4py: cannot read {options.program}: {error}", file=sys.stderr)
            return 2
    else:
        parser.print_help()
        return 2

    try:
        program = parse(source)
    except LBError as error:
        print(f"{name}: {error}", file=sys.stderr)
        return 1

    if options.dump:
        for position, instruction in enumerate(program.code):
            print(f"{position:5d} {instruction}")
    if options.check:
        print(f"{name}: ok ({len(program.code)} instructions)")
        return 0

    try:
        Interpreter(
            program,
            ConsoleIO(),
            max_steps=options.max_steps,
            program_dir=program_dir,
        ).run()
    except LBError as error:
        print(f"\n{name}: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\ninterrupted", file=sys.stderr)
        return 130
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
