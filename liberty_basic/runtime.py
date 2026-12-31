"""The Liberty BASIC interpreter: program counter based execution.

The parser produces a flat instruction list, this module walks it.  Programs run
on the calling thread so a GUI can drive them from a worker thread and request a
stop through :class:`threading.Event`.
"""

from __future__ import annotations

import glob
import os
import random
import sys
import threading
import time
from dataclasses import dataclass

from . import serial, winapi
from .builtins import BUILTINS, call_builtin, is_builtin
from .errors import LBError, LBRuntimeError, LBStopped
from .expr import (
    Binary,
    CallExpr,
    Expr,
    HandleRef,
    Literal,
    StructField,
    StructPointer,
    Unary,
    VarRef,
)
from .graphics import GraphicsBackend, NullGraphics, parse_commands
from .program import Instr, Program, Routine
from .values import (
    Value,
    coerce_for,
    compare,
    fmt_number,
    parse_leading_number,
    to_bool,
    to_index,
    to_num,
    to_str,
)
from .widgets import Control, NullWindowRenderer, Window

GRAPHICS_MODES = {
    "graphics",
    "graphics_nsb",
    "graphics_nsb32",
    "graphics_nsbfont",
    "graphics_font",
    "window",
}
WINDOW_MODES = {"window", "dialog", "text"}
GRAPHICS_EXTENSIONS = (".png", ".bmp", ".jpg", ".jpeg", ".gif", ".tif", ".tiff")

COLUMN_WIDTH = 14

WIN32_CONSTANTS = {
    "_es_left": 0x0000,
    "_es_center": 0x0001,
    "_es_right": 0x0002,
    "_es_multiline": 0x0004,
    "_es_password": 0x0020,
    "_es_autovscroll": 0x0040,
    "_es_autohscroll": 0x0080,
    "_es_readonly": 0x0800,
    "_es_wantreturn": 0x1000,
    "_ws_overlapped": 0x00000000,
    "_ws_popup": 0x80000000,
    "_ws_child": 0x40000000,
    "_ws_minimize": 0x20000000,
    "_ws_visible": 0x10000000,
    "_ws_disabled": 0x08000000,
    "_ws_clipsiblings": 0x04000000,
    "_ws_clipchildren": 0x02000000,
    "_ws_maximize": 0x01000000,
    "_ws_caption": 0x00C00000,
    "_ws_border": 0x00800000,
    "_ws_dlgframe": 0x00400000,
    "_ws_vscroll": 0x00200000,
    "_ws_hscroll": 0x00100000,
    "_ws_sysmenu": 0x00080000,
    "_ws_thickframe": 0x00040000,
    "_ws_group": 0x00020000,
    "_ws_minimizebox": 0x00020000,
    "_ws_maximizebox": 0x00010000,
    "_ws_tabstop": 0x00010000,
    "_ws_ex_dlgmodalframe": 0x00000001,
    "_ws_ex_topmost": 0x00000008,
    "_ws_ex_toolwindow": 0x00000080,
    "_ws_ex_clientedge": 0x00000200,
    "_ws_ex_contexthelp": 0x00000400,
    "_ws_ex_staticedge": 0x00020000,
    "_bs_pushbutton": 0x00000000,
    "_bs_defpushbutton": 0x00000001,
    "_bs_checkbox": 0x00000002,
    "_bs_autocheckbox": 0x00000003,
    "_bs_radiobutton": 0x00000004,
    "_bs_3state": 0x00000005,
    "_bs_auto3state": 0x00000006,
    "_bs_groupbox": 0x00000007,
    "_bs_autoradiobutton": 0x00000009,
    "_bs_left": 0x00000100,
    "_bs_right": 0x00000200,
    "_bs_center": 0x00000300,
    "_bs_rightbutton": 0x00000020,
    "_bs_multiline": 0x00002000,
    "_bs_flat": 0x00008000,
    "_bs_pushlike": 0x00001000,
    "_lbs_notify": 0x00000001,
    "_lbs_sort": 0x00000002,
    "_lbs_multicolumn": 0x00000200,
    "_lbs_nointegralheight": 0x00000100,
    "_lbs_multiplesel": 0x00000008,
    "_lbs_disablenoscroll": 0x00001000,
    "_lbs_extendedsel": 0x00000800,
    "_ss_left": 0x00000000,
    "_ss_center": 0x00000001,
    "_ss_right": 0x00000002,
    "_ss_icon": 0x00000003,
    "_ss_leftnowordwrap": 0x00000000,
    "_es_nohidesel": 0x00000100,
    "_es_uppercase": 0x00000008,
    "_es_lowercase": 0x00000010,
    "_es_oemconvert": 0x00000400,
    "_es_number": 0x00002000,
    "_ws_ex_windowedge": 0x00000100,
    "_ws_ex_overlappedwindow": 0x00000300,
    "_ws_ex_appwindow": 0x00040000,
    "_ws_ex_layered": 0x00080000,
    "_ws_ex_transparent": 0x00000020,
    "_ws_ex_right": 0x00001000,
    "_mb_ok": 0x00000000,
    "_mb_okcancel": 0x00000001,
    "_mb_abortretryignore": 0x00000002,
    "_mb_yesnocancel": 0x00000003,
    "_mb_yesno": 0x00000004,
    "_mb_retrycancel": 0x00000005,
    "_mb_iconerror": 0x00000010,
    "_mb_iconquestion": 0x00000020,
    "_mb_iconwarning": 0x00000030,
    "_mb_iconinformation": 0x00000040,
    "_mb_defbutton1": 0x00000000,
    "_mb_defbutton2": 0x00000100,
    "_mb_defbutton3": 0x00000200,
    "_mb_defbutton4": 0x00000300,
    "_cw_usedefault": 0x80000000,
    "_wm_settext": 0x0000000C,
    "_wm_gettext": 0x0000000D,
    "_wm_gettextlength": 0x0000000E,
    "_wm_close": 0x00000010,
    "_wm_paint": 0x0000000F,
    "_wm_command": 0x00000111,
    "_wm_size": 0x00000005,
    "_wm_move": 0x00000003,
    "_wm_destroy": 0x00000002,
    "_wm_user": 0x00000400,
    "_sw_hide": 0x00000000,
    "_sw_shownormal": 0x00000001,
    "_sw_showminimized": 0x00000002,
    "_sw_showmaximized": 0x00000003,
    "_sw_shownoactivate": 0x00000004,
    "_sw_show": 0x00000005,
    "_sw_minimize": 0x00000006,
    "_sw_shownminnoactive": 0x00000007,
    "_sw_showna": 0x00000008,
    "_sw_restore": 0x00000009,
    "_r2_black": 0x00000001,
    "_r2_notmergepen": 0x00000002,
    "_r2_masknotpen": 0x00000003,
    "_r2_notcopypen": 0x00000004,
    "_r2_maskpennot": 0x00000005,
    "_r2_not": 0x00000006,
    "_r2_xorpen": 0x00000007,
    "_r2_notmaskpen": 0x00000008,
    "_r2_maskpen": 0x00000009,
    "_r2_notxorpen": 0x0000000A,
    "_r2_nop": 0x0000000B,
    "_r2_mergenotpen": 0x0000000C,
    "_r2_copypen": 0x0000000D,
    "_r2_mergepennot": 0x0000000E,
    "_r2_mergepen": 0x0000000F,
    "_r2_white": 0x00000010,
    "_vk_0": 0x00000030,
    "_vk_1": 0x00000031,
    "_vk_2": 0x00000032,
    "_vk_3": 0x00000033,
    "_vk_4": 0x00000034,
    "_vk_5": 0x00000035,
    "_vk_6": 0x00000036,
    "_vk_7": 0x00000037,
    "_vk_8": 0x00000038,
    "_vk_9": 0x00000039,
    "_vk_a": 0x00000041,
    "_vk_b": 0x00000042,
    "_vk_c": 0x00000043,
    "_vk_d": 0x00000044,
    "_vk_e": 0x00000045,
    "_vk_f": 0x00000046,
    "_vk_g": 0x00000047,
    "_vk_h": 0x00000048,
    "_vk_i": 0x00000049,
    "_vk_j": 0x0000004A,
    "_vk_k": 0x0000004B,
    "_vk_l": 0x0000004C,
    "_vk_m": 0x0000004D,
    "_vk_n": 0x0000004E,
    "_vk_o": 0x0000004F,
    "_vk_p": 0x00000050,
    "_vk_q": 0x00000051,
    "_vk_r": 0x00000052,
    "_vk_s": 0x00000053,
    "_vk_t": 0x00000054,
    "_vk_u": 0x00000055,
    "_vk_v": 0x00000056,
    "_vk_w": 0x00000057,
    "_vk_x": 0x00000058,
    "_vk_y": 0x00000059,
    "_vk_z": 0x0000005A,
    "_vk_f1": 0x00000070,
    "_vk_f2": 0x00000071,
    "_vk_f3": 0x00000072,
    "_vk_f4": 0x00000073,
    "_vk_f5": 0x00000074,
    "_vk_f6": 0x00000075,
    "_vk_f7": 0x00000076,
    "_vk_f8": 0x00000077,
    "_vk_f9": 0x00000078,
    "_vk_f10": 0x00000079,
    "_vk_f11": 0x0000007A,
    "_vk_f12": 0x0000007B,
    "_vk_f13": 0x0000007C,
    "_vk_f14": 0x0000007D,
    "_vk_f15": 0x0000007E,
    "_vk_f16": 0x0000007F,
    "_vk_numpad0": 0x00000060,
    "_vk_numpad1": 0x00000061,
    "_vk_numpad2": 0x00000062,
    "_vk_numpad3": 0x00000063,
    "_vk_numpad4": 0x00000064,
    "_vk_numpad5": 0x00000065,
    "_vk_numpad6": 0x00000066,
    "_vk_numpad7": 0x00000067,
    "_vk_numpad8": 0x00000068,
    "_vk_numpad9": 0x00000069,
    "_vk_control": 0x00000011,
    "_vk_shift": 0x00000010,
    "_vk_menu": 0x00000012,
    "_vk_home": 0x00000024,
    "_vk_end": 0x00000023,
    "_vk_insert": 0x0000002D,
    "_vk_delete": 0x0000002E,
    "_vk_numlock": 0x00000090,
    "_vk_up": 0x00000026,
    "_vk_down": 0x00000028,
    "_vk_left": 0x00000025,
    "_vk_right": 0x00000027,
    "_vk_return": 0x0000000D,
    "_vk_escape": 0x0000001B,
    "_vk_space": 0x00000020,
    "_vk_tab": 0x00000009,
    "_vk_back": 0x00000008,
    "_vk_capital": 0x00000014,
    "_vk_prior": 0x00000021,
    "_vk_next": 0x00000022,
    "_vk_clear": 0x0000000C,
    "_vk_add": 0x0000006B,
    "_vk_subtract": 0x0000006D,
    "_vk_multiply": 0x0000006A,
    "_vk_divide": 0x0000006F,
    "_vk_decimal": 0x0000006E,
}

ERROR_CODES = {
    "return": 3,
    "data": 4,
    "label": 8,
    "subscript": 9,
    "division": 11,
    "file": 55,
    "handle": 52,
    "eof": 62,
}


@dataclass(frozen=True)
class HandleToken:
    name: str


def _array_count(value: Value) -> int | None:
    """How many items an array says it holds in element 0, if it says at all."""
    try:
        count = int(float(value))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return max(0, count)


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
                f"array needs {len(self.dims)} subscript(s) but got {len(indices)}",
                code=ERROR_CODES["subscript"],
            )
        offset = 0
        for position, index in enumerate(indices):
            limit = self.dims[position]
            if index < 0 or index > limit:
                raise LBRuntimeError(
                    f"subscript {index} is outside 0..{limit}",
                    code=ERROR_CODES["subscript"],
                )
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
    __slots__ = (
        "routine",
        "scope",
        "ret_pc",
        "last_result",
        "for_stack",
        "gosub_stack",
        "byref",
    )

    def __init__(
        self, routine: Routine | None = None, scope: Scope | None = None, ret_pc: int = 0
    ):
        self.routine = routine
        self.scope = scope if scope is not None else Scope()
        self.ret_pc = ret_pc
        self.last_result: Value | None = None
        self.for_stack: list[dict] = []
        self.gosub_stack: list[int] = []
        self.byref: dict[str, tuple[Scope, str]] = {}


class FileHandle:
    kind = "file"

    TEXT_MODES = {"input": "r", "output": "w", "append": "a"}

    def __init__(self, path: str, mode: str, length: int = 0):
        self.path = path
        self.mode = mode
        self.binary = mode not in self.TEXT_MODES
        self.length = max(1, int(length)) if length else 0
        self.fields: list[tuple[int, str]] = []
        if self.binary:
            python_mode = "r+b" if os.path.exists(path) else "w+b"
            self.file = open(path, python_mode)
        else:
            self.file = open(path, self.TEXT_MODES[mode], encoding="utf-8", newline="")

    def close(self) -> None:
        try:
            self.file.close()
        except OSError:
            pass

    def read_char(self) -> str:
        chunk = self.file.read(1)
        if isinstance(chunk, bytes):
            return chunk.decode("latin-1")
        return chunk

    def read_line(self) -> str:
        if self.binary:
            buffer = bytearray()
            while True:
                char = self.file.read(1)
                if not char:
                    break
                if char == b"\n":
                    break
                buffer += char
            return buffer.decode("latin-1").rstrip("\r")
        return self.file.readline().rstrip("\r\n")

    def write(self, text: str) -> None:
        if self.binary:
            self.file.write(text.encode("latin-1", "replace"))
        else:
            self.file.write(text)

    def flush(self) -> None:
        try:
            self.file.flush()
        except (OSError, ValueError):
            pass

    def tell(self) -> int:
        try:
            return int(self.file.tell())
        except (OSError, ValueError):
            return 0

    def seek(self, position: int) -> None:
        self.file.seek(max(0, int(position)))

    def size(self) -> int:
        try:
            position = self.file.tell()
            self.file.seek(0, os.SEEK_END)
            size = self.file.tell()
            self.file.seek(position)
            return int(size)
        except (OSError, ValueError):
            return 0

    def eof(self) -> bool:
        try:
            position = self.file.tell()
            chunk = self.file.read(1)
            self.file.seek(position)
        except (OSError, ValueError):
            return True
        return chunk in (b"", "")


class GraphicsHandle:
    kind = "graphics"

    def __init__(self, backend: GraphicsBackend, window: "Window | None" = None):
        self.backend = backend
        self.window = window

    def close(self) -> None:
        self.backend.close()

    def flush(self) -> None:
        self.backend.flush()


class WindowHandle:
    kind = "window"

    def __init__(self, window: Window):
        self.window = window

    def close(self) -> None:
        self.window.close()

    def flush(self) -> None:
        pass


class DllHandle:
    kind = "dll"

    def __init__(self, library: "winapi.NativeLibrary"):
        self.library = library

    def close(self) -> None:
        self.library.close()

    def flush(self) -> None:
        pass


class SerialHandle(FileHandle):
    """``OPEN "COMn:..." FOR RANDOM`` - a COM port instead of a file."""

    def __init__(self, spec: str, port: "serial.SerialPort"):
        self.path = spec
        self.mode = "random"
        self.binary = True
        self.length = 0
        self.fields = []
        self.port = port
        self.closed = False

    def close(self) -> None:
        if self.closed:
            return
        self.closed = True
        try:
            self.port.close()
        except Exception:  # pragma: no cover - best effort cleanup
            pass

    def read_char(self) -> str:
        return self.port.read(1)

    def read_chars(self, count: int) -> str:
        return self.port.read(count)

    def read_line(self) -> str:
        return self.port.read_line()

    def write(self, text: str) -> None:
        self.port.write(text)

    def flush(self) -> None:
        pass

    def tell(self) -> int:
        return 0

    def seek(self, position: int) -> None:
        return

    def size(self) -> int:
        return self.port.available()

    def txcount(self) -> int:
        return self.port.tx_count()

    def eof(self) -> bool:
        return self.port.available() == 0


class ProgramIO:
    """Console fallback used by the command line runner and by tests."""

    def __init__(self) -> None:
        self.buffer: list[str] = []
        self.inputs: list[str] = []
        self.clipboard = ""
        self.printer: list[str] = []
        self.printer_name = ""
        self.sounds: list[str] = []
        self.cursor_shape = "normal"
        self.title = ""
        self.mainwin_size: tuple[int, int] | None = None
        self.inkey = ""
        self.wave_mode = ""
        self.midi_length = 0.0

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
        self,
        title: str,
        width: int,
        height: int,
        bitmap_path: str | None,
        window: Window | None = None,
    ) -> GraphicsBackend:
        backend = NullGraphics(title, width, height)
        if window is not None:
            backend.attach_window(window)
        return backend

    def create_window(self, window: Window) -> object:
        return NullWindowRenderer()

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

    # ------------------------------------------------------------ input queue
    def push_input(self, text: str) -> None:
        self.inputs.append(text)

    def take_input(self) -> str | None:
        if self.inputs:
            return self.inputs.pop(0)
        return None

    # --------------------------------------------------------------- dialogs
    def file_dialog(self, title: str, template: str) -> str:
        return ""

    def color_dialog(self, start: str) -> str:
        return start

    def font_dialog(self, start: str) -> str:
        return start

    def printer_dialog(self) -> str:
        return ""

    def printer_write(self, text: str) -> None:
        self.printer.append(text)

    # ---------------------------------------------------------------- devices
    def beep(self) -> None:
        self.sounds.append("beep")

    def play_wave(self, path: str, mode: str = "") -> None:
        self.sounds.append(path if not mode else f"{path} ({mode})")
        self.wave_mode = mode

    def play_midi(self, path: str) -> float:
        self.sounds.append(path)
        self.midi_length = 0.0
        return self.midi_length

    def stop_midi(self) -> None:
        self.sounds.append("stop")

    def midi_position(self) -> float:
        return 0.0

    def bitmap_handle(self, source: object) -> int:
        return 0

    def set_cursor(self, shape: str) -> None:
        self.cursor_shape = shape

    def set_title(self, title: str) -> None:
        self.title = title

    def locate(self, column: int, row: int) -> None:
        pass

    def set_mainwin_size(self, columns: int, rows: int) -> None:
        self.mainwin_size = (columns, rows)

    def run_program(self, command: str) -> None:
        self.buffer.append(f"[run {command}]\n")

    def joystick(self, port: int) -> dict[str, float]:
        return {"x": 0.0, "y": 0.0, "z": 0.0, "button1": 0.0, "button2": 0.0}

    def popup_menu(self, items: list[tuple[str, str]]) -> str | None:
        return None

    def display_size(self) -> tuple[int, int]:
        return (1024, 768)

    def read_inkey(self) -> str:
        text = self.inkey
        self.inkey = ""
        return text


class ConsoleIO(ProgramIO):
    """Writes straight to stdout while the program runs."""

    def write(self, text: str) -> None:
        sys.stdout.write(text)
        sys.stdout.flush()

    def notice(self, message: str) -> None:
        sys.stdout.write(message + "\n")
        sys.stdout.flush()

    def printer_write(self, text: str) -> None:
        sys.stdout.write(text)
        sys.stdout.flush()

    def create_graphics(
        self,
        title: str,
        width: int,
        height: int,
        bitmap_path: str | None,
        window: Window | None = None,
    ) -> GraphicsBackend:
        backend = None
        if bitmap_path:
            try:
                from .wxgfx import create_bitmap_backend

                backend = create_bitmap_backend(bitmap_path, width, height)
            except ImportError:
                backend = None
            if backend is None:
                print(
                    f"lb4py: cannot draw to {bitmap_path!r} without wxPython and a display",
                    file=sys.stderr,
                )
        if backend is not None:
            return backend
        backend = NullGraphics(title, width, height)
        if window is not None:
            backend.attach_window(window)
        return backend


class Interpreter:
    def __init__(
        self,
        program: Program,
        io: ProgramIO | None = None,
        stop_event: threading.Event | None = None,
        max_steps: int = 40_000_000,
        program_dir: str | None = None,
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
        self.handles: dict[str, object] = {}
        self.resume_points: list[int] = []
        self.started = time.monotonic()
        self.out_column = 0
        self.pending_args: list[Value] = []
        self.pending_refs: list[Expr] = []
        self.return_address = 0
        self.call_depth = 0
        self.finished = False
        self.halted = False
        self.pending_controls: dict[str, list[dict[str, object]]] = {}
        self.pending_menus: dict[
            str, list[tuple[str, list[tuple[str, str | None]]]]
        ] = {}
        self.bitmaps: dict[str, object] = {}
        self.stylebits: dict[str, dict[str, int]] = {}
        self.structs: dict[str, object] = {}
        self.callbacks: list[object] = []
        self.dlls: dict[str, object] = {}
        self.oncomerror: str | None = None
        self.com_buffer = 0
        self.callback_lock = threading.RLock()
        self.serial_factory = serial.open_serial
        self.bitmap_handles: dict[str, int] = {}
        self.inkey = ""
        self.print_buffer: list[str] = []
        self.printer_font = ""
        self.print_copies = 1.0
        self.print_collate = 0.0
        self.data_index: dict[str, int] = {}
        self.error_handler: str | None = None
        self.error_pc: int | None = None
        self.error_depth = 1
        self.err_number = 0.0
        self.err_message = ""
        self.timer_ms = 0.0
        self.timer_handler: str | None = None
        self.timer_due = 0.0
        self.trace_level = 0.0
        self.cursor_shape = "normal"
        self.nomainwin = False
        self.mainwin_size: tuple[int, int] | None = None
        self.command_line = ""
        self.program_dir = os.path.abspath(program_dir) if program_dir else os.getcwd()
        self.default_dir = self.program_dir
        self.DISPATCH = {
            "assign": self.op_assign,
            "print": self.op_print,
            "lprint": self.op_lprint,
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
            "control": self.op_control,
            "menu": self.op_menu,
            "popupmenu": self.op_popupmenu,
            "beep": self.op_beep,
            "cls": self.op_cls,
            "locate": self.op_locate,
            "titlebar": self.op_titlebar,
            "mainwin": self.op_mainwin,
            "cursor": self.op_cursor,
            "trace": self.op_trace,
            "stylebits": self.op_stylebits,
            "struct": self.op_struct,
            "struct_assign": self.op_struct_assign,
            "callback": self.op_callback,
            "callfn": self.op_callfn,
            "maphandle": self.op_maphandle,
            "loadbmp": self.op_loadbmp,
            "unloadbmp": self.op_unloadbmp,
            "bmpsave": self.op_bmpsave,
            "read": self.op_read,
            "restore": self.op_restore,
            "sort": self.op_sort,
            "field": self.op_field,
            "get": self.op_get,
            "gettrim": self.op_gettrim,
            "put": self.op_put,
            "seek": self.op_seek,
            "files": self.op_files,
            "kill": self.op_kill,
            "mkdir": self.op_mkdir,
            "rmdir": self.op_rmdir,
            "name": self.op_name,
            "run": self.op_run,
            "on_error": self.op_on_error,
            "oncomerror": self.op_oncomerror,
            "resume": self.op_resume,
            "timer": self.op_timer,
            "scan": self.op_scan,
            "dump": self.op_dump,
            "stopmidi": self.op_stopmidi,
            "printerdialog": self.op_printerdialog,
            "playwave": self.op_playwave,
            "playmidi": self.op_playmidi,
            "readjoystick": self.op_readjoystick,
            "filedialog": self.op_filedialog,
            "colordialog": self.op_colordialog,
            "fontdialog": self.op_fontdialog,
            "calldll": self.op_calldll,
            "out": self.op_out,
        }

    # ------------------------------------------------------------- execution
    def run(self) -> "Interpreter":
        self.frames = [Frame(None, self.globals_scope)]
        self.pc = 0
        self.halted = False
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
                if self.halted or len(self.frames) <= 1:
                    return
                raise LBRuntimeError("missing END SUB/END FUNCTION")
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
                error.with_line(instruction.line)
                if self.error_handler is not None and not isinstance(error, LBStopped):
                    self.handle_error(error, instruction)
                    continue
                raise error from None
            except ZeroDivisionError:
                error = LBRuntimeError(
                    "division by zero", code=ERROR_CODES["division"]
                ).with_line(instruction.line)
                if self.error_handler is not None:
                    self.handle_error(error, instruction)
                    continue
                raise error from None
            if len(self.frames) < stop_depth:
                return

    def _poll(self) -> None:
        if self.stop_event is not None and self.stop_event.is_set():
            raise LBStopped("execution stopped")
        self.sync_graphics_input()
        label = self.io.take_branch()
        if label:
            self.enter_branch(label)

    def sync_graphics_input(self) -> None:
        """Publish MouseX, MouseY and Inkey$ from the graphics surfaces."""
        for handle in list(self.handles.values()):
            if not isinstance(handle, GraphicsHandle):
                continue
            backend = handle.backend
            self.globals_scope.vars["mousex"] = float(backend.mouse_x)
            self.globals_scope.vars["mousey"] = float(backend.mouse_y)
            text = backend.take_inkey()
            if text:
                self.inkey = text
                self.io.inkey = text

    def check_stop(self) -> None:
        if self.stop_event is not None and self.stop_event.is_set():
            raise LBStopped("execution stopped")

    def enter_branch(self, label: str) -> None:
        """Jump into an event branch while the program is running.

        A branch that runs into WAIT gives control back to the program it
        interrupted, so a TIMER branch cannot swallow the main flow.  A program
        that is already sitting in WAIT has nothing to return to, so it jumps
        without remembering a place.
        """
        self.resume_points.append(self.pc)
        self.goto_label(label)

    def goto_label(self, label: str) -> None:
        key = label.strip().lower().strip("[]").strip()
        if key not in self.program.labels:
            raise LBRuntimeError(
                f"Branch label not found: [{label}]", code=ERROR_CODES["label"]
            )
        self.pc = self.program.labels[key]

    # ---------------------------------------------------------- error trapping
    def handle_error(self, error: LBError, instruction: Instr) -> None:
        self.err_number = float(getattr(error, "code", 0) or 0)
        self.err_message = error.message
        self.error_pc = self.pc - 1
        while len(self.frames) > max(1, self.error_depth):
            self.frames.pop()
        self.goto_label(self.error_handler or "")

    @property
    def frame(self) -> Frame:
        return self.frames[-1]

    def scope_for(self, name: str) -> Scope:
        if name in self.program.globals:
            return self.globals_scope
        return self.frame.scope

    @property
    def array_scope(self) -> Scope:
        """Arrays are global to a program, unlike scalars."""
        return self.globals_scope

    def get_var(self, name: str) -> Value:
        scope = self.scope_for(name)
        if name in scope.vars:
            return scope.vars[name]
        if name.endswith("$"):
            return ""
        return 0.0

    def set_var(self, name: str, value: Value) -> None:
        reference = self.frame.byref.get(name)
        if reference is not None:
            scope, target = reference
            scope.vars[target] = coerce_for(target, value)
            return
        self.scope_for(name).vars[name] = coerce_for(name, value)

    def get_array(self, name: str, dims: int) -> Array:
        scope = self.array_scope
        array = scope.arrays.get(name)
        if array is None:
            sizes = [10] * max(1, dims)
            array = Array(sizes, name.endswith("$"))
            scope.arrays[name] = array
        return array

    def dim_array(self, name: str, sizes: list[int]) -> None:
        scope = self.array_scope
        scope.arrays[name] = Array(sizes, name.endswith("$"))
        scope.dimmed.add(name)

    def replace_array(self, name: str, dims: list[int]) -> Array:
        scope = self.array_scope
        array = Array(dims, name.endswith("$"))
        scope.arrays[name] = array
        scope.dimmed.add(name)
        return array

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
                constant = WIN32_CONSTANTS.get(name)
                if constant is not None:
                    return float(constant)
            return self.get_var(name)
        if kind is Binary:
            return self.eval_binary(expression)  # type: ignore[arg-type]
        if kind is CallExpr:
            return self.eval_call(expression)  # type: ignore[arg-type]
        if kind is Unary:
            return self.eval_unary(expression)  # type: ignore[arg-type]
        if kind is StructField:
            struct = self.get_struct(expression.struct)  # type: ignore[attr-defined]
            field = expression.field  # type: ignore[attr-defined]
            return float(struct.get(field))
        if kind is StructPointer:
            return winapi.StructPointer(
                self.get_struct(expression.struct)  # type: ignore[attr-defined]
            )
        if kind is HandleRef:
            return HandleToken(expression.name)  # type: ignore[attr-defined]
        raise LBRuntimeError(f"cannot evaluate {expression!r}")

    def eval_unary(self, expression: Unary) -> Value:
        op = expression.op
        if op == "not":
            return float(~_as_int(self.eval(expression.operand), "NOT"))
        value = to_num(self.eval(expression.operand), "unary minus")
        return -value if op == "-" else value

    def eval_binary(self, expression: Binary) -> Value:
        op = expression.op
        if op in ("and", "or", "xor"):
            left = self.eval(expression.left)
            right = self.eval(expression.right)
            return float(
                _bitwise(op, _as_int(left, op.upper()), _as_int(right, op.upper()))
            )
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
                raise LBRuntimeError("division by zero", code=ERROR_CODES["division"])
            return first / second
        if op == "mod":
            if second == 0:
                raise LBRuntimeError("division by zero", code=ERROR_CODES["division"])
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
        depth = len(self.frames)
        try:
            self.enter_call(routine, args)
            self.execute(depth + 1)
        finally:
            self.call_depth = max(0, self.call_depth - 1)
        result = self.frames[depth - 1].last_result
        return 0.0 if result is None else result

    def enter_call(self, routine: Routine, args: list[Value]) -> None:
        self.call_depth += 1
        if self.call_depth > 2000:
            self.call_depth -= 1
            raise LBRuntimeError(f"too many nested calls in {routine.name}")
        self.return_address = self.pc
        self.pending_args = args
        self.pc = routine.start

    def call_sub(self, routine: Routine, args: list[Value]) -> None:
        depth = len(self.frames)
        try:
            self.enter_call(routine, args)
            self.execute(depth + 1)
        finally:
            self.call_depth = max(0, self.call_depth - 1)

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
        target = getattr(instruction, "target", None)
        if target is not None and stack:
            stack.pop()
        elif stack:
            target = stack.pop()
        else:
            raise LBRuntimeError("RETURN without GOSUB", code=ERROR_CODES["return"])
        self.pc = target

    def op_if_false(self, instruction: Instr) -> None:
        if not to_bool(self.eval(instruction.cond)):
            self.pc = instruction.target

    def op_if_true(self, instruction: Instr) -> None:
        if to_bool(self.eval(instruction.cond)):
            self.pc = instruction.target

    def op_end(self, instruction: Instr) -> None:
        self.halted = True
        self.resume_points.clear()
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

    def _compose(
        self, items: list[tuple[Expr | None, str | None]]
    ) -> tuple[str, str | None, int]:
        chunks: list[str] = []
        column = self.out_column
        trailing: str | None = None
        for expression, separator in items:
            if expression is not None:
                text = self._format_value(expression)
                chunks.append(text)
                column += len(text)
            if separator == ",":
                padding = COLUMN_WIDTH - (column % COLUMN_WIDTH)
                chunks.append(" " * padding)
                column += padding
            trailing = separator
        return "".join(chunks), trailing, column

    def op_print(self, instruction: Instr) -> None:
        handle = self.eval(instruction.handle) if instruction.handle is not None else None
        if isinstance(handle, HandleToken):
            base, ext = self.resolve_device(handle)
            device = self.handles.get(base)
            if device is None:
                raise LBRuntimeError(
                    f"file #{base} is not open", code=ERROR_CODES["handle"]
                )
            if isinstance(device, WindowHandle):
                text, trailing, _ = self._compose(instruction.items)
                self.send_to_window(device.window, ext, text, trailing not in (";", ","))
                return
            if isinstance(device, GraphicsHandle):
                if ext and device.window is not None:
                    text, trailing, _ = self._compose(instruction.items)
                    self.send_to_window(device.window, ext, text, trailing not in (";", ","))
                    return
                self.send_to_graphics(device, instruction)
                return
            handle = device
        if isinstance(handle, GraphicsHandle):
            self.send_to_graphics(handle, instruction)
            return

        text, trailing, column = self._compose(instruction.items)
        ends_line = trailing not in (";", ",")
        if isinstance(handle, FileHandle):
            try:
                handle.write(text + ("\n" if ends_line else ""))
            except serial.SerialError as error:
                self.com_fault(error)
                return
            except (OSError, ValueError) as error:
                raise LBRuntimeError(
                    f"cannot write to {handle.path}: {getattr(error, 'strerror', error)}"
                ) from None
            handle.flush()
            return
        self.io.write(text + ("\n" if ends_line else ""))
        self.out_column = 0 if ends_line else column

    def op_lprint(self, instruction: Instr) -> None:
        text, trailing, _ = self._compose(instruction.items)
        self.print_buffer.append(text + ("\n" if trailing not in (";", ",") else ""))

    def op_input(self, instruction: Instr) -> None:
        handle = self.eval(instruction.handle) if instruction.handle is not None else None
        if isinstance(handle, HandleToken):
            base, ext = self.resolve_device(handle)
            device = self.handles.get(base)
            if device is None:
                raise LBRuntimeError(
                    f"file #{base} is not open", code=ERROR_CODES["handle"]
                )
            if isinstance(device, WindowHandle):
                self.window_input(device, instruction)
                return
            handle = device
        targets = instruction.targets
        if isinstance(handle, FileHandle):
            try:
                line = handle.read_line()
            except serial.SerialError as error:
                self.com_fault(error)
                return
            values = _split_input(line)
        else:
            prompt = (
                self._format_value(instruction.prompt)
                if instruction.prompt is not None
                else ""
            )
            line = self.read_input_line(prompt)
            if line is None:
                return
            if len(targets) == 1 and instruction.prompt is None:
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

    def read_input_line(self, prompt: str) -> str | None:
        """Read a line, servicing events while waiting (as Liberty BASIC does)."""
        while True:
            value = self.io.take_input()
            if value is not None:
                return value
            if self.dispatch_pending_events(resume=True):
                return None
            value = self.io.take_input()
            if value is not None:
                return value
            if not self.event_sources():
                return self.io.read_line(prompt)
            time.sleep(0.02)

    def window_input(self, handle: WindowHandle, instruction: Instr) -> None:
        window = handle.window
        values = list(window.pending)
        window.pending = []
        window.targets = []
        if not values:
            raise LBRuntimeError(
                "Input past end of file (no result was requested from this handle)",
                code=ERROR_CODES["eof"],
            )
        for position, (name, indices) in enumerate(instruction.targets):
            value = values[position] if position < len(values) else ""
            text = to_str(value)
            converted: Value = text if name.endswith("$") else parse_leading_number(text)
            if indices:
                array = self.get_array(name, len(indices))
                array.set(
                    [to_index(self.eval(index), "subscript") for index in indices],
                    coerce_for(name, converted),
                )
            else:
                self.set_var(name, converted)

    def op_line_input(self, instruction: Instr) -> None:
        handle = self.eval(instruction.handle) if instruction.handle is not None else None
        if isinstance(handle, HandleToken):
            base, ext = self.resolve_device(handle)
            device = self.handles.get(base)
            if isinstance(device, WindowHandle):
                self.window_input(device, instruction)
                return
            handle = device
        if isinstance(handle, FileHandle):
            line = handle.read_line()
        else:
            prompt = (
                self._format_value(instruction.prompt)
                if instruction.prompt is not None
                else ""
            )
            line = self.read_input_line(prompt)
            if line is None:
                return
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

    # -------------------------------------------------------------- routines
    def op_call(self, instruction: Instr) -> None:
        routine = instruction.routine
        self.return_address = self.pc
        self.pending_args = [self.eval(argument) for argument in instruction.args]
        self.pending_refs = (
            list(instruction.args) if getattr(routine, "byref", None) else []
        )
        self.pc = routine.start

    def op_enter(self, instruction: Instr) -> None:
        routine = instruction.routine
        values = self.pending_args
        refs = self.pending_refs
        self.pending_args = []
        self.pending_refs = []
        if len(values) != len(routine.params):
            raise LBRuntimeError(
                f"{routine.name.upper()} expects {len(routine.params)} argument(s) "
                f"but got {len(values)}"
            )
        frame = Frame(routine, Scope(), self.return_address)
        for position, (name, value) in enumerate(zip(routine.params, values)):
            frame.scope.vars[name] = coerce_for(name, value)
            if position in routine.byref and position < len(refs):
                expression = refs[position]
                if isinstance(expression, VarRef):
                    caller = self.scope_for(expression.name)
                    frame.byref[name] = (caller, expression.name)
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
    def resolve_device(self, token: HandleToken | str) -> tuple[str, str]:
        name = token.name if isinstance(token, HandleToken) else str(token)
        if name.endswith("$"):
            text = to_str(self.get_var(name)).strip()
            if text.startswith("#"):
                text = text[1:]
            if text:
                name = text
        base, _, ext = name.partition(".")
        return base.lower(), ext.lower()

    def resolve_handle(self, token: HandleToken | str) -> FileHandle | GraphicsHandle:
        base, _ = self.resolve_device(token)
        handle = self.handles.get(base)
        if handle is None:
            raise LBRuntimeError(f"file #{base} is not open", code=ERROR_CODES["handle"])
        return handle  # type: ignore[return-value]

    def open_file(self, name: str, path: str, mode: str, length: int = 0) -> FileHandle:
        if mode not in ("input", "output", "append", "binary", "random"):
            raise LBRuntimeError(f"OPEN FOR {mode.upper()} is not supported")
        try:
            handle = FileHandle(path, mode, length)
        except OSError as error:
            raise LBRuntimeError(_os_error(error), code=_os_code(error)) from None
        self.handles[name.lower()] = handle
        return handle

    def open_graphics(self, name: str, spec: str, mode: str, style: str = "") -> GraphicsHandle:
        width = 640
        height = 480
        width = int(self._global_number("windowwidth", width))
        height = int(self._global_number("windowheight", height))
        bitmap_path = None
        if spec.lower().endswith(GRAPHICS_EXTENSIONS):
            bitmap_path = spec
        key = name.lower()
        window = self.graphics_window(name, spec, mode + style, width, height)
        if window is not None:
            for title, items in self.pending_menus.pop(key, []):
                window.add_menu(title, items)
        backend = self.io.create_graphics(spec, width, height, bitmap_path, window)
        backend.handle_name = f"#{name}"
        if window is not None:
            window.bitmaps = self.bitmaps
            for spec2 in self.pending_controls.pop(key, []):
                window.add_control(self.build_control(window, spec2))
            window.refresh()
        else:
            backend.controls.extend(self.pending_controls.pop(key, []))
        self.bitmap_sink_attach(backend)
        handle = GraphicsHandle(backend, window)
        self.handles[name.lower()] = handle
        return handle

    def graphics_window(
        self, name: str, title: str, style: str, width: int, height: int
    ) -> Window | None:
        """The window model a graphics surface needs when controls sit on it."""
        key = name.lower()
        if not self.pending_controls.get(key) and not self.pending_menus.get(key):
            return None
        x = self._setting("upperleftx")
        y = self._setting("upperlefty")
        position = None
        if isinstance(x, (int, float)) and isinstance(y, (int, float)):
            position = (int(x), int(y))
        window = Window(
            title=title,
            kind="graphics",
            width=width,
            height=height,
            position=position,
            style=style,
        )
        window.bind(key)
        window.background = to_str(self._setting("backgroundcolor$") or "")
        window.foreground = to_str(self._setting("foregroundcolor$") or "")
        window.lookup = self.lookup_variable
        window.file_reader = self.read_file_contents
        return window

    def op_open(self, instruction: Instr) -> None:
        name = instruction.handle
        if not name:
            raise LBRuntimeError("OPEN needs a handle, for example AS #f")
        spec = to_str(self.eval(instruction.spec))
        mode = instruction.mode
        length = 0
        if getattr(instruction, "length", None) is not None:
            length = to_index(self.eval(instruction.length), "LEN")
        if mode in WINDOW_MODES:
            self.open_window(name, spec, mode, getattr(instruction, "style", "") or "")
            return
        style = getattr(instruction, "style", "") or ""
        if mode == "graphics" or mode.startswith("graphics"):
            self.open_graphics(name, spec, mode, style)
            return
        if mode == "bitmap":
            self.open_graphics(name, spec, mode, style)
            return
        if mode == "dll":
            self.open_dll(name, spec)
            return
        if serial.is_serial_spec(spec):
            self.open_serial(name, spec)
            return
        self.open_file(name, self.resolve_path(spec), mode, length)

    def resolve_path(self, text: str) -> str:
        """Where a path a program names actually lives.

        Liberty BASIC runs a program with the program's own folder as the current
        directory, so ``OPEN "numbers.txt"`` and ``LOADBMP "bmp\\x.bmp"`` name the
        files beside the .bas file no matter where the port was started.  A path
        that is already absolute is left alone.
        """
        path = host_path(text)
        if self.program_dir and not os.path.isabs(path):
            return os.path.join(self.program_dir, path)
        return path

    def open_dll(self, name: str, spec: str) -> DllHandle:
        library = winapi.open_library(spec)
        handle = DllHandle(library)
        self.handles[name.lower()] = handle
        self.dlls[name.lower()] = library
        return handle

    def open_serial(self, name: str, spec: str) -> SerialHandle | None:
        buffer = self.globals_scope.vars.get("com")
        size = int(buffer) if isinstance(buffer, (int, float)) and buffer > 0 else 0
        try:
            port = self.serial_factory(spec, size)
        except serial.SerialError as error:
            self.com_fault(error)
            return None
        handle = SerialHandle(spec, port)
        self.handles[name.lower()] = handle
        return handle

    def com_fault(self, error: "serial.SerialError") -> None:
        """Report a serial fault through ONCOMERROR, or raise it."""
        self.set_var("comerror$", error.message)
        self.set_var("comportnumber", float(error.port))
        self.set_var("comerrornumber", float(error.code))
        if self.oncomerror:
            self.goto_label(self.oncomerror)
            return
        raise LBRuntimeError(error.message, code=ERROR_CODES["file"])

    def serial_guard(self, action: object, *args: object) -> object:
        """Run a serial operation, handing faults to ONCOMERROR."""
        try:
            return action(*args)  # type: ignore[operator]
        except serial.SerialError as error:
            self.com_fault(error)
            return None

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
                raise LBRuntimeError(
                    f"file #{name} is not open", code=ERROR_CODES["handle"]
                )
            handle.close()

    def close_all(self) -> None:
        for handle in list(self.handles.values()):
            try:
                handle.close()
            except Exception:  # pragma: no cover - best effort cleanup
                pass
        self.handles.clear()

    # ------------------------------------------------------------ windows/GUI
    def open_window(self, name: str, title: str, kind: str, style: str) -> WindowHandle:
        key = name.lower()
        width = int(self._global_number("windowwidth", 320))
        height = int(self._global_number("windowheight", 240))
        x = self._setting("upperleftx")
        y = self._setting("upperlefty")
        position = None
        if isinstance(x, (int, float)) and isinstance(y, (int, float)):
            position = (int(x), int(y))
        window = Window(
            title=title,
            kind=kind,
            width=width,
            height=height,
            position=position,
            style=style,
        )
        window.bind(key)
        self._apply_stylebits(window, key)
        if "" in window.controls:
            self._apply_stylebits(window.controls[""], key)
        window.background = to_str(self._setting("backgroundcolor$") or "")
        window.foreground = to_str(self._setting("foregroundcolor$") or "")
        renderer = self.io.create_window(window)
        window.renderer = renderer if renderer is not None else NullWindowRenderer()
        window.lookup = self.lookup_variable
        window.file_reader = self.read_file_contents
        for spec in self.pending_controls.pop(key, []):
            window.add_control(self.build_control(window, spec))
        window.bitmaps = self.bitmaps
        for title, items in self.pending_menus.pop(key, []):
            window.add_menu(title, items)
        window.refresh()
        handle = WindowHandle(window)
        self.handles[key] = handle
        return handle

    def _apply_stylebits(self, target: object, base: str, name: str = "") -> None:
        bits = self.stylebits.get(f"{base}.{name}" if name else base)
        if bits is None:
            return
        target.style_add = bits["add"]
        target.style_remove = bits["remove"]
        target.style_add_ex = bits["add_ex"]
        target.style_remove_ex = bits["remove_ex"]

    def bitmap_handle(self, name: str) -> int:
        """HBMP("name"): the native handle of a bitmap loaded with LOADBMP."""
        key = str(name).strip().lower()
        if key in self.bitmap_handles:
            return self.bitmap_handles[key]
        source = self.bitmaps.get(key)
        if source is None:
            return 0
        value = int(self.io.bitmap_handle(source))
        if not value:
            for handle in list(self.handles.values()):
                if isinstance(handle, GraphicsHandle):
                    value = int(handle.backend.bitmap_handle(source))
                    if value:
                        break
        if value:
            self.bitmap_handles[key] = value
        return value

    def native_handle(self, token: object) -> int:
        """HWND(#handle): the native handle behind a window or control."""
        base, ext = self.resolve_device(token if token is not None else "")
        handle = self.handles.get(base)
        if not isinstance(handle, WindowHandle):
            return 0
        window = handle.window
        if ext:
            return int(window.renderer.control_handle(ext) or 0)
        return int(window.renderer.frame_handle(window) or 0)

    def _global_number(self, name: str, default: float) -> float:
        """A window setting such as WindowWidth, wherever the program set it."""
        value = self.lookup_variable(name)
        if isinstance(value, (int, float)) and value > 0:
            return float(value)
        return default

    def _setting(self, name: str) -> Value | None:
        """A window setting, which Liberty BASIC reads from every scope."""
        return self.lookup_variable(name)

    def lookup_variable(self, name: str) -> Value | None:
        key = name.strip().lower()
        if not key or key.startswith("#") or " " in key:
            return None
        if key in self.frame.scope.vars:
            return self.frame.scope.vars[key]
        if key in self.globals_scope.vars:
            return self.globals_scope.vars[key]
        return None

    def read_file_contents(self, name: str) -> str:
        base, _ = self.resolve_device(name)
        handle = self.handles.get(base)
        if not isinstance(handle, FileHandle) or isinstance(handle, SerialHandle):
            return ""
        try:
            position = handle.file.tell()
            text = handle.file.read()
            handle.file.seek(position)
        except (OSError, ValueError):
            return ""
        if isinstance(text, bytes):
            return text.decode("latin-1")
        return text

    def build_control(self, window: Window, spec: dict[str, object]) -> Control:
        kind = str(spec.get("kind", ""))
        name = str(spec.get("name", ""))
        if not name and not (kind == "texteditor" and window.kind == "text"):
            name = self.control_name(window, kind)
        control = Control(kind, window.handle_base, name)
        control.label = to_str(spec.get("label", ""))
        control.handlers = (
            _handler_or_none(spec.get("handler")),
            _handler_or_none(spec.get("handler2")),
        )
        control.corner = str(spec.get("corner") or "ul")
        geometry = spec.get("geometry") or []
        numbers = [to_num(value, "control geometry") for value in geometry]
        while len(numbers) < 4:
            numbers.append(0.0)
        control.x = int(numbers[0])
        control.y = int(numbers[1])
        control.width = int(numbers[2])
        control.height = int(numbers[3])
        control.source = to_str(spec.get("source", ""))
        if kind in ("textbox", "statictext", "button", "groupbox"):
            control.text = control.label
        color = {
            "textbox": "textboxcolor$",
            "texteditor": "texteditorcolor$",
            "listbox": "listboxcolor$",
            "combobox": "comboboxcolor$",
        }.get(kind)
        if color:
            control.background = to_str(self.globals_scope.vars.get(color, ""))
        if kind in ("listbox", "combobox"):
            control.array = str(spec.get("array", "")).lower()
            control.reload = lambda name=control.array: self.array_items(name)
            control.items = control.reload()
        if kind == "radiobutton":
            groups = [c for c in window.controls.values() if c.kind == "groupbox"]
            if groups:
                control.group = groups[-1].name
        self._apply_stylebits(control, window.handle_base, control.name)
        if kind == "graphicbox":
            window.create_graphicbox(control)
            backend = control.graphics
            if backend is not None:
                backend.handle_name = control.handle
                self.bitmap_sink_attach(backend)
        return control

    @staticmethod
    def control_name(window: Window, kind: str) -> str:
        """Liberty BASIC names a control that was declared without one."""
        index = 1
        while f"{kind}{index}" in window.controls:
            index += 1
        return f"{kind}{index}"

    def array_items(self, name: str) -> list[str]:
        """The items a listbox or combobox shows from an array.

        Liberty BASIC keeps the item count in element 0 and the items after it,
        so a one dimensional array gives elements 1 to n, and a two dimensional
        one, such as FILES fills, gives the first column of each row.  An array
        with no count in element 0 is taken whole, which is what a program that
        fills the elements from 1 up without a count needs.
        """
        array = self.array_scope.arrays.get(name)
        if array is None:
            return []
        data = array.data
        count = _array_count(data[0] if data else "")
        if count is not None:
            if len(array.dims) == 1:
                return [to_str(value) for value in data[1 : count + 1]]
            columns = array.dims[1] + 1
            return [to_str(data[row * columns]) for row in range(1, count + 1)]
        return [to_str(value) for value in data if to_str(value) != ""]

    def op_control(self, instruction: Instr) -> None:
        spec = instruction.spec
        fields: dict[str, object] = {
            "kind": spec["kind"],
            "window": spec["window"],
            "name": spec["name"],
        }
        for key in ("label", "handler", "handler2", "corner", "source", "array"):
            if key in spec:
                fields[key] = self.eval(spec[key])
        if spec["kind"] == "bmpbutton" and isinstance(fields.get("source"), str):
            fields["source"] = self.resolve_path(fields["source"])
        if "geometry" in spec:
            fields["geometry"] = [self.eval(value) for value in spec["geometry"]]
        self.pending_controls.setdefault(str(spec["window"]), []).append(fields)

    def op_menu(self, instruction: Instr) -> None:
        title = to_str(self.eval(instruction.title))
        self.pending_menus.setdefault(instruction.window, []).append(
            (title, self.menu_items(instruction.items))
        )

    def menu_items(self, items: list) -> list[tuple[str, str | None]]:
        built: list[tuple[str, str | None]] = []
        for text, handler in items:
            if text is None:
                built.append(("|", None))
                continue
            resolved = None if handler is None else self.eval(handler)
            built.append((to_str(self.eval(text)), _handler_or_none(resolved)))
        return built

    def op_popupmenu(self, instruction: Instr) -> None:
        items = self.menu_items(instruction.items)
        chosen = self.io.popup_menu([(text, h) for text, h in items if h])
        if chosen:
            self.dispatch_event(chosen, "#menu")

    def send_to_window(
        self, window: Window, ext: str, text: str, newline: bool
    ) -> None:
        window.command(ext, text, newline)
        self.assign_window_results(window)
        if window.closed:
            self.forget_window(window)

    def forget_window(self, window: Window) -> None:
        for key, handle in list(self.handles.items()):
            if isinstance(handle, WindowHandle) and handle.window is window:
                self.handles.pop(key, None)

    def assign_window_results(self, window: Window) -> None:
        for name, value in zip(window.targets, window.pending):
            if name.endswith("$") or isinstance(value, str):
                self.set_var(name, to_str(value))
            else:
                self.set_var(name, float(value))
        window.targets = []

    def send_to_graphics(self, handle: GraphicsHandle, instruction: Instr) -> None:
        text = "".join(
            self._format_value(expression)
            for expression, _ in instruction.items
            if expression is not None
        )
        try:
            commands = parse_commands(text)
        except LBRuntimeError as error:
            raise error.with_line(instruction.line) from None
        self.bitmap_sink_attach(handle.backend)
        handle.backend.execute(commands)
        self.assign_graphics_results(handle)
        handle.backend.flush()

    def assign_graphics_results(self, handle: GraphicsHandle) -> None:
        for results in handle.backend.take_results():
            for name, value in results:
                self.set_var(name, value)

    # ----------------------------------------------------------------- events
    def event_sources(self) -> bool:
        if self.io.has_windows():
            return True
        if self.timer_handler and self.timer_ms > 0:
            return True
        for handle in self.handles.values():
            if isinstance(handle, WindowHandle):
                if not handle.window.closed:
                    return True
                continue
            if isinstance(handle, GraphicsHandle):
                if handle.window is not None and not handle.window.closed:
                    return True
                if handle.backend.accepts_events():
                    return True
        return False

    def next_event(self) -> tuple[str, str] | None:
        now = time.monotonic()
        if self.timer_handler and self.timer_ms > 0 and now >= self.timer_due:
            self.timer_due = now + self.timer_ms / 1000.0
            return (self.timer_handler, "#timer")
        for base, handle in list(self.handles.items()):
            if isinstance(handle, WindowHandle):
                event = handle.window.take_event()
                if event is not None:
                    return event
            elif isinstance(handle, GraphicsHandle):
                if handle.window is not None:
                    event = handle.window.take_event()
                    if event is not None:
                        return event
                event = handle.backend.take_event()
                if event is not None:
                    return event
        return None

    def dispatch_event(self, handler: str, handle: str, resume: bool = False) -> bool:
        text = handler.strip()
        if not text:
            return False
        if text.startswith("["):
            if resume:
                self.enter_branch(text)
            else:
                self.goto_label(text)
            return True
        routine = self.program.routines.get(text.lower())
        if routine is not None:
            self.call_sub(routine, [handle] if routine.params else [])
            return False
        self.io.push_input(text)
        return False

    def dispatch_pending_events(self, resume: bool = False) -> bool:
        event = self.next_event()
        if event is None:
            return False
        self.sync_graphics_input()
        return self.dispatch_event(event[0], event[1], resume)

    def op_wait(self, instruction: Instr) -> None:
        if instruction.expr is None:
            if self.resume_points:
                self.pc = self.resume_points.pop()
                return
            while True:
                self.check_stop()
                if self.dispatch_pending_events():
                    return
                self._poll()
                if not self.event_sources():
                    if self.suspended_surface():
                        self.op_end(instruction)
                    return
                time.sleep(0.02)
        milliseconds = to_num(self.eval(instruction.expr), "WAIT")
        remaining = max(0.0, milliseconds) / 1000.0
        while remaining > 0:
            self.check_stop()
            chunk = min(remaining, 0.02)
            time.sleep(chunk)
            remaining -= chunk
            self.dispatch_pending_events()

    def suspended_surface(self) -> bool:
        """True when a drawing surface is open but can never hand over an event.

        Liberty BASIC's WAIT suspends the program until an event arrives.  With no
        display nothing can arrive, so the program stops there instead of running
        on into the branch labels that follow the WAIT.
        """
        return any(
            isinstance(handle, GraphicsHandle) and handle.backend.open
            for handle in self.handles.values()
        )

    def op_scan(self, instruction: Instr) -> None:
        self.dispatch_pending_events(resume=True)
        self._poll()

    def op_timer(self, instruction: Instr) -> None:
        milliseconds = to_num(self.eval(instruction.expr), "TIMER")
        handler = None
        if getattr(instruction, "handler", None) is not None:
            handler = to_str(self.eval(instruction.handler)) or None
        if milliseconds <= 0 or not handler:
            self.timer_ms = 0.0
            self.timer_handler = None
            return
        self.timer_ms = milliseconds
        self.timer_handler = handler
        self.timer_due = time.monotonic() + milliseconds / 1000.0

    # ------------------------------------------------------------ error control
    def op_on_error(self, instruction: Instr) -> None:
        label = getattr(instruction, "error_label", None)
        if label in (None, "", "0"):
            self.error_handler = None
            return
        self.error_handler = label
        self.error_depth = len(self.frames)

    def op_oncomerror(self, instruction: Instr) -> None:
        self.oncomerror = getattr(instruction, "error_label", None) or None

    def op_resume(self, instruction: Instr) -> None:
        label = getattr(instruction, "resume_label", None)
        if label:
            self.goto_label(label)
            return
        if self.error_pc is None:
            raise LBRuntimeError("RESUME without an error")
        self.pc = self.error_pc
        self.error_pc = None

    # ----------------------------------------------------------------- printer
    def op_dump(self, instruction: Instr) -> None:
        if self.print_buffer:
            self.io.printer_write("".join(self.print_buffer))
            self.print_buffer.clear()

    def op_printerdialog(self, instruction: Instr) -> None:
        name = self.io.printer_dialog()
        self.io.printer_name = name
        self.set_var("printername$", name)
        self.set_var("printcopies", self.print_copies)
        self.set_var("printcollate", self.print_collate)

    # ----------------------------------------------------------------- devices
    def op_beep(self, instruction: Instr) -> None:
        self.io.beep()

    def op_cls(self, instruction: Instr) -> None:
        self.io.clear_text()
        self.out_column = 0

    def op_locate(self, instruction: Instr) -> None:
        column = to_index(self.eval(instruction.column), "LOCATE column")
        row = to_index(self.eval(instruction.row), "LOCATE row")
        self.io.locate(column, row)

    def op_titlebar(self, instruction: Instr) -> None:
        self.io.set_title(to_str(self.eval(instruction.expr)))

    def op_mainwin(self, instruction: Instr) -> None:
        values = [to_index(self.eval(value), "MAINWIN") for value in instruction.values]
        columns = values[0] if values else 80
        rows = values[1] if len(values) > 1 else 25
        self.mainwin_size = (columns, rows)
        self.io.set_mainwin_size(columns, rows)

    def op_cursor(self, instruction: Instr) -> None:
        shape = to_str(self.eval(instruction.shape)).lower()
        self.cursor_shape = shape
        self.io.set_cursor(shape)

    def op_trace(self, instruction: Instr) -> None:
        self.trace_level = to_num(self.eval(instruction.expr), "TRACE")

    def op_stylebits(self, instruction: Instr) -> None:
        base, ext = self.resolve_device(instruction.handle)
        values = [
            to_index(self.eval(value), "STYLEBITS") for value in instruction.values
        ]
        while len(values) < 4:
            values.append(0)
        self.stylebits[f"{base}.{ext}" if ext else base] = {
            "add": values[0],
            "remove": values[1],
            "add_ex": values[2],
            "remove_ex": values[3],
        }

    def op_maphandle(self, instruction: Instr) -> None:
        old = instruction.old.lower()
        new = to_str(self.eval(instruction.new)).strip()
        if new.startswith("#"):
            new = new[1:]
        new = new.lower()
        handle = self.handles.pop(old, None)
        if handle is None:
            raise LBRuntimeError(f"#{old} is not open", code=ERROR_CODES["handle"])
        if isinstance(handle, WindowHandle):
            handle.window.bind(new)
        self.handles[new] = handle

    def op_loadbmp(self, instruction: Instr) -> None:
        name = to_str(self.eval(instruction.name)).lower()
        source = self.eval(instruction.source)
        if isinstance(source, str):
            source = self.resolve_path(source)
            if not os.path.exists(source):
                raise LBRuntimeError(
                    f"cannot find bitmap {source!r}", code=ERROR_CODES["file"]
                )
            self.bitmaps[name] = source
        else:
            self.bitmaps[name] = source

    def op_unloadbmp(self, instruction: Instr) -> None:
        self.bitmaps.pop(to_str(self.eval(instruction.name)).lower(), None)

    def op_bmpsave(self, instruction: Instr) -> None:
        name = to_str(self.eval(instruction.name)).lower()
        path = self.resolve_path(to_str(self.eval(instruction.path)))
        image = self.bitmaps.get(name)
        if image is None:
            raise LBRuntimeError(f"no bitmap called {name!r}")
        save = getattr(image, "save", None)
        if save is not None:
            save(path)
            return
        self.io.buffer.append(f"[bmpsave {name} {path}]\n")

    def bitmap_sink_attach(self, backend: GraphicsBackend) -> None:
        backend.bitmaps = self.bitmaps
        backend.result_sink = self

    # -------------------------------------------------------------------- data
    def current_data_key(self) -> str:
        routine = self.frame.routine
        if routine is None:
            return ""
        return routine.name

    def op_read(self, instruction: Instr) -> None:
        key = self.current_data_key()
        items = self.program.data.get(key, [])
        position = self.data_index.get(key, 0)
        for name, indices in instruction.targets:
            if position >= len(items):
                raise LBRuntimeError("Read past end of DATA", code=ERROR_CODES["data"])
            raw = items[position]
            position += 1
            if name.endswith("$"):
                value: Value = to_str(raw)  # type: ignore[arg-type]
            else:
                value = (
                    float(raw)
                    if isinstance(raw, (int, float))
                    else parse_leading_number(str(raw))
                )
            if indices:
                array = self.get_array(name, len(indices))
                array.set(
                    [to_index(self.eval(index), "subscript") for index in indices],
                    coerce_for(name, value),
                )
            else:
                self.set_var(name, value)
        self.data_index[key] = position

    def op_restore(self, instruction: Instr) -> None:
        key = getattr(instruction, "key", "") or self.current_data_key()
        label = getattr(instruction, "data_label", None)
        if label:
            lookup = f"{key}:{label}"
            if lookup not in self.program.data_labels:
                raise LBRuntimeError(
                    f"Branch label not found: [{label}]", code=ERROR_CODES["label"]
                )
            self.data_index[key] = self.program.data_labels[lookup]
            return
        self.data_index[key] = 0

    def op_sort(self, instruction: Instr) -> None:
        name = instruction.name.lower()
        values = [to_index(self.eval(value), "SORT") for value in instruction.values]
        start = values[0]
        end = values[1]
        column = values[2] if len(values) > 2 else None
        array = self.array_scope.arrays.get(name)
        if array is None:
            array = self.get_array(name, 2 if column is not None else 1)
        dims = array.dims
        if len(dims) == 1:
            limit = dims[0]
            rows = [array.data[index] for index in range(0, limit + 1)]
            low, high = min(start, end), max(start, end)
            low = max(0, min(limit, low))
            high = max(0, min(limit, high))
            span = rows[low : high + 1]
            span.sort(key=_sort_key)
            if start > end:
                span.reverse()
            rows[low : high + 1] = span
            array.data[: len(rows)] = rows
            return
        rows_dim, columns = dims
        low, high = min(start, end), max(start, end)
        low = max(0, min(rows_dim, low))
        high = max(0, min(rows_dim, high))
        key_column = 0 if column is None else max(0, min(columns, column))
        block = [
            [array.data[row * (columns + 1) + col] for col in range(columns + 1)]
            for row in range(low, high + 1)
        ]
        block.sort(key=lambda record: _sort_key(record[key_column]))
        if start > end:
            block.reverse()
        for offset, record in enumerate(block):
            for col in range(columns + 1):
                array.data[(low + offset) * (columns + 1) + col] = record[col]

    # ------------------------------------------------------- random access i/o
    def _random_handle(self, name: str) -> FileHandle:
        handle = self.handles.get(name.lower())
        if not isinstance(handle, FileHandle):
            raise LBRuntimeError(f"file #{name} is not open", code=ERROR_CODES["handle"])
        if not handle.binary:
            raise LBRuntimeError(
                f"#{name} is not open FOR RANDOM or FOR BINARY",
                code=ERROR_CODES["handle"],
            )
        return handle

    def op_field(self, instruction: Instr) -> None:
        handle = self._random_handle(instruction.handle)
        fields: list[tuple[int, str]] = []
        for length, name in instruction.fields:
            fields.append((to_index(self.eval(length), "FIELD length"), name))
        handle.fields = fields
        if not handle.length:
            handle.length = sum(length for length, _ in fields)

    def _record_offset(self, handle: FileHandle, record: int) -> int:
        return (max(1, record) - 1) * handle.length

    def op_get(self, instruction: Instr) -> None:
        self.read_record(instruction, trim=False)

    def op_gettrim(self, instruction: Instr) -> None:
        self.read_record(instruction, trim=True)

    def read_record(self, instruction: Instr, trim: bool) -> None:
        handle = self._random_handle(instruction.handle)
        record = to_index(self.eval(instruction.record), "record number")
        handle.seek(self._record_offset(handle, record))
        data = handle.file.read(handle.length)
        if isinstance(data, str):
            data = data.encode("latin-1")
        offset = 0
        for length, name in handle.fields:
            chunk = data[offset : offset + length].decode("latin-1")
            offset += length
            if name.endswith("$"):
                value: Value = chunk.strip() if trim else chunk
            else:
                text = chunk.strip() if trim else chunk
                value = parse_leading_number(text)
            self.set_var(name, value)

    def op_put(self, instruction: Instr) -> None:
        handle = self._random_handle(instruction.handle)
        record = to_index(self.eval(instruction.record), "record number")
        chunks: list[bytes] = []
        for length, name in handle.fields:
            value = self.get_var(name)
            if name.endswith("$"):
                text = to_str(value)
            else:
                text = fmt_number(to_num(value, "PUT field"))
            encoded = text.encode("latin-1", "replace")[:length]
            chunks.append(encoded + b" " * (length - len(encoded)))
        payload = b"".join(chunks)
        if len(payload) < handle.length:
            payload += b" " * (handle.length - len(payload))
        handle.seek(self._record_offset(handle, record))
        handle.file.write(payload)
        handle.flush()

    def op_seek(self, instruction: Instr) -> None:
        handle = self._random_handle(instruction.handle)
        handle.seek(to_index(self.eval(instruction.record), "SEEK position"))

    # ------------------------------------------------------------------ files
    def op_kill(self, instruction: Instr) -> None:
        path = self.resolve_path(to_str(self.eval(instruction.spec)))
        try:
            os.remove(path)
        except OSError as error:
            raise LBRuntimeError(_os_error(error), code=_os_code(error)) from None

    def op_mkdir(self, instruction: Instr) -> None:
        path = self.resolve_path(to_str(self.eval(instruction.spec)))
        try:
            os.mkdir(path)
        except OSError as error:
            raise LBRuntimeError(_os_error(error), code=_os_code(error)) from None

    def op_rmdir(self, instruction: Instr) -> None:
        path = self.resolve_path(to_str(self.eval(instruction.spec)))
        try:
            os.rmdir(path)
        except OSError as error:
            raise LBRuntimeError(_os_error(error), code=_os_code(error)) from None

    def op_name(self, instruction: Instr) -> None:
        old = self.resolve_path(to_str(self.eval(instruction.old)))
        new = self.resolve_path(to_str(self.eval(instruction.new)))
        try:
            os.replace(old, new)
        except OSError as error:
            raise LBRuntimeError(_os_error(error), code=_os_code(error)) from None

    def op_files(self, instruction: Instr) -> None:
        spec = self.resolve_path(to_str(self.eval(instruction.spec)))
        pattern = "*" if instruction.pattern is None else to_str(
            self.eval(instruction.pattern)
        )
        name = instruction.name.lower()
        directory = spec or "."
        path = os.path.join(directory, pattern) if pattern else os.path.join(directory, "*")
        entries = sorted(glob.glob(path))
        found = [entry for entry in entries if os.path.isfile(entry)]
        folders = [entry for entry in entries if os.path.isdir(entry)]
        rows = len(found) + len(folders)
        array = self.replace_array(name, [max(1, rows), 4])
        array.set([0, 0], float(len(found)))
        array.set([0, 1], float(len(folders)))
        drive, tail = os.path.splitdrive(os.path.abspath(directory))
        array.set([0, 2], drive + os.sep)
        array.set([0, 3], tail or os.sep)
        row = 1
        for entry in found:
            try:
                stat = os.stat(entry)
            except OSError:
                continue
            array.set([row, 0], os.path.basename(entry))
            array.set([row, 1], float(stat.st_size))
            array.set(
                [row, 2], time.strftime("%m-%d-%y %H:%M", time.localtime(stat.st_mtime))
            )
            row += 1
        for entry in folders:
            array.set([row, 0], entry)
            array.set([row, 1], os.path.basename(entry))
            row += 1

    def op_run(self, instruction: Instr) -> None:
        command = to_str(self.eval(instruction.spec))
        if getattr(instruction, "mode", None) is not None:
            self.eval(instruction.mode)
        self.io.run_program(command)

    # ---------------------------------------------------------------- dialogs
    def op_filedialog(self, instruction: Instr) -> None:
        title = to_str(self.eval(instruction.title))
        template = to_str(self.eval(instruction.template))
        self.store(instruction.var, self.io.file_dialog(title, template))

    def op_colordialog(self, instruction: Instr) -> None:
        start = to_str(self.eval(instruction.start))
        self.store(instruction.var, self.io.color_dialog(start))

    def op_fontdialog(self, instruction: Instr) -> None:
        start = to_str(self.eval(instruction.start))
        self.store(instruction.var, self.io.font_dialog(start))

    def store(self, target: tuple[str, list[Expr] | None], value: Value) -> None:
        name, indices = target
        if indices:
            array = self.get_array(name, len(indices))
            array.set(
                [to_index(self.eval(index), "subscript") for index in indices],
                coerce_for(name, value),
            )
            return
        self.set_var(name, value)

    # -------------------------------------------------------- sounds & joystick
    def op_playwave(self, instruction: Instr) -> None:
        mode = ""
        if getattr(instruction, "mode", None) is not None:
            mode = to_str(self.eval(instruction.mode)).strip().lower()
        if mode not in ("", "sync", "synch", "async", "asynch", "loop"):
            raise LBRuntimeError(
                f"{mode!r} is not a PLAYWAVE mode; use SYNC, ASYNC or LOOP"
            )
        self.io.play_wave(to_str(self.eval(instruction.spec)), mode)

    def op_playmidi(self, instruction: Instr) -> None:
        length = self.io.play_midi(to_str(self.eval(instruction.spec)))
        target = getattr(instruction, "length", None)
        if target is not None:
            name, indices = target
            self.store((name, indices), float(length))

    def op_stopmidi(self, instruction: Instr) -> None:
        self.io.stop_midi()

    def op_readjoystick(self, instruction: Instr) -> None:
        port = to_index(self.eval(instruction.expr), "READJOYSTICK")
        state = self.io.joystick(port)
        for key, value in state.items():
            self.globals_scope.vars[f"joy{port}{key}"] = float(value)

    # ------------------------------------------------ unavailable on this host
    # --------------------------------------------------------- Windows API
    def get_struct(self, name: str) -> "winapi.WinStruct":
        struct = self.structs.get(name.lower())
        if struct is None:
            raise LBRuntimeError(f"{name.upper()} is not a STRUCT")
        return struct

    def op_struct(self, instruction: Instr) -> None:
        struct = winapi.WinStruct(instruction.name, instruction.fields)
        previous = self.structs.get(instruction.name)
        if previous is not None:
            previous.close()
        self.structs[instruction.name] = struct

    def op_struct_assign(self, instruction: Instr) -> None:
        struct = self.get_struct(instruction.struct)
        struct.set(instruction.field, self.eval(instruction.expr))

    def op_callback(self, instruction: Instr) -> None:
        routine = self.program.routines.get(instruction.routine)
        if routine is None:
            raise LBRuntimeError(
                f"CALLBACK needs the SUB or FUNCTION {instruction.routine}"
            )
        pointer = winapi.make_callback(
            self, instruction.routine, instruction.types, instruction.result_type
        )
        self.callbacks.append(pointer)
        self.set_var(instruction.address, float(pointer.address))

    def call_callback(self, routine: str, args: list[object], return_type: str) -> int:
        definition = self.program.routines.get(routine.lower())
        if definition is None:
            raise LBRuntimeError(f"CALLBACK routine {routine} is not defined")
        values = [self.callback_value(value) for value in args]
        saved_pc = self.pc
        saved_depth = self.call_depth
        with self.callback_lock:
            try:
                if definition.is_function:
                    result = self.call_function(definition, values)
                else:
                    self.call_sub(definition, values)
                    result = 0.0
            finally:
                self.pc = saved_pc
                self.call_depth = saved_depth
        if return_type in ("void", "none"):
            return 0
        return int(float(result))

    @staticmethod
    def callback_value(value: object) -> Value:
        if value is None:
            return 0.0
        if isinstance(value, bytes):
            return value.decode("latin-1", "replace")
        if isinstance(value, str):
            return value
        return float(value)  # type: ignore[arg-type]

    def dll_handle(self, token: object) -> DllHandle:
        base, _ = self.resolve_device(token if token is not None else "")
        handle = self.handles.get(base)
        if isinstance(handle, DllHandle):
            return handle
        if handle is not None:
            raise LBRuntimeError(f"#{base} is not a DLL")
        if base in winapi.DEFAULT_DLLS:
            library = self.dlls.get(base)
            if library is None:
                try:
                    library = winapi.open_library(base)
                except LBRuntimeError:
                    raise LBRuntimeError(
                        f"the Windows API handle #{base} needs Liberty BASIC for Windows"
                    ) from None
                self.dlls[base] = library
            return DllHandle(library)
        raise LBRuntimeError(f"DLL #{base} is not open", code=ERROR_CODES["handle"])

    def typed_arguments(self, spec: list[tuple[Expr, str]]) -> list[object]:
        arguments = []
        for expression, type_name in spec:
            target = expression.name if isinstance(expression, VarRef) else None
            arguments.append(
                winapi.TypedArgument(type_name, self.eval(expression), target)
            )
        return arguments

    def op_calldll(self, instruction: Instr) -> None:
        library = self.dll_handle(instruction.handle).library
        name = to_str(self.eval(instruction.name))
        arguments = self.typed_arguments(instruction.args)
        result_name, _, result_type = instruction.result
        value = winapi.call_function(library, name, arguments, result_type)
        self.store_result(result_name, value, arguments)

    def op_callfn(self, instruction: Instr) -> None:
        address = int(to_num(self.eval(instruction.address), "CALLFN"))
        arguments = self.typed_arguments(instruction.args)
        result_name, _, result_type = instruction.result
        value = winapi.call_address(address, arguments, result_type)
        self.store_result(result_name, value, arguments)

    def store_result(
        self, name: str, value: object, arguments: list[object]
    ) -> None:
        for argument in arguments:
            text = argument.written_text()  # type: ignore[attr-defined]
            if text is not None and argument.write_back:  # type: ignore[attr-defined]
                self.set_var(argument.write_back, text)  # type: ignore[attr-defined]
        self.set_var(name, value)  # type: ignore[arg-type]

    def op_out(self, instruction: Instr) -> None:
        port = to_index(self.eval(instruction.port), "OUT port")
        value = to_index(self.eval(instruction.value), "OUT byte")
        winapi.port_out(port, value)

    # ----------------------------------------------------------- misc builtins
    def op_notice(self, instruction: Instr) -> None:
        self.io.notice("".join(self._format_value(item) for item in instruction.items))

    def op_confirm(self, instruction: Instr) -> None:
        answer = self.io.confirm(to_str(self.eval(instruction.expr)))
        target = getattr(instruction, "confirm_target", None)
        if target is not None:
            if target[0].endswith("$"):
                self.store(target, "yes" if answer else "no")
            else:
                self.store(target, 1.0 if answer else 0.0)

    def op_prompt(self, instruction: Instr) -> None:
        answer = self.io.prompt(to_str(self.eval(instruction.expr)))
        self.set_var(instruction.name, answer)

    def op_randomize(self, instruction: Instr) -> None:
        seed = None
        if instruction.expr is not None:
            seed = int(to_num(self.eval(instruction.expr), "RANDOMIZE"))
        self.random.seed(seed)

    # ------------------------------------------------------------- file access
    def file_eof(self, handle_value: object) -> bool:
        handle = self._file_for(handle_value, "EOF")
        if isinstance(handle, SerialHandle):
            return bool(self.serial_guard(handle.eof))
        return handle.eof()

    def file_read_chars(self, count: int, handle_value: object) -> str:
        handle = self._file_for(handle_value, "INPUT$")
        if isinstance(handle, SerialHandle):
            text = self.serial_guard(handle.read_chars, max(0, count))
            return text if isinstance(text, str) else ""
        return "".join(handle.read_char() for _ in range(max(0, count)))

    def file_tx_count(self, handle_value: object) -> float:
        handle = self._file_for(handle_value, "TXCOUNT")
        if isinstance(handle, SerialHandle):
            return float(self.serial_guard(handle.txcount) or 0.0)
        return 0.0

    def file_length(self, handle_value: object) -> float:
        handle = self._file_for(handle_value, "LOF")
        if isinstance(handle, SerialHandle):
            return float(self.serial_guard(handle.size) or 0.0)
        return float(handle.size())

    def file_position(self, handle_value: object) -> float:
        return float(self._file_for(handle_value, "LOC").tell())

    def _file_for(self, handle_value: object, what: str) -> FileHandle:
        if not isinstance(handle_value, HandleToken):
            raise LBRuntimeError(f"{what}() needs a file handle such as #f")
        handle = self.resolve_handle(handle_value)
        if not isinstance(handle, FileHandle):
            raise LBRuntimeError(
                f"{what}() needs a file handle", code=ERROR_CODES["handle"]
            )
        return handle

    def file_read_until(self, handle_value: object, delimiter: str) -> str:
        handle = self._file_for(handle_value, "INPUTTO$")
        buffer = ""
        while True:
            char = handle.read_char()
            if not char:
                break
            buffer += char
            if delimiter and buffer.endswith(delimiter):
                return buffer[: -len(delimiter)]
        return buffer

    def evaluate_code(self, code: str, numeric: bool = True) -> Value:
        from .lexer import EOF, NEWLINE, tokenize
        from .parser import Cursor, Parser

        tokens = [
            token for token in tokenize(code) if token.kind not in (NEWLINE, EOF)
        ]
        if not tokens:
            return 0.0 if numeric else ""
        parser = Parser("")
        return self.eval(parser._expression(Cursor(tokens)))

    def read_chars(self, count: int) -> str:
        return self.io.read_chars(count)

    def elapsed_ms(self) -> float:
        return (time.monotonic() - self.started) * 1000.0


def _as_int(value: Value, what: str) -> int:
    return int(to_num(value, what))


def _bitwise(op: str, left: int, right: int) -> int:
    if op == "and":
        return left & right
    if op == "or":
        return left | right
    return left ^ right


def _sort_key(value: Value) -> tuple[int, object]:
    if isinstance(value, str):
        return (1, value)
    return (0, float(value))


def _handler_or_none(handler: object) -> str | None:
    if handler is None:
        return None
    text = to_str(handler).strip()  # type: ignore[arg-type]
    return text or None


def host_path(text: str) -> str:
    """A path written the Windows way, which is how Liberty BASIC writes one.

    ``bmp\\button.bmp`` names a folder called bmp on every host, so a program
    written for Liberty BASIC for Windows opens the same files here.  A name that
    really does contain a backslash still wins, because it is tried first.
    """
    if os.sep == "\\" or "\\" not in text:
        return text
    if os.path.exists(text):
        return text
    return text.replace("\\", os.sep)


def _os_error(error: OSError) -> str:
    name = getattr(error, "strerror", None) or str(error)
    return f"OS Error: {name}"


def _os_code(error: OSError) -> int:
    import errno

    if error.errno == errno.ENOENT:
        return 53
    if error.errno == errno.EEXIST:
        return 58
    return 55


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
    program_dir: str | None = None,
) -> Program:
    from .parser import parse

    program = parse(source)
    Interpreter(program, io, stop_event, max_steps, program_dir).run()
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
    "WindowHandle",
    "run_source",
]
