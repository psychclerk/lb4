"""Intrinsic functions available to Liberty BASIC programs.

Every intrinsic receives the interpreter as its first argument (a few need it
for random numbers, timers and open files) followed by the evaluated arguments.
"""

from __future__ import annotations

import datetime
import math
from collections.abc import Callable

from .errors import LBRuntimeError
from .values import fmt_number, parse_leading_number, to_num, to_str

BuiltinFn = Callable[..., object]
BUILTINS: dict[str, tuple[int, int, BuiltinFn]] = {}


def builtin(
    name: str, min_args: int = 1, max_args: int = 1
) -> Callable[[BuiltinFn], BuiltinFn]:
    def register(function: BuiltinFn) -> BuiltinFn:
        BUILTINS[name] = (min_args, max_args, function)
        return function

    return register


def is_builtin(name: str) -> bool:
    return name in BUILTINS


def _number(value: object, name: str) -> float:
    return to_num(value, f"{name}()")


def _string(value: object, name: str) -> str:
    return to_str(value)


def _integer(value: object, name: str) -> int:
    number = _number(value, name)
    if number != int(number):
        raise LBRuntimeError(f"{name}() needs a whole number, got {fmt_number(number)}")
    return int(number)


@builtin("abs")
def _abs(interp, value: object) -> float:
    return abs(_number(value, "ABS"))


@builtin("int")
def _int(interp, value: object) -> float:
    return float(math.floor(_number(value, "INT")))


@builtin("fix")
def _fix(interp, value: object) -> float:
    return float(math.trunc(_number(value, "FIX")))


@builtin("sqr")
def _sqr(interp, value: object) -> float:
    number = _number(value, "SQR")
    if number < 0:
        raise LBRuntimeError("SQR() of a negative number")
    return math.sqrt(number)


@builtin("sgn")
def _sgn(interp, value: object) -> float:
    number = _number(value, "SGN")
    return float((number > 0) - (number < 0))


@builtin("exp")
def _exp(interp, value: object) -> float:
    try:
        return math.exp(_number(value, "EXP"))
    except OverflowError:
        raise LBRuntimeError("EXP() overflow") from None


@builtin("log")
def _log(interp, value: object) -> float:
    number = _number(value, "LOG")
    if number <= 0:
        raise LBRuntimeError("LOG() of a non positive number")
    return math.log(number)


@builtin("sin")
def _sin(interp, value: object) -> float:
    return math.sin(_number(value, "SIN"))


@builtin("cos")
def _cos(interp, value: object) -> float:
    return math.cos(_number(value, "COS"))


@builtin("tan")
def _tan(interp, value: object) -> float:
    return math.tan(_number(value, "TAN"))


@builtin("asn")
def _asn(interp, value: object) -> float:
    return math.asin(_number(value, "ASN"))


@builtin("acs")
def _acs(interp, value: object) -> float:
    return math.acos(_number(value, "ACS"))


@builtin("atn")
def _atn(interp, value: object) -> float:
    return math.atan(_number(value, "ATN"))


@builtin("pi", 0, 0)
def _pi(interp) -> float:
    return math.pi


@builtin("rnd")
def _rnd(interp, value: object) -> float:
    _number(value, "RND")
    return interp.random.random()


@builtin("len")
def _len(interp, value: object) -> float:
    return float(len(_string(value, "LEN")))


@builtin("chr$")
def _chr(interp, value: object) -> str:
    code = _integer(value, "CHR$")
    if not 0 <= code <= 0x10FFFF:
        raise LBRuntimeError(f"CHR$({code}) is out of range")
    return chr(code)


@builtin("asc")
def _asc(interp, value: object) -> float:
    text = _string(value, "ASC")
    if not text:
        raise LBRuntimeError("ASC() of an empty string")
    return float(ord(text[0]))


@builtin("left$", 2, 2)
def _left(interp, value: object, count: object) -> str:
    text = _string(value, "LEFT$")
    return text[: max(0, _integer(count, "LEFT$"))]


@builtin("right$", 2, 2)
def _right(interp, value: object, count: object) -> str:
    text = _string(value, "RIGHT$")
    amount = max(0, _integer(count, "RIGHT$"))
    return text[len(text) - amount :] if amount else ""


@builtin("mid$", 2, 3)
def _mid(interp, value: object, start: object, count: object = None) -> str:
    text = _string(value, "MID$")
    offset = max(0, _integer(start, "MID$") - 1)
    if count is None:
        return text[offset:]
    amount = max(0, _integer(count, "MID$"))
    return text[offset : offset + amount]


@builtin("instr", 2, 3)
def _instr(interp, *args: object) -> float:
    if len(args) == 2:
        start, haystack, needle = 1, args[0], args[1]
    else:
        start, haystack, needle = args[0], args[1], args[2]
    text = _string(haystack, "INSTR")
    found = _string(needle, "INSTR")
    offset = max(0, _integer(start, "INSTR") - 1)
    return float(text.find(found, offset) + 1)


@builtin("upper$")
def _upper(interp, value: object) -> str:
    return _string(value, "UPPER$").upper()


@builtin("lower$")
def _lower(interp, value: object) -> str:
    return _string(value, "LOWER$").lower()


@builtin("ucase$")
def _ucase(interp, value: object) -> str:
    return _string(value, "UCASE$").upper()


@builtin("lcase$")
def _lcase(interp, value: object) -> str:
    return _string(value, "LCASE$").lower()


@builtin("trim$")
def _trim(interp, value: object) -> str:
    return _string(value, "TRIM$").strip()


@builtin("space$")
def _space(interp, value: object) -> str:
    return " " * max(0, _integer(value, "SPACE$"))


@builtin("string$", 2, 2)
def _string_repeat(interp, count: object, character: object) -> str:
    amount = max(0, _integer(count, "STRING$"))
    if isinstance(character, str):
        unit = character[:1] or " "
    else:
        unit = chr(_integer(character, "STRING$") & 0xFF)
    return unit * amount


@builtin("str$")
def _str(interp, value: object) -> str:
    return fmt_number(_number(value, "STR$"))


@builtin("val")
def _val(interp, value: object) -> float:
    return parse_leading_number(_string(value, "VAL"))


@builtin("hex$")
def _hex(interp, value: object) -> str:
    return format(int(_number(value, "HEX$")) & 0xFFFFFFFF, "X")


@builtin("word$", 2, 3)
def _word(interp, value: object, index: object, delimiter: object = " ") -> str:
    text = _string(value, "WORD$")
    separator = _string(delimiter, "WORD$")
    position = _integer(index, "WORD$")
    if position < 1:
        raise LBRuntimeError("WORD$() index starts at 1")
    parts = text.split(separator) if separator else list(text)
    return parts[position - 1] if position <= len(parts) else ""


@builtin("wordcount", 1, 2)
def _wordcount(interp, value: object, delimiter: object = " ") -> float:
    text = _string(value, "WORDCOUNT")
    separator = _string(delimiter, "WORDCOUNT")
    parts = text.split(separator) if separator else list(text)
    return float(len(parts))


@builtin("using", 2, 2)
def _using(interp, fmt: object, value: object) -> str:
    template = _string(fmt, "USING")
    try:
        if isinstance(value, str):
            return template % value
        number = float(value)
        if any(spec in template for spec in ("%d", "%i", "%x", "%X", "%o")):
            return template % int(number)
        return template % number
    except (TypeError, ValueError) as exc:
        raise LBRuntimeError(f"USING() format {template!r}: {exc}") from None


@builtin("date$", 0, 0)
def _date(interp) -> str:
    return datetime.date.today().isoformat()


@builtin("time$", 0, 0)
def _time(interp) -> str:
    return datetime.datetime.now().strftime("%H:%M:%S")


@builtin("timer", 0, 0)
def _timer(interp) -> float:
    return float(int(interp.elapsed_ms()))


@builtin("eof", 1, 1)
def _eof(interp, handle: object) -> float:
    return 1.0 if interp.file_eof(handle) else 0.0


@builtin("input$", 1, 2)
def _input_chars(interp, first: object, handle: object = None) -> str:
    if handle is None:
        return interp.read_chars(int(_number(first, "INPUT$")))
    return interp.file_read_chars(int(_number(first, "INPUT$")), handle)


def call_builtin(interp, name: str, args: list[object]) -> object:
    minimum, maximum, function = BUILTINS[name]
    if not minimum <= len(args) <= maximum:
        raise LBRuntimeError(
            f"{name.upper()}() takes {minimum}..{maximum} arguments but got {len(args)}"
        )
    return function(interp, *args)


__all__ = ["BUILTINS", "builtin", "call_builtin", "is_builtin"]
