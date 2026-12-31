"""Intrinsic functions available to Liberty BASIC programs.

Every intrinsic receives the interpreter as its first argument (a few need it
for random numbers, timers and open files) followed by the evaluated arguments.
"""

from __future__ import annotations

import datetime
import math
import os
from collections.abc import Callable

from . import winapi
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
    if isinstance(value, winapi.StructPointer):
        return float(value.struct.size)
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
    elif isinstance(args[0], (int, float)) and not isinstance(args[1], (int, float)):
        start, haystack, needle = args[0], args[1], args[2]
    else:
        haystack, needle, start = args[0], args[1], args[2]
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
    if isinstance(value, str) and "%" in template:
        try:
            return template % value
        except (TypeError, ValueError) as exc:
            raise LBRuntimeError(f"USING() format {template!r}: {exc}") from None
    if isinstance(value, str):
        return value
    number = float(value)
    if "%" in template:
        try:
            return template % number
        except (TypeError, ValueError) as exc:
            raise LBRuntimeError(f"USING() format {template!r}: {exc}") from None
    return format_using(template, number)


def format_using(template: str, number: float) -> str:
    """Format ``number`` the way Liberty BASIC's USING(#-template) does."""
    whole_template, dot, fraction_template = template.partition(".")
    whole_places = whole_template.count("#")
    fraction_places = fraction_template.count("#") if dot else 0
    if not whole_places and not fraction_places:
        return fmt_number(number)
    sign = "-" if number < 0 else ""
    text = f"{abs(number):.{fraction_places}f}"
    whole, _, fraction = text.partition(".")
    if whole_places and len(whole) > whole_places:
        whole = whole[-whole_places:]
    result = whole.rjust(whole_places) if whole_places else ""
    if fraction_places:
        result += "." + fraction[:fraction_places].ljust(fraction_places, "0")
    return sign + result


LB_EPOCH = datetime.date(1901, 1, 1)

LB_DATE_FORMATS = {
    "mm/dd/yyyy": "%m/%d/%Y",
    "mm/dd/yy": "%m/%d/%y",
    "yyyy/mm/dd": "%Y/%m/%d",
}


def _days_since_epoch(day: datetime.date) -> float:
    return float((day - LB_EPOCH).days)


def _parse_lb_date(text: str) -> datetime.date:
    """A Liberty BASIC date such as "4/1/2002"; a two digit year means 20xx."""
    month, day, year = (int(part) for part in text.split("/"))
    if year < 100:
        year += 2000
    return datetime.date(year, month, day)


@builtin("date$", 0, 1)
def _date(interp, spec: object = None) -> object:
    today = datetime.date.today()
    if spec is None:
        return today.strftime("%b %d, %Y")
    if isinstance(spec, (int, float)):
        day = LB_EPOCH + datetime.timedelta(days=int(spec))
        return day.strftime("%m/%d/%Y")
    text = str(spec).strip().lower()
    mask = LB_DATE_FORMATS.get(text)
    if mask is not None:
        return today.strftime(mask)
    if text == "days":
        return _days_since_epoch(today)
    if "/" in text:
        try:
            return _days_since_epoch(_parse_lb_date(text))
        except ValueError:
            raise LBRuntimeError(f"DATE$ does not know the date {spec!r}") from None
    raise LBRuntimeError(f"DATE$ does not know the format {spec!r}")


@builtin("time$", 0, 1)
def _time(interp, spec: object = None) -> object:
    now = datetime.datetime.now()
    if spec is None:
        return now.strftime("%H:%M:%S")
    text = str(spec).strip().lower()
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if text == "seconds":
        return float(int((now - midnight).total_seconds()))
    if text in ("ms", "milliseconds"):
        return float(int((now - midnight).total_seconds() * 1000))
    raise LBRuntimeError(f"TIME$ does not know the format {spec!r}")


@builtin("timer", 0, 0)
def _timer(interp) -> float:
    return float(int(interp.elapsed_ms()))


@builtin("eof", 1, 1)
def _eof(interp, handle: object) -> float:
    return 1.0 if interp.file_eof(handle) else 0.0


def _is_handle(value: object) -> bool:
    return not isinstance(value, (int, float, str))


@builtin("input$", 1, 2)
def _input_chars(interp, first: object, second: object = None) -> str:
    if second is None:
        return interp.read_chars(int(_number(first, "INPUT$")))
    if _is_handle(first):
        return interp.file_read_chars(int(_number(second, "INPUT$")), first)
    return interp.file_read_chars(int(_number(first, "INPUT$")), second)


@builtin("dechex$")
def _dechex(interp, value: object) -> str:
    return format(int(_number(value, "DECHEX$")) & 0xFFFFFFFF, "X")


@builtin("hexdec")
def _hexdec(interp, value: object) -> float:
    text = _string(value, "HEXDEC").strip()
    if text.lower().startswith("0x"):
        text = text[2:]
    try:
        return float(int(text, 16))
    except ValueError:
        raise LBRuntimeError(f"HEXDEC() needs a hexadecimal string, got {text!r}") from None


@builtin("max", 2, 2)
def _max(interp, first: object, second: object) -> object:
    if isinstance(first, str) or isinstance(second, str):
        return _string(first, "MAX") if _string(first, "MAX") >= _string(second, "MAX") else _string(second, "MAX")
    return max(_number(first, "MAX"), _number(second, "MAX"))


@builtin("min", 2, 2)
def _min(interp, first: object, second: object) -> object:
    if isinstance(first, str) or isinstance(second, str):
        return _string(first, "MIN") if _string(first, "MIN") <= _string(second, "MIN") else _string(second, "MIN")
    return min(_number(first, "MIN"), _number(second, "MIN"))


@builtin("eval")
def _eval(interp, code: object) -> float:
    return float(_number(interp.evaluate_code(_string(code, "EVAL"), numeric=True), "EVAL"))


@builtin("eval$")
def _eval_str(interp, code: object) -> str:
    return to_str(interp.evaluate_code(_string(code, "EVAL$"), numeric=False))


@builtin("err", 0, 0)
def _err(interp) -> float:
    return float(getattr(interp, "err_number", 0.0))


@builtin("err$", 0, 0)
def _err_message(interp) -> str:
    return str(getattr(interp, "err_message", ""))


@builtin("lof")
def _lof(interp, handle: object) -> float:
    return interp.file_length(handle)


@builtin("loc")
def _loc(interp, handle: object) -> float:
    return interp.file_position(handle)


@builtin("inputto$", 2, 2)
def _inputto(interp, handle: object, delimiter: object) -> str:
    return interp.file_read_until(handle, _string(delimiter, "INPUTTO$"))


@builtin("tab")
def _tab(interp, column: object) -> str:
    target = int(_number(column, "TAB"))
    current = int(getattr(interp, "out_column", 0))
    return " " * max(0, target - 1 - current)


@builtin("inp")
def _inp(interp, port: object) -> float:
    return winapi.port_in(_integer(port, "INP"))


@builtin("mkdir")
def _mkdir_call(interp, path: object) -> float:
    directory = _string(path, "MKDIR")
    try:
        os.mkdir(directory)
    except FileExistsError:
        return 183.0
    except OSError as error:
        return float(getattr(error, "winerror", 0) or error.errno or 1)
    return 0.0


@builtin("rmdir")
def _rmdir_call(interp, path: object) -> float:
    directory = _string(path, "RMDIR")
    try:
        os.rmdir(directory)
    except FileNotFoundError:
        return 2.0
    except OSError as error:
        return float(getattr(error, "winerror", 0) or error.errno or 1)
    return 0.0


@builtin("winstring")
def _winstring(interp, pointer: object) -> str:
    if isinstance(pointer, winapi.StructPointer):
        return winapi.read_string(pointer.address)
    return winapi.read_string(_integer(pointer, "WINSTRING"))


@builtin("hbmp")
def _hbmp(interp, name: object) -> float:
    return float(interp.bitmap_handle(_string(name, "HBMP")))


@builtin("hwnd")
def _hwnd(interp, handle: object) -> float:
    return float(interp.native_handle(handle))


@builtin("txcount")
def _txcount(interp, handle: object) -> float:
    return interp.file_tx_count(handle)


@builtin("midipos", 0, 1)
def _midipos(interp, handle: object = None) -> float:
    return float(interp.io.midi_position())


@builtin("version$", 0, 0)
def _version(interp) -> str:
    return "4.04"


@builtin("platform$", 0, 0)
def _platform(interp) -> str:
    import sys as _sys

    return {"win32": "Windows", "darwin": "MacOSX"}.get(_sys.platform, "Linux")


@builtin("commandline$", 0, 0)
def _commandline(interp) -> str:
    return str(getattr(interp, "command_line", ""))


@builtin("defaultdir$", 0, 0)
def _defaultdir(interp) -> str:
    return str(getattr(interp, "default_dir", ""))


@builtin("drives$", 0, 0)
def _drives(interp) -> str:
    import os as _os
    import sys as _sys

    if _sys.platform == "win32":
        letters = []
        for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
            if _os.path.exists(f"{letter}:\\"):
                letters.append(f"{letter}:\\")
        return "".join(letters)
    return "/"


@builtin("displaywidth", 0, 0)
def _display_width(interp) -> float:
    return float(interp.io.display_size()[0])


@builtin("displayheight", 0, 0)
def _display_height(interp) -> float:
    return float(interp.io.display_size()[1])


@builtin("inkey$", 0, 0)
def _inkey(interp) -> str:
    return interp.io.read_inkey()


@builtin("printerfont$", 0, 0)
def _printerfont(interp) -> str:
    return str(getattr(interp, "printer_font", ""))


@builtin("printername$", 0, 0)
def _printername(interp) -> str:
    return str(interp.io.printer_name)


def call_builtin(interp, name: str, args: list[object]) -> object:
    minimum, maximum, function = BUILTINS[name]
    if not minimum <= len(args) <= maximum:
        raise LBRuntimeError(
            f"{name.upper()}() takes {minimum}..{maximum} arguments but got {len(args)}"
        )
    return function(interp, *args)


__all__ = ["BUILTINS", "builtin", "call_builtin", "is_builtin"]
