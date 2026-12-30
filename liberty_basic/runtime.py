"""The Liberty BASIC interpreter: program counter based execution.

The parser produces a flat instruction list, this module walks it.  Programs run
on the calling thread so a GUI can drive them from a worker thread and request a
stop through :class:`threading.Event`.
"""

from __future__ import annotations

import random
import sys
import threading
import time
from dataclasses import dataclass

from .builtins import BUILTINS, call_builtin, is_builtin
from .errors import LBError, LBRuntimeError, LBStopped
from .expr import Binary, CallExpr, Expr, HandleRef, Literal, Unary, VarRef
from .graphics import GraphicsBackend, NullGraphics, parse_commands
from .program import Instr, Program, Routine
from .values import (
    Value,
    coerce_for,
    compare,
    parse_leading_number,
    to_bool,
    to_index,
    to_num,
    to_str,
)

GRAPHICS_MODES = {
    "graphics",
    "graphics_nsb",
    "graphics_nsb32",
    "graphics_nsbfont",
    "graphics_font",
    "window",
}
GRAPHICS_EXTENSIONS = (".png", ".bmp", ".jpg", ".jpeg", ".gif", ".tif", ".tiff")

COLUMN_WIDTH = 14


@dataclass(frozen=True)
class HandleToken:
    name: str


class Array:
    """A Liberty BASIC array; ``DIM a(10)`` creates indices 0..10."""

    __slots__ = ("dims", "is_string", "data")

    def __init__(self, dims: list[int], is_string: bool):
        self.dims = tuple(max(0, dim) for dim in dims)
        self.is_string = is_string
        total = 1
        for dim in self.dims:
            total *= dim + 1
        self.data: list[Value] = ["" if is_string else 0.0] * total

    def offset(self, indices: list[int]) -> int:
        if len(indices) != len(self.dims):
            raise LBRuntimeError(
                f"array needs {len(self.dims)} subscript(s) but got {len(indices)}"
            )
        offset = 0
        for position, index in enumerate(indices):
            limit = self.dims[position]
            if index < 0 or index > limit:
                raise LBRuntimeError(f"subscript {index} is outside 0..{limit}")
            offset = offset * (limit + 1) + index
        return offset

    def get(self, indices: list[int]) -> Value:
        return self.data[self.offset(indices)]

    def set(self, indices: list[int], value: Value) -> None:
        self.data[self.offset(indices)] = value


class Scope:
    __slots__ = ("vars", "arrays", "dimmed", "selects")

    def __init__(self) -> None:
        self.vars: dict[str, Value] = {}
        self.arrays: dict[str, Array] = {}
        self.dimmed: set[str] = set()
        self.selects: dict[str, Value] = {}


class Frame:
    __slots__ = ("routine", "scope", "ret_pc", "last_result", "for_stack", "gosub_stack")

    def __init__(self, routine: Routine | None = None, scope: Scope | None = None, ret_pc: int = 0):
        self.routine = routine
        self.scope = scope if scope is not None else Scope()
        self.ret_pc = ret_pc
        self.last_result: Value | None = None
        self.for_stack: list[dict] = []
        self.gosub_stack: list[int] = []


class FileHandle:
    kind = "file"

    def __init__(self, path: str, mode: str):
        self.path = path
        self.mode = mode
        self.file = open(path, mode, encoding="utf-8", newline="")

    def close(self) -> None:
        try:
            self.file.close()
        except OSError:
            pass

    def read_char(self) -> str:
        return self.file.read(1)

    def read_line(self) -> str:
        return self.file.readline().rstrip("\r\n")

    def write(self, text: str) -> None:
        self.file.write(text)

    def flush(self) -> None:
        try:
            self.file.flush()
        except (OSError, ValueError):
            pass

    def eof(self) -> bool:
        try:
            position = self.file.tell()
            chunk = self.file.read(1)
            self.file.seek(position)
        except (OSError, ValueError):
            return True
        return chunk == ""


class GraphicsHandle:
    kind = "graphics"

    def __init__(self, backend: GraphicsBackend):
        self.backend = backend

    def close(self) -> None:
        self.backend.close()

    def flush(self) -> None:
        self.backend.flush()


class ProgramIO:
    """Console fallback used by the command line runner and by tests."""

    def __init__(self) -> None:
        self.buffer: list[str] = []

    def write(self, text: str) -> None:
        self.buffer.append(text)

    def read_line(self, prompt: str = "") -> str:
        return input(prompt)

    def read_chars(self, count: int) -> str:
        return sys.stdin.read(count) or ""

    def notice(self, message: str) -> None:
        self.buffer.append(message + "\n")

    def confirm(self, message: str) -> bool:
        answer = input(f"{message} (y/n) ")
        return answer.strip().lower().startswith("y")

    def prompt(self, message: str) -> str:
        return input(f"{message} ")

    def create_graphics(
        self, title: str, width: int, height: int, bitmap_path: str | None
    ) -> GraphicsBackend:
        return NullGraphics(title, width, height)

    def take_branch(self) -> str | None:
        return None

    def pending_branch(self) -> bool:
        return False

    def has_windows(self) -> bool:
        return False

    def get_text(self) -> str:
        return "".join(self.buffer)

    def clear_text(self) -> None:
        self.buffer.clear()

    def close_all(self) -> None:
        pass


class ConsoleIO(ProgramIO):
    """Writes straight to stdout while the program runs."""

    def write(self, text: str) -> None:
        sys.stdout.write(text)
        sys.stdout.flush()

    def notice(self, message: str) -> None:
        sys.stdout.write(message + "\n")
        sys.stdout.flush()

    def create_graphics(
        self, title: str, width: int, height: int, bitmap_path: str | None
    ) -> GraphicsBackend:
        if bitmap_path:
            backend = None
            try:
                from .wxgfx import create_bitmap_backend

                backend = create_bitmap_backend(bitmap_path, width, height)
            except ImportError:
                backend = None
            if backend is not None:
                return backend
            print(
                f"lb4py: cannot draw to {bitmap_path!r} without wxPython and a display",
                file=sys.stderr,
            )
        return NullGraphics(title, width, height)


class Interpreter:
    def __init__(
        self,
        program: Program,
        io: ProgramIO | None = None,
        stop_event: threading.Event | None = None,
        max_steps: int = 40_000_000,
    ):
        self.program = program
        self.io = io if io is not None else ProgramIO()
        self.stop_event = stop_event
        self.max_steps = max_steps
        self.globals_scope = Scope()
        self.frames: list[Frame] = [Frame(None, self.globals_scope)]
        self.pc = 0
        self.steps = 0
        self.random = random.Random(0)
        self.handles: dict[str, FileHandle | GraphicsHandle] = {}
        self.started = time.monotonic()
        self.out_column = 0
        self.pending_args: list[Value] = []
        self.return_address = 0
        self.call_depth = 0
        self.finished = False
        self.DISPATCH = {
            "assign": self.op_assign,
            "print": self.op_print,
            "input": self.op_input,
            "line_input": self.op_line_input,
            "dim": self.op_dim,
            "if_false": self.op_if_false,
            "if_true": self.op_if_true,
            "jump": self.op_jump,
            "gosub": self.op_gosub,
            "return": self.op_return,
            "for_init": self.op_for_init,
            "for_next": self.op_for_next,
            "for_pop": self.op_for_pop,
            "select_store": self.op_select_store,
            "case_test": self.op_case_test,
            "call": self.op_call,
            "enter": self.op_enter,
            "routine_end": self.op_routine_end,
            "end": self.op_end,
            "nop": self.op_nop,
            "open": self.op_open,
            "close": self.op_close,
            "notice": self.op_notice,
            "confirm": self.op_confirm,
            "prompt": self.op_prompt,
            "randomize": self.op_randomize,
            "wait": self.op_wait,
        }

    # ------------------------------------------------------------- execution
    def run(self) -> "Interpreter":
        self.frames = [Frame(None, self.globals_scope)]
        self.pc = 0
        try:
            self.execute(1)
        finally:
            self.finished = True
            self.close_all()
        return self

    def execute(self, stop_depth: int) -> None:
        code = self.program.code
        total = len(code)
        dispatch = self.DISPATCH
        while True:
            if self.pc >= total:
                if len(self.frames) > 1:
                    raise LBRuntimeError("missing END SUB/END FUNCTION")
                return
            instruction = code[self.pc]
            self.pc += 1
            self.steps += 1
            if self.steps > self.max_steps:
                raise LBRuntimeError("program exceeded the instruction limit")
            if not self.steps & 0x3FF:
                self._poll()
            handler = dispatch[instruction.op]
            try:
                handler(instruction)
            except LBError as error:
                raise error.with_line(instruction.line) from None
            except ZeroDivisionError:
                raise LBRuntimeError("division by zero").with_line(instruction.line) from None
            if len(self.frames) < stop_depth:
                return

    def _poll(self) -> None:
        if self.stop_event is not None and self.stop_event.is_set():
            raise LBStopped("execution stopped")
        label = self.io.take_branch()
        if label:
            self.goto_label(label)

    def goto_label(self, label: str) -> None:
        key = label.strip().lower().strip("[]").strip()
        if key not in self.program.labels:
            raise LBRuntimeError(f"unknown label [{label}]")
        self.pc = self.program.labels[key]

    # -------------------------------------------------------------- addresses
    @property
    def frame(self) -> Frame:
        return self.frames[-1]

    def scope_for(self, name: str) -> Scope:
        if name in self.program.globals:
            return self.globals_scope
        return self.frame.scope

    def get_var(self, name: str) -> Value:
        scope = self.scope_for(name)
        if name in scope.vars:
            return scope.vars[name]
        if name.endswith("$"):
            return ""
        return 0.0

    def set_var(self, name: str, value: Value) -> None:
        self.scope_for(name).vars[name] = coerce_for(name, value)

    def get_array(self, name: str, dims: int) -> Array:
        scope = self.scope_for(name)
        array = scope.arrays.get(name)
        if array is None:
            sizes = [10] * max(1, dims)
            array = Array(sizes, name.endswith("$"))
            scope.arrays[name] = array
        return array

    def dim_array(self, name: str, sizes: list[int]) -> None:
        scope = self.scope_for(name)
        scope.arrays[name] = Array(sizes, name.endswith("$"))
        scope.dimmed.add(name)

    # ------------------------------------------------------------ expressions
    def eval(self, expression: Expr) -> Value:
        kind = type(expression)
        if kind is Literal:
            return expression.value  # type: ignore[attr-defined]
        if kind is VarRef:
            name = expression.name  # type: ignore[attr-defined]
            scope = self.scope_for(name)
            if name not in scope.vars:
                builtin = BUILTINS.get(name)
                if builtin is not None and builtin[0] == 0:
                    return builtin[2](self)
            return self.get_var(name)
        if kind is Binary:
            return self.eval_binary(expression)  # type: ignore[arg-type]
        if kind is CallExpr:
            return self.eval_call(expression)  # type: ignore[arg-type]
        if kind is Unary:
            return self.eval_unary(expression)  # type: ignore[arg-type]
        if kind is HandleRef:
            return HandleToken(expression.name)  # type: ignore[attr-defined]
        raise LBRuntimeError(f"cannot evaluate {expression!r}")

    def eval_unary(self, expression: Unary) -> Value:
        op = expression.op
        if op == "not":
            return 0.0 if to_bool(self.eval(expression.operand)) else 1.0
        value = to_num(self.eval(expression.operand), "unary minus")
        return -value if op == "-" else value

    def eval_binary(self, expression: Binary) -> Value:
        op = expression.op
        if op == "and":
            left = to_bool(self.eval(expression.left))
            if not left:
                return 0.0
            return 1.0 if to_bool(self.eval(expression.right)) else 0.0
        if op == "or":
            left = to_bool(self.eval(expression.left))
            if left:
                return 1.0
            return 1.0 if to_bool(self.eval(expression.right)) else 0.0
        left = self.eval(expression.left)
        right = self.eval(expression.right)
        if op == "+":
            if isinstance(left, str) or isinstance(right, str):
                return to_str(left) + to_str(right)
            return float(left) + float(right)
        if op in ("=", "<>", "<", ">", "<=", ">="):
            ordering = compare(left, right)
            if op == "=":
                return 1.0 if ordering == 0 else 0.0
            if op == "<>":
                return 1.0 if ordering != 0 else 0.0
            if op == "<":
                return 1.0 if ordering < 0 else 0.0
            if op == ">":
                return 1.0 if ordering > 0 else 0.0
            if op == "<=":
                return 1.0 if ordering <= 0 else 0.0
            return 1.0 if ordering >= 0 else 0.0
        first = to_num(left, f"{op} operator")
        second = to_num(right, f"{op} operator")
        if op == "-":
            return first - second
        if op == "*":
            return first * second
        if op == "/":
            if second == 0:
                raise LBRuntimeError("division by zero")
            return first / second
        if op == "mod":
            if second == 0:
                raise LBRuntimeError("division by zero")
            return first % second
        if op == "^":
            try:
                return float(first**second)
            except (OverflowError, ValueError):
                raise LBRuntimeError("invalid exponentiation") from None
        raise LBRuntimeError(f"unknown operator {op}")

    def eval_call(self, expression: CallExpr) -> Value:
        name = expression.name.lower()
        args = [self.eval(argument) for argument in expression.args]
        program = self.program
        if name in program.arrays:
            return self.get_array(name, len(args)).get(
                [to_index(value, "subscript") for value in args]
            )
        routine = program.routines.get(name)
        if routine is not None and routine.is_function:
            return self.call_function(routine, args)
        if is_builtin(name):
            return call_builtin(self, name, args)
        if routine is not None:
            raise LBRuntimeError(f"{expression.name} is a SUB, it does not return a value")
        return self.get_array(name, len(args)).get(
            [to_index(value, "subscript") for value in args]
        )

    def call_function(self, routine: Routine, args: list[Value]) -> Value:
        self.call_depth += 1
        if self.call_depth > 200:
            self.call_depth -= 1
            raise LBRuntimeError(f"too many nested calls in {routine.name}")
        depth = len(self.frames)
        self.return_address = self.pc
        self.pending_args = args
        self.pc = routine.start
        try:
            self.execute(depth + 1)
        finally:
            self.call_depth -= 1
        result = self.frames[depth - 1].last_result
        return 0.0 if result is None else result

    # ------------------------------------------------------------- statements
    def op_nop(self, instruction: Instr) -> None:
        pass

    def op_jump(self, instruction: Instr) -> None:
        self.pc = instruction.target

    def op_gosub(self, instruction: Instr) -> None:
        self.frame.gosub_stack.append(self.pc)
        self.pc = instruction.target

    def op_return(self, instruction: Instr) -> None:
        stack = self.frame.gosub_stack
        if not stack:
            raise LBRuntimeError("RETURN without GOSUB")
        target = stack.pop()
        label = getattr(instruction, "label", None)
        self.pc = self.program.labels[label] if label else target

    def op_if_false(self, instruction: Instr) -> None:
        if not to_bool(self.eval(instruction.cond)):
            self.pc = instruction.target

    def op_if_true(self, instruction: Instr) -> None:
        if to_bool(self.eval(instruction.cond)):
            self.pc = instruction.target

    def op_end(self, instruction: Instr) -> None:
        self.pc = len(self.program.code)

    def op_assign(self, instruction: Instr) -> None:
        value = self.eval(instruction.expr)
        name = instruction.name
        indices = instruction.indices
        if indices:
            array = self.get_array(name, len(indices))
            values = [to_index(self.eval(index), "subscript") for index in indices]
            array.set(values, coerce_for(name, value))
        else:
            self.set_var(name, value)

    def _format_value(self, expression: Expr) -> str:
        value = self.eval(expression)
        if isinstance(value, HandleToken):
            raise LBRuntimeError("a file handle is not a value")
        return to_str(value)

    def op_print(self, instruction: Instr) -> None:
        handle = self.eval(instruction.handle) if instruction.handle is not None else None
        if isinstance(handle, HandleToken):
            handle = self.resolve_handle(handle)
        if isinstance(handle, GraphicsHandle):
            text = "".join(
                self._format_value(expression)
                for expression, _ in instruction.items
                if expression is not None
            )
            try:
                commands = parse_commands(text)
            except LBRuntimeError as error:
                raise error.with_line(instruction.line) from None
            handle.backend.execute(commands)
            handle.backend.flush()
            return

        chunks: list[str] = []
        column = self.out_column
        trailing: str | None = None
        for expression, separator in instruction.items:
            if expression is not None:
                text = self._format_value(expression)
                chunks.append(text)
                column += len(text)
            if separator == ",":
                padding = COLUMN_WIDTH - (column % COLUMN_WIDTH)
                chunks.append(" " * padding)
                column += padding
            trailing = separator
        text = "".join(chunks)
        ends_line = trailing not in (";", ",")
        if isinstance(handle, FileHandle):
            try:
                handle.write(text + ("\n" if ends_line else ""))
            except (OSError, ValueError) as error:
                raise LBRuntimeError(
                    f"cannot write to {handle.path}: {getattr(error, 'strerror', error)}"
                ) from None
            handle.flush()
            return
        self.io.write(text + ("\n" if ends_line else ""))
        self.out_column = 0 if ends_line else column

    def op_input(self, instruction: Instr) -> None:
        handle = self.eval(instruction.handle) if instruction.handle is not None else None
        if isinstance(handle, HandleToken):
            handle = self.resolve_handle(handle)
        if instruction.handle is not None and not isinstance(handle, FileHandle):
            raise LBRuntimeError("INPUT # needs a file opened FOR INPUT")
        if isinstance(handle, FileHandle):
            line = handle.read_line()
        else:
            prompt = (
                self._format_value(instruction.prompt) if instruction.prompt is not None else ""
            )
            line = self.io.read_line(prompt)
        targets = instruction.targets
        if handle is None and len(targets) == 1 and instruction.prompt is None:
            values = [line]
        else:
            values = _split_input(line)
        for position, (name, indices) in enumerate(targets):
            text = values[position] if position < len(values) else ""
            value: Value = text if name.endswith("$") else parse_leading_number(text)
            if indices:
                array = self.get_array(name, len(indices))
                array.set(
                    [to_index(self.eval(index), "subscript") for index in indices],
                    coerce_for(name, value),
                )
            else:
                self.set_var(name, value)

    def op_line_input(self, instruction: Instr) -> None:
        handle = self.eval(instruction.handle) if instruction.handle is not None else None
        if isinstance(handle, HandleToken):
            handle = self.resolve_handle(handle)
        if isinstance(handle, FileHandle):
            line = handle.read_line()
        else:
            prompt = (
                self._format_value(instruction.prompt) if instruction.prompt is not None else ""
            )
            line = self.io.read_line(prompt)
        name = instruction.name
        value: Value = line if name.endswith("$") else parse_leading_number(line)
        indices = instruction.indices
        if indices:
            array = self.get_array(name, len(indices))
            array.set([to_index(self.eval(index), "subscript") for index in indices], value)
        else:
            self.set_var(name, value)

    def op_dim(self, instruction: Instr) -> None:
        for name, size_expressions in instruction.entries:
            sizes = [
                to_index(self.eval(expression), "DIM size") for expression in size_expressions
            ]
            if any(size < 0 for size in sizes):
                raise LBRuntimeError("DIM size cannot be negative")
            self.dim_array(name, sizes)

    def op_select_store(self, instruction: Instr) -> None:
        self.frame.scope.selects[instruction.slot] = self.eval(instruction.expr)

    def op_case_test(self, instruction: Instr) -> None:
        value = self.frame.scope.selects.get(instruction.slot, 0.0)
        if instruction.default:
            return
        for kind, first, second in instruction.specs:
            if kind == "eq":
                if compare(self.eval(first), value) == 0:
                    return
            elif kind == "range":
                low = compare(self.eval(first), value)
                high = compare(value, self.eval(second))
                if low <= 0 and high <= 0:
                    return
            elif kind == "cmp":
                ordering = compare(value, self.eval(second))
                op = first
                if (
                    (op == "=" and ordering == 0)
                    or (op == "<>" and ordering != 0)
                    or (op == "<" and ordering < 0)
                    or (op == ">" and ordering > 0)
                    or (op == "<=" and ordering <= 0)
                    or (op == ">=" and ordering >= 0)
                ):
                    return
        self.pc = instruction.target

    # --------------------------------------------------------------- for/next
    def op_for_init(self, instruction: Instr) -> None:
        start = to_num(self.eval(instruction.start), "FOR start")
        limit = to_num(self.eval(instruction.end), "FOR limit")
        step = 1.0
        if instruction.step is not None:
            step = to_num(self.eval(instruction.step), "FOR step")
        if step == 0:
            raise LBRuntimeError("FOR STEP cannot be zero")
        self.set_var(instruction.var, start)
        frame = self.frame
        frame.for_stack.append(
            {"id": instruction.loop_id, "var": instruction.var, "end": limit, "step": step}
        )
        if (step > 0 and start > limit) or (step < 0 and start < limit):
            frame.for_stack.pop()
            self.pc = instruction.exit_target

    def op_for_next(self, instruction: Instr) -> None:
        stack = self.frame.for_stack
        if not stack:
            raise LBRuntimeError("NEXT without FOR")
        loop = stack[-1]
        if loop["id"] != instruction.loop_id:
            raise LBRuntimeError("NEXT does not match the innermost FOR")
        value = to_num(self.get_var(loop["var"]), "FOR variable") + loop["step"]
        self.set_var(loop["var"], value)
        step = loop["step"]
        limit = loop["end"]
        if (step > 0 and value <= limit) or (step < 0 and value >= limit):
            self.pc = instruction.body
        else:
            stack.pop()

    def op_for_pop(self, instruction: Instr) -> None:
        stack = self.frame.for_stack
        if stack and stack[-1]["id"] == instruction.loop_id:
            stack.pop()

    # ------------------------------------------------------------- routines
    def op_call(self, instruction: Instr) -> None:
        routine = instruction.routine
        self.return_address = self.pc
        self.pending_args = [self.eval(argument) for argument in instruction.args]
        self.pc = routine.start

    def op_enter(self, instruction: Instr) -> None:
        routine = instruction.routine
        values = self.pending_args
        self.pending_args = []
        if len(values) != len(routine.params):
            raise LBRuntimeError(
                f"{routine.name.upper()} expects {len(routine.params)} argument(s) "
                f"but got {len(values)}"
            )
        frame = Frame(routine, Scope(), self.return_address)
        for name, value in zip(routine.params, values):
            frame.scope.vars[name] = coerce_for(name, value)
        if routine.is_function:
            frame.scope.vars[routine.name] = "" if routine.name.endswith("$") else 0.0
        self.frames.append(frame)

    def op_routine_end(self, instruction: Instr) -> None:
        if len(self.frames) <= 1:
            raise LBRuntimeError("END SUB without SUB")
        frame = self.frames.pop()
        routine = frame.routine
        result: Value | None = None
        if routine is not None and routine.is_function:
            result = frame.scope.vars.get(routine.name, 0.0)
        self.frames[-1].last_result = result
        self.pc = frame.ret_pc

    # -------------------------------------------------------- files & drawing
    def resolve_handle(self, token: HandleToken | str) -> FileHandle | GraphicsHandle:
        key = token.name.lower() if isinstance(token, HandleToken) else str(token).lower()
        handle = self.handles.get(key)
        if handle is None:
            raise LBRuntimeError(f"file #{key} is not open")
        return handle

    def open_file(self, name: str, path: str, mode: str) -> FileHandle:
        python_mode = {"input": "r", "output": "w", "append": "a"}.get(mode)
        if python_mode is None:
            raise LBRuntimeError(f"OPEN FOR {mode.upper()} is not supported")
        try:
            handle = FileHandle(path, python_mode)
        except OSError as error:
            raise LBRuntimeError(f"cannot open {path!r}: {error.strerror or error}") from None
        self.handles[name.lower()] = handle
        return handle

    def open_graphics(self, name: str, spec: str, mode: str) -> GraphicsHandle:
        width = 640
        height = 480
        window_width = self.globals_scope.vars.get("windowwidth")
        window_height = self.globals_scope.vars.get("windowheight")
        if isinstance(window_width, (int, float)) and window_width > 0:
            width = int(window_width)
        if isinstance(window_height, (int, float)) and window_height > 0:
            height = int(window_height)
        bitmap_path = None
        if spec.lower().endswith(GRAPHICS_EXTENSIONS):
            bitmap_path = spec
        backend = self.io.create_graphics(spec, width, height, bitmap_path)
        handle = GraphicsHandle(backend)
        self.handles[name.lower()] = handle
        return handle

    def op_open(self, instruction: Instr) -> None:
        name = instruction.handle
        if not name:
            raise LBRuntimeError("OPEN needs a handle, for example AS #f")
        spec = to_str(self.eval(instruction.spec))
        mode = instruction.mode
        if mode in GRAPHICS_MODES or mode == "bitmap":
            self.open_graphics(name, spec, mode)
            return
        self.open_file(name, spec, mode)

    def op_close(self, instruction: Instr) -> None:
        names = instruction.handles
        if not names:
            for handle in list(self.handles.values()):
                handle.close()
            self.handles.clear()
            return
        for name in names:
            handle = self.handles.pop(name.lower(), None)
            if handle is None:
                raise LBRuntimeError(f"file #{name} is not open")
            handle.close()

    def close_all(self) -> None:
        for handle in list(self.handles.values()):
            try:
                handle.close()
            except Exception:  # pragma: no cover - best effort cleanup
                pass
        self.handles.clear()

    # ----------------------------------------------------------- misc builtins
    def op_notice(self, instruction: Instr) -> None:
        self.io.notice(to_str(self.eval(instruction.expr)))

    def op_confirm(self, instruction: Instr) -> None:
        answer = self.io.confirm(to_str(self.eval(instruction.expr)))
        if instruction.target is not None:
            name, indices = instruction.target
            if indices:
                array = self.get_array(name, len(indices))
                array.set(
                    [to_index(self.eval(index), "subscript") for index in indices],
                    coerce_for(name, 1.0 if answer else 0.0),
                )
            else:
                self.set_var(name, 1.0 if answer else 0.0)

    def op_prompt(self, instruction: Instr) -> None:
        answer = self.io.prompt(to_str(self.eval(instruction.expr)))
        self.set_var(instruction.name, answer)

    def op_randomize(self, instruction: Instr) -> None:
        seed = None
        if instruction.expr is not None:
            seed = int(to_num(self.eval(instruction.expr), "RANDOMIZE"))
        self.random.seed(seed)

    def op_wait(self, instruction: Instr) -> None:
        if instruction.expr is None:
            while True:
                if self.stop_event is not None and self.stop_event.is_set():
                    raise LBStopped("execution stopped")
                if self.io.pending_branch() or not self.io.has_windows():
                    return
                time.sleep(0.05)
        milliseconds = to_num(self.eval(instruction.expr), "WAIT")
        remaining = max(0.0, milliseconds) / 1000.0
        while remaining > 0:
            if self.stop_event is not None and self.stop_event.is_set():
                raise LBStopped("execution stopped")
            chunk = min(remaining, 0.05)
            time.sleep(chunk)
            remaining -= chunk

    # ------------------------------------------------------------- file access
    def file_eof(self, handle_value: object) -> bool:
        if not isinstance(handle_value, HandleToken):
            raise LBRuntimeError("EOF() needs a file handle such as #f")
        handle = self.resolve_handle(handle_value)
        if not isinstance(handle, FileHandle):
            raise LBRuntimeError("EOF() needs a file handle")
        return handle.eof()

    def file_read_chars(self, count: int, handle_value: object) -> str:
        if not isinstance(handle_value, HandleToken):
            raise LBRuntimeError("INPUT$() needs a file handle such as #f")
        handle = self.resolve_handle(handle_value)
        if not isinstance(handle, FileHandle):
            raise LBRuntimeError("INPUT$() needs a file handle")
        return "".join(handle.read_char() for _ in range(max(0, count)))

    def read_chars(self, count: int) -> str:
        return self.io.read_chars(count)

    def elapsed_ms(self) -> float:
        return (time.monotonic() - self.started) * 1000.0


def _split_input(line: str) -> list[str]:
    values: list[str] = []
    buffer: list[str] = []
    quoted = False
    for char in line:
        if char == '"':
            quoted = not quoted
            continue
        if char == "," and not quoted:
            values.append("".join(buffer).strip())
            buffer = []
            continue
        buffer.append(char)
    values.append("".join(buffer).strip())
    return values


def run_source(
    source: str,
    io: ProgramIO | None = None,
    stop_event: threading.Event | None = None,
    max_steps: int = 40_000_000,
) -> Program:
    from .parser import parse

    program = parse(source)
    Interpreter(program, io, stop_event, max_steps).run()
    return program


__all__ = [
    "Array",
    "ConsoleIO",
    "FileHandle",
    "Frame",
    "GraphicsHandle",
    "HandleToken",
    "Interpreter",
    "ProgramIO",
    "Scope",
    "run_source",
]
