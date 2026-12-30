"""Compiled program representation: instructions, labels and routines."""

from __future__ import annotations

from .errors import LBCompileError


class Instr:
    """A single executable step produced by the parser.

    Attributes are stored per instance so each instruction only carries what it
    needs (``var``, ``expr``, ``target`` ...).  ``target`` is always an index
    into :attr:`Program.code` once the program has been resolved.
    """

    __slots__ = ("op", "line", "__dict__")

    def __init__(self, op: str, line: int | None = None, **fields: object):
        self.op = op
        self.line = line
        for key, value in fields.items():
            setattr(self, key, value)

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        fields = ", ".join(
            f"{k}={v!r}" for k, v in self.__dict__.items() if k not in ("op", "line")
        )
        return f"Instr({self.op}, line={self.line}{', ' + fields if fields else ''})"


class Routine:
    """A SUB or FUNCTION definition."""

    __slots__ = ("name", "params", "kind", "start", "is_function", "byref")

    def __init__(self, name: str, params: list[str], kind: str, start: int):
        self.name = name
        self.params = params
        self.kind = kind
        self.start = start
        self.is_function = kind == "function"
        self.byref: set[int] = set()

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"Routine({self.kind} {self.name}({', '.join(self.params)}) @{self.start})"


class Program:
    """The instruction list plus everything the runtime needs to know."""

    __slots__ = (
        "code",
        "labels",
        "routines",
        "globals",
        "arrays",
        "source",
        "data",
        "data_labels",
    )

    def __init__(
        self,
        code: list[Instr],
        labels: dict[str, int],
        routines: dict[str, Routine],
        globals_: set[str],
        arrays: set[str],
        source: str,
        data: dict[str, list[object]] | None = None,
        data_labels: dict[str, int] | None = None,
    ):
        self.code = code
        self.labels = labels
        self.routines = routines
        self.globals = globals_
        self.arrays = arrays
        self.source = source
        self.data = data or {}
        self.data_labels = data_labels or {}

    def resolve(self) -> "Program":
        """Turn symbolic jump labels into instruction indices."""
        for instr in self.code:
            label = instr.__dict__.pop("label", None)
            if label is None:
                continue
            key = self.label_key(label)
            if key not in self.labels:
                raise LBCompileError(f"unknown label [{label}]", instr.line)
            instr.target = self.labels[key]
        for instr in self.code:
            target = getattr(instr, "target", None)
            if target is not None and not 0 <= target <= len(self.code):
                raise LBCompileError("jump out of program range", instr.line)
        return self

    @staticmethod
    def label_key(label: str) -> str:
        return label.strip().lower()

    def __len__(self) -> int:
        return len(self.code)
