"""``python -m liberty_basic`` opens the IDE (falls back to the CLI)."""

from __future__ import annotations

import sys


def main() -> int:
    argv = sys.argv[1:]
    if argv and argv[0] in ("-h", "--help", "-e", "--eval", "--check", "--dump", "--version"):
        from .cli import main as cli_main

        return cli_main(argv)
    try:
        from .ide import main as ide_main
    except Exception as error:  # pragma: no cover - wx missing
        print(f"the IDE needs wxPython ({error}); running the code in the console instead")
        from .cli import main as cli_main

        return cli_main(argv)
    return ide_main(argv)


if __name__ == "__main__":
    raise SystemExit(main())
