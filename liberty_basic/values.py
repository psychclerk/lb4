"""Value helpers: Liberty BASIC numbers are doubles, strings are plain text."""

from __future__ import annotations

import math

from .errors import LBRuntimeError

Number = float
Value = float | str


def is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def is_string(value: object) -> bool:
    return isinstance(value, str)


def fmt_number(value: float) -> str:
    """Format a number the way Liberty BASIC prints it (no trailing zeros)."""
    value = float(value)
    if value != value or math.isinf(value):
        return "0"
    if value == 0:
        return "0"
    if value == int(value) and abs(value) < 1e15:
        return str(int(value))
    magnitude = abs(value)
    if magnitude >= 1e15 or magnitude < 1e-4:
        mantissa, _, exponent = f"{value:.10E}".partition("E")
        mantissa = mantissa.rstrip("0").rstrip(".")
        sign = exponent[0]
        digits = exponent[1:].lstrip("0") or "0"
        return f"{mantissa}E{sign}{digits}"
    text = f"{value:.10f}".rstrip("0")
    if text.endswith("."):
        text = text[:-1]
    if text in ("-0", ""):
        text = "0"
    return text


def to_str(value: Value) -> str:
    if isinstance(value, str):
        return value
    return fmt_number(float(value))


def to_num(value: Value, what: str = "value") -> float:
    if isinstance(value, str):
        raise LBRuntimeError(f'expected a number but got the string "{value}" in {what}')
    return float(value)


def parse_leading_number(text: str) -> float:
    """Used by VAL() and by INPUT: read the leading numeric part, else 0."""
    text = text.strip()
    buffer = ""
    for ch in text:
        if ch.isdigit() or ch == "." or (ch in "+-" and not buffer):
            buffer += ch
        elif ch in "eE" and buffer and any(c.isdigit() for c in buffer):
            buffer += ch
        else:
            break
    try:
        return float(buffer)
    except ValueError:
        try:
            return float(buffer.rstrip("eE+-"))
        except ValueError:
            return 0.0


def to_bool(value: Value) -> bool:
    if isinstance(value, str):
        raise LBRuntimeError("expected a number but got a string in a condition")
    return float(value) != 0.0


def to_index(value: Value, what: str = "array index") -> int:
    number = to_num(value, what)
    if number != int(number):
        raise LBRuntimeError(f"{what} must be a whole number, got {fmt_number(number)}")
    return int(number)


def coerce_for(name: str, value: Value) -> Value:
    """Coerce an assigned value to the type implied by the variable name."""
    if name.endswith("$"):
        return to_str(value)
    if isinstance(value, str):
        raise LBRuntimeError(
            f'cannot assign the string "{value}" to the numeric variable {name}'
        )
    return float(value)


def compare(left: Value, right: Value) -> int:
    if isinstance(left, str) != isinstance(right, str):
        raise LBRuntimeError("cannot compare a string with a number")
    if isinstance(left, str):
        if left < right:
            return -1
        if left > right:
            return 1
        return 0
    a, b = float(left), float(right)
    if a < b:
        return -1
    if a > b:
        return 1
    return 0
