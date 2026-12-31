"""The Windows API bridge Liberty BASIC programs use through CALLDLL.

Liberty BASIC reaches the Windows API with ``OPEN "user32" FOR DLL AS #u``,
``STRUCT``, ``CALLBACK``, ``CALLDLL``, ``HWND()`` and ``WINSTRING()``.  This
module holds the machinery behind those statements: native libraries loaded with
:mod:`ctypes`, the typed structures the language builds, typed arguments for the
calls, and the callback trampolines.

Everything that is pure Python - structures, argument marshalling, strings read
back out of memory - works on every platform, so the language can be exercised
(and tested) anywhere.  Calls into a real Windows DLL obviously need Windows, and
the port I/O helpers need the ``ntport`` driver Liberty BASIC ships.
"""

from __future__ import annotations

import ctypes
import ctypes.util
import os
import sys
import threading

from .errors import LBRuntimeError

SIZE_T = ctypes.sizeof(ctypes.c_void_p)

TYPE_CTYPES: dict[str, object] = {
    "long": ctypes.c_int32,
    "ulong": ctypes.c_uint32,
    "dword": ctypes.c_uint32,
    "short": ctypes.c_int16,
    "ushort": ctypes.c_uint16,
    "word": ctypes.c_uint16,
    "byte": ctypes.c_ubyte,
    "boolean": ctypes.c_int32,
    "double": ctypes.c_double,
    "ptr": ctypes.c_void_p,
    "struct": ctypes.c_void_p,
    "handle": ctypes.c_void_p,
    "hword": ctypes.c_void_p,
    "void": None,
    "none": None,
}

STRING_TYPES = ("ptr", "struct", "handle", "hword")

DEFAULT_DLLS = {
    "user32": "user32.dll",
    "kernel32": "kernel32.dll",
    "gdi32": "gdi32.dll",
    "winmm": "winmm.dll",
    "shell32": "shell32.dll",
    "comdlg32": "comdlg32.dll",
    "comctl32": "comctl32.dll",
}

PORT_LIBRARIES = ("ntport", "inpout32", "inpoutx64", "hwinterface")


def is_windows() -> bool:
    return sys.platform.startswith("win")


def type_size(name: str) -> int:
    ctype = TYPE_CTYPES.get(name)
    if ctype is None:
        raise LBRuntimeError(f"{name.upper()} has no size")
    return ctypes.sizeof(ctype)  # type: ignore[arg-type]


def split_array_type(name: str) -> tuple[str, int]:
    """Split a STRUCT field type such as ``char[128]`` into its name and size."""
    text = name.strip()
    if text.endswith("]") and "[" in text:
        base, _, count = text[:-1].partition("[")
        digits = count.strip()
        if digits.isdigit() and int(digits) > 0:
            return base.strip().lower(), int(digits)
    return text.lower(), 0


def check_type(name: str, allow_void: bool = True) -> str:
    key = name.strip().lower()
    if key not in TYPE_CTYPES:
        known = ", ".join(sorted(TYPE_CTYPES))
        raise LBRuntimeError(f"{name!r} is not a CALLDLL type; use one of {known}")
    if not allow_void and key in ("void", "none"):
        raise LBRuntimeError(f"{name.upper()} is only a return type")
    return key


class NativeLibrary:
    """One loaded DLL (or shared object) that CALLDLL can call into."""

    def __init__(self, spec: str):
        self.spec = spec
        self.path = resolve_library(spec)
        self.library = self._load()

    def _load(self):
        candidates = [self.path]
        stem = self.path[:-4] if self.path.lower().endswith(".dll") else self.path
        if not is_windows():
            base = stem if stem.startswith("lib") else f"lib{stem}"
            candidates += [f"{base}.so.6", f"{base}.so", stem]
        failure: OSError | None = None
        for candidate in candidates:
            try:
                return ctypes.CDLL(candidate)
            except OSError as error:
                failure = error
        raise LBRuntimeError(f"cannot open the DLL {self.spec!r}: {failure}") from None

    def function(self, name: str):
        try:
            return getattr(self.library, name)
        except AttributeError:
            raise LBRuntimeError(f"{self.spec!r} has no function called {name!r}") from None

    def close(self) -> None:
        self.library = None


def resolve_library(spec: str) -> str:
    text = spec.strip()
    if not text:
        raise LBRuntimeError("OPEN ... FOR DLL needs a library name")
    lowered = text.lower()
    if lowered in DEFAULT_DLLS:
        return DEFAULT_DLLS[lowered]
    if not is_windows():
        found = ctypes.util.find_library(text) or ctypes.util.find_library(
            text.replace(".dll", "")
        )
        if found:
            return found
    return text


SHIMMED_LIBRARIES = ("user32", "comctl32", "shell32", "ole32", "kernel32")

WINDOW_LIBRARIES = SHIMMED_LIBRARIES


def library_stem(spec: str) -> str:
    text = spec.strip().lower()
    if text in DEFAULT_DLLS:
        text = DEFAULT_DLLS[text].lower()
    if text.endswith(".dll"):
        text = text[:-4]
    return text


def widget_handlers() -> dict[str, object]:
    """The CALLDLL handlers that act on this port's wx windows, when it has any."""
    if is_windows() or not display_available():
        return {}
    try:
        from . import winui
    except Exception:  # pragma: no cover - wx is not installed here
        return {}
    if not winui.available():  # pragma: no cover - depends on the machine
        return {}
    return winui.HANDLERS


def available_functions() -> set[str]:
    """Every CALLDLL name this port answers, whatever the host can do."""
    from . import win32api

    names = set(win32api.HANDLERS)
    names.update(widget_handlers())
    return names


def call_windows_api(
    library: str, function: str, values: list[tuple[str, object]]
) -> float:
    """Answer one CALLDLL of a window library.

    The calls that act on a window of this port are carried out by
    :mod:`liberty_basic.winui` while it has a display; the rest are arithmetic
    answers from :mod:`liberty_basic.win32api` and work on every host.
    """
    from . import win32api

    key = function.lower()
    handler = widget_handlers().get(key) or win32api.HANDLERS.get(key)
    if handler is None:
        raise LBRuntimeError(f"{library!r} has no function called {function!r}")
    return float(handler(values))  # type: ignore[operator]


class WindowsShim:
    """The Windows API calls of the libraries a form program reaches for.

    A Liberty BASIC program adjusts its own windows with CALLDLL.  On this port
    those windows are wx objects, so the calls a program makes about them are
    carried out by :mod:`liberty_basic.winui`; the calls that need no window are
    answered by :mod:`liberty_basic.win32api` with or without a display.
    """

    shim = True

    def __init__(self, name: str):
        self.name = name
        self.spec = name

    def function(self, name: str) -> object:
        if name.lower() not in available_functions():
            raise LBRuntimeError(f"{self.name!r} has no function called {name!r}")
        return name

    def call(
        self,
        function_name: str,
        arguments: list["TypedArgument"],
        return_type: str,
    ) -> float:
        values = [(argument.type, argument.value) for argument in arguments]
        return call_windows_api(self.name, function_name, values)

    def close(self) -> None:
        pass


def display_available() -> bool:
    return bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def window_shim(spec: str) -> WindowsShim | None:
    """The stand-in for a Windows library this port answers itself."""
    name = library_stem(spec)
    if name not in SHIMMED_LIBRARIES:
        return None
    if is_windows():
        return None
    return WindowsShim(name)


def open_library(spec: str) -> object:
    """Load *spec*, falling back to the wx windows it stands for."""
    try:
        return NativeLibrary(spec)
    except LBRuntimeError:
        shim = window_shim(spec)
        if shim is not None:
            return shim
        raise


class WinStruct:
    """A STRUCT instance: one ctypes structure with the fields the program named."""

    def __init__(self, name: str, fields: list[tuple[str, str]]):
        self.name = name.lower()
        self.fields: list[tuple[str, str]] = []
        self.types: dict[str, str] = {}
        self.counts: dict[str, int] = {}
        self.owners: dict[str, ctypes.Array] = {}
        layout = []
        for field, type_name in fields:
            key = field.strip()
            base, count = split_array_type(type_name)
            if base == "char":
                if not count:
                    raise LBRuntimeError(
                        f"CHAR field {key} needs a size, as in {key} as char[128]"
                    )
                kind = "char"
                element: object = ctypes.c_char
            else:
                kind = check_type(base, allow_void=False)
                element = TYPE_CTYPES[kind]
            self.fields.append((key, kind))
            self.types[key.lower()] = kind
            self.counts[key.lower()] = count
            layout.append((key, element * count if count else element))
        label = "LBStruct_" + "".join(ch if ch.isalnum() else "_" for ch in self.name)
        self.structure = type(label, (ctypes.Structure,), {"_fields_": layout})
        self.instance = self.structure()
        self.size = ctypes.sizeof(self.structure)

    @property
    def address(self) -> int:
        return ctypes.addressof(self.instance)

    def _field_name(self, field: str) -> str:
        for name, kind in self.fields:
            if name.lower() == field.lower():
                return name
        raise LBRuntimeError(f"struct {self.name} has no field called {field}")

    def get(self, field: str) -> float:
        name = self._field_name(field)
        value = getattr(self.instance, name)
        if self.counts[name.lower()]:
            return float(self.array_address(name))
        if value is None:
            return 0.0
        return float(value)

    def set(self, field: str, value: object) -> None:
        name = self._field_name(field)
        kind = self.types[name.lower()]
        count = self.counts[name.lower()]
        if count:
            self._set_array(name, kind, count, value)
            return
        if kind == "double":
            setattr(self.instance, name, float(value))  # type: ignore[arg-type]
            return
        if kind in STRING_TYPES:
            if isinstance(value, str):
                self.owners[name.lower()] = ctypes.create_string_buffer(
                    value.encode("latin-1", "replace") + b"\x00"
                )
                setattr(
                    self.instance, name, ctypes.addressof(self.owners[name.lower()])
                )
                return
        setattr(self.instance, name, int(value))  # type: ignore[arg-type]

    def _set_array(self, name: str, kind: str, count: int, value: object) -> None:
        address = self.array_address(name)
        if kind == "char":
            if isinstance(value, str):
                data = value.encode("latin-1", "replace")[: count - 1]
                ctypes.memmove(address, data + b"\x00", len(data) + 1)
            else:
                ctypes.memmove(address, bytes([int(float(value)) & 0xFF]), 1)
            return
        element = TYPE_CTYPES[kind]
        ctypes.memmove(address, bytes(element(int(float(value)))), ctypes.sizeof(element))

    def array_address(self, field: str) -> int:
        name = self._field_name(field)
        offset = getattr(self.structure, name).offset
        return ctypes.addressof(self.instance) + offset

    def store_string(self, field: str, text: str) -> int:
        name = self._field_name(field)
        self.owners[name.lower()] = ctypes.create_string_buffer(
            text.encode("latin-1", "replace") + b"\x00"
        )
        return ctypes.addressof(self.owners[name.lower()])

    def string_at(self, field: str) -> str:
        return read_string(int(self.get(field)))

    def close(self) -> None:
        self.owners.clear()


class StructPointer:
    """``name.struct`` - the whole structure, for LEN() and ``as struct``."""

    __slots__ = ("struct",)

    def __init__(self, struct: WinStruct):
        self.struct = struct

    @property
    def address(self) -> int:
        return self.struct.address

    def __len__(self) -> int:
        return self.struct.size

    def __float__(self) -> float:
        raise LBRuntimeError(
            f"{self.struct.name.upper()} is a STRUCT; use {self.struct.name}.field.struct, "
            f"LEN({self.struct.name}.struct) or WINSTRING()"
        )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"StructPointer({self.struct.name})"


class TypedArgument:
    """One ``value AS type`` pair of a CALLDLL/CALLFN call."""

    __slots__ = ("type", "value", "buffer", "write_back", "struct", "target")

    def __init__(self, type_name: str, value: object, target: str | None = None):
        self.type = type_name
        self.value = value
        self.buffer: ctypes.Array | None = None
        self.write_back: str | None = None
        self.struct: WinStruct | None = None
        self.target = target

    def prepare(self, name: str) -> object:
        """Return the ctypes argument for this value."""
        if self.type in ("void", "none"):
            return None
        if self.type == "struct":
            struct = as_struct(self.value, name)
            self.struct = struct
            return ctypes.c_void_p(struct.address)
        if self.type == "double":
            return float(self.value)  # type: ignore[arg-type]
        if self.type in STRING_TYPES:
            return ctypes.c_void_p(self._string_address(name))
        ctype = TYPE_CTYPES[self.type]
        number = float(self.value)  # type: ignore[arg-type]
        return ctype(int(number))  # type: ignore[operator]

    def _string_address(self, name: str) -> int:
        if isinstance(self.value, CallbackPointer):
            return self.value.address
        text = str(self.value)
        encoded = text.encode("latin-1", "replace")
        if "\x00" in text:
            self.buffer = ctypes.create_string_buffer(encoded, len(encoded) + 1)
            self.write_back = self.target
        else:
            self.buffer = ctypes.create_string_buffer(encoded + b"\x00")
        return ctypes.addressof(self.buffer)

    def written_text(self) -> str | None:
        """The string the call left in a buffer passed by reference."""
        if self.write_back is None or self.buffer is None:
            return None
        return read_string(ctypes.addressof(self.buffer))


class CallbackPointer:
    """The address CALLBACK hands out so the API can call back into the program."""

    __slots__ = ("address", "trampoline")

    def __init__(self, address: int, trampoline: object):
        self.address = address
        self.trampoline = trampoline


def read_string(address: int) -> str:
    if not address:
        return ""
    try:
        raw = ctypes.string_at(int(address))
    except (ctypes.ArgumentError, ValueError, OSError):
        return ""
    return raw.decode("latin-1", "replace")


def as_struct(value: object, name: str) -> WinStruct:
    if isinstance(value, StructPointer):
        return value.struct
    if isinstance(value, WinStruct):
        return value
    raise LBRuntimeError(f"{name or 'the argument'} is not a STRUCT")


def make_callback(
    interpreter: object,
    routine: str,
    arg_types: list[str],
    return_type: str,
) -> CallbackPointer:
    """Build the native trampoline CALLBACK publishes as a number."""
    result_type = check_type(return_type)
    prototypes = []
    for name in arg_types:
        key = check_type(name, allow_void=False)
        if key in ("ptr", "struct", "handle", "hword"):
            prototypes.append(ctypes.c_void_p)
        else:
            prototypes.append(TYPE_CTYPES[key])
    if result_type in ("void", "none"):
        result = None
    elif result_type in ("ptr", "struct", "handle", "hword"):
        result = ctypes.c_void_p
    else:
        result = TYPE_CTYPES[result_type]
    prototype = ctypes.CFUNCTYPE(result, *prototypes)
    lock = threading.Lock()

    def trampoline(*args: object) -> object:
        with lock:
            return interpreter.call_callback(routine, list(args), result_type)

    wrapper = prototype(trampoline)
    return CallbackPointer(ctypes.cast(wrapper, ctypes.c_void_p).value or 0, wrapper)


def argument_ctype(type_name: str):
    kind = check_type(type_name, allow_void=False)
    if kind in STRING_TYPES:
        return ctypes.c_void_p
    return TYPE_CTYPES[kind]


def call_function(
    library: object,
    function_name: str,
    arguments: list[TypedArgument],
    return_type: str,
) -> object:
    """Call ``function_name`` in ``library`` with the typed arguments."""
    if library is None:
        raise LBRuntimeError(f"{function_name} needs a DLL")
    if getattr(library, "shim", False):
        return library.call(function_name, arguments, return_type)
    function = library.function(function_name)
    prepared = [argument.prepare(function_name) for argument in arguments]
    function.argtypes = [argument_ctype(argument.type) for argument in arguments]
    result_kind = check_type(return_type)
    if result_kind in ("void", "none"):
        function.restype = None
        function(*prepared)
        return 0.0
    if result_kind in ("ptr", "struct", "handle", "hword"):
        function.restype = ctypes.c_void_p
    else:
        function.restype = TYPE_CTYPES[result_kind]
    raw = function(*prepared)
    if result_kind == "double":
        return float(raw or 0)
    if result_kind in ("ptr", "struct", "handle", "hword"):
        return float(int(raw or 0))
    return float(int(raw or 0))


def call_address(
    address: int,
    arguments: list[TypedArgument],
    return_type: str,
) -> float:
    """CALLFN: call a function pointer the program was handed."""
    if not address:
        raise LBRuntimeError("CALLFN needs a function address")
    prototypes = []
    for position, argument in enumerate(arguments):
        argument.prepare(f"argument {position + 1}")
        if argument.type == "double":
            prototypes.append(ctypes.c_double)
        elif argument.type in STRING_TYPES:
            prototypes.append(ctypes.c_void_p)
        else:
            prototypes.append(TYPE_CTYPES[argument.type])
    result_kind = check_type(return_type)
    if result_kind in ("void", "none"):
        result = None
    elif result_kind == "double":
        result = ctypes.c_double
    elif result_kind in STRING_TYPES:
        result = ctypes.c_void_p
    else:
        result = TYPE_CTYPES[result_kind]
    prototype = ctypes.CFUNCTYPE(result, *prototypes)
    function = prototype(int(address))
    raw = function(*[argument.prepare("argument") for argument in arguments])
    if raw is None:
        return 0.0
    if result_kind == "double":
        return float(raw)
    return float(int(raw or 0))


_port_library: object | None = None


def port_library():
    """Load the port I/O driver Liberty BASIC ships (``ntport``)."""
    global _port_library
    if _port_library is not None:
        return _port_library
    if not is_windows():
        raise LBRuntimeError(
            "INP() and OUT need the ntport driver that ships with Liberty BASIC "
            "for Windows"
        )
    for name in PORT_LIBRARIES:
        try:
            library = ctypes.WinDLL(name)  # type: ignore[attr-defined]
        except OSError:
            continue
        if hasattr(library, "Inp32") and hasattr(library, "Out32"):
            _port_library = library
            return library
        if hasattr(library, "_inp") and hasattr(library, "_outp"):
            _port_library = library
            return library
    raise LBRuntimeError(
        "INP() and OUT need the ntport driver (ntport.dll) that ships with "
        "Liberty BASIC for Windows"
    )


def port_in(address: int) -> float:
    library = port_library()
    if hasattr(library, "Inp32"):
        return float(library.Inp32(ctypes.c_short(address)) & 0xFF)
    return float(library._inp(ctypes.c_short(address)) & 0xFF)


def port_out(address: int, value: int) -> None:
    library = port_library()
    if hasattr(library, "Out32"):
        library.Out32(ctypes.c_short(address), ctypes.c_short(value & 0xFF))
        return
    library._outp(ctypes.c_short(address), ctypes.c_short(value & 0xFF))


__all__ = [
    "CallbackPointer",
    "DEFAULT_DLLS",
    "NativeLibrary",
    "StructPointer",
    "TYPE_CTYPES",
    "TypedArgument",
    "WinStruct",
    "as_struct",
    "call_address",
    "call_function",
    "check_type",
    "is_windows",
    "make_callback",
    "port_in",
    "port_out",
    "read_string",
    "resolve_library",
]
