"""Expression nodes for the Liberty BASIC parser."""

from __future__ import annotations

from dataclasses import dataclass


class Expr:
    __slots__ = ()


@dataclass(frozen=True)
class Literal(Expr):
    value: object


@dataclass(frozen=True)
class VarRef(Expr):
    name: str


@dataclass(frozen=True)
class HandleRef(Expr):
    name: str


@dataclass(frozen=True)
class CallExpr(Expr):
    name: str
    args: tuple["Expr", ...] = ()


@dataclass(frozen=True)
class StructField(Expr):
    """``name.field.struct`` - one STRUCT field, read or written."""

    struct: str
    field: str


@dataclass(frozen=True)
class StructPointer(Expr):
    """``name.struct`` - the whole STRUCT, for LEN() and ``as struct``."""

    struct: str


@dataclass(frozen=True)
class Unary(Expr):
    op: str
    operand: Expr


@dataclass(frozen=True)
class Binary(Expr):
    op: str
    left: Expr
    right: Expr


__all__ = [
    "Expr",
    "Literal",
    "VarRef",
    "HandleRef",
    "CallExpr",
    "StructField",
    "StructPointer",
    "Unary",
    "Binary",
]
