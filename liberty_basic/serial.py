"""Serial ports: ``OPEN "COMn:..." FOR RANDOM``.

Liberty BASIC drives the modem with its own ``COMn:`` device, reading with
``INPUT$()``/``LOF()``, writing with ``PRINT #h`` and reporting faults through
``ONCOMERROR``.  The specification is parsed here, and the port itself is opened
with the Windows communications API; on a host without that API - or without the
port - opening raises :class:`SerialError` so ``ONCOMERROR`` can take over, which
is exactly the behaviour Liberty BASIC documents.
"""

from __future__ import annotations

import re
import sys

from .errors import LBRuntimeError

BAUD_RATES = (
    75,
    110,
    150,
    300,
    600,
    1200,
    1800,
    2400,
    4800,
    9600,
    19200,
    38400,
    57600,
    115200,
)

PARITY_CODES = {"n": 0, "o": 1, "e": 2, "m": 3, "s": 4}

STOP_BITS = {"1": 1, "2": 2}


class SerialError(Exception):
    """A serial port could not be opened, written or read."""

    def __init__(self, message: str, port: int = 0, code: int = 0):
        super().__init__(message)
        self.message = message
        self.port = port
        self.code = code


class SerialSpec:
    """The parsed form of ``"COM2:9600,n,8,1,ds0"``."""

    def __init__(
        self,
        port: int,
        baud: int = 2400,
        parity: int = 0,
        data: int = 8,
        stop: int = 0,
        buffer: int = 0,
        cts_timeout: int = 1000,
        dsr_timeout: int = 1000,
        parity_check: bool = False,
        ignore_rts: bool = False,
        options: list[str] | None = None,
    ):
        self.port = port
        self.baud = baud
        self.parity = parity
        self.data = data
        self.stop = stop
        self.buffer = buffer
        self.cts_timeout = cts_timeout
        self.dsr_timeout = dsr_timeout
        self.parity_check = parity_check
        self.ignore_rts = ignore_rts
        self.options = options or []


SERIAL_PATTERN = re.compile(r"^com\s*\d+\s*:", re.IGNORECASE)


def is_serial_spec(spec: str) -> bool:
    """True for ``"COM2:9600,n,8,1"`` and anything else Liberty BASIC calls COM."""
    return bool(SERIAL_PATTERN.match(spec.strip()))


def parse_spec(spec: str) -> SerialSpec:
    """Parse ``COMn:baud,parity,data,stop{,options}``."""
    text = spec.strip()
    lowered = text.lower()
    if not lowered.startswith("com"):
        raise LBRuntimeError(f"{spec!r} is not a communications port")
    head, _, tail = lowered.partition(":")
    number = head[3:]
    if not number.isdigit():
        raise LBRuntimeError(f"{spec!r} does not name a port number")
    parts = [part.strip() for part in tail.split(",")] if tail else []
    parts = [part for part in parts if part]
    settings = SerialSpec(port=int(number))
    if parts and parts[0].isdigit():
        baud = int(parts[0])
        if baud not in BAUD_RATES:
            raise LBRuntimeError(
                f"{baud} is not a baud rate Liberty BASIC supports: "
                + ", ".join(str(rate) for rate in BAUD_RATES)
            )
        settings.baud = baud
    if len(parts) > 1 and parts[1]:
        code = PARITY_CODES.get(parts[1][0])
        if code is None:
            raise LBRuntimeError(f"{parts[1]!r} is not a parity setting (use N, E, O, M or S)")
        settings.parity = code
    if len(parts) > 2 and parts[2]:
        if not parts[2].isdigit() or not 5 <= int(parts[2]) <= 8:
            raise LBRuntimeError(f"{parts[2]!r} is not a data bit count (use 5 to 8)")
        settings.data = int(parts[2])
    if len(parts) > 3 and parts[3]:
        if parts[3] not in STOP_BITS:
            raise LBRuntimeError(f"{parts[3]!r} is not a stop bit count (use 1 or 2)")
        settings.stop = STOP_BITS[parts[3]]
    for option in parts[4:]:
        if option.startswith("cs"):
            settings.cts_timeout = _option_number(option[2:], 1000)
        elif option.startswith("ds"):
            settings.dsr_timeout = _option_number(option[2:], 0)
        elif option == "pe":
            settings.parity_check = True
        elif option == "rs":
            settings.ignore_rts = True
        else:
            raise LBRuntimeError(f"{option!r} is not a communications option (CSn, DSn, PE, RS)")
        settings.options.append(option)
    return settings


def _option_number(text: str, default: int) -> int:
    if not text:
        return default
    if not text.lstrip("-").isdigit():
        raise LBRuntimeError(f"{text!r} is not a number of milliseconds")
    return max(0, int(text))


class SerialPort:
    """Base class: every backend supplies these operations."""

    def read(self, count: int) -> str:
        raise NotImplementedError

    def read_line(self) -> str:
        raise NotImplementedError

    def write(self, text: str) -> None:
        raise NotImplementedError

    def available(self) -> int:
        raise NotImplementedError

    def tx_count(self) -> int:
        return 0

    def close(self) -> None:
        raise NotImplementedError


class MemorySerial(SerialPort):
    """A loopback port: what the program writes it can read back.

    Used when no real port exists, and by the tests, so a program that talks to
    a modem still runs to completion instead of failing on every platform.
    """

    def __init__(self, spec: SerialSpec):
        self.spec = spec
        self.pending = ""
        self.written: list[str] = []
        self.closed = False
        self.tx_queue = 0

    def read(self, count: int) -> str:
        text = self.pending[: max(0, count)]
        self.pending = self.pending[len(text) :]
        return text

    def read_line(self) -> str:
        if "\n" in self.pending:
            line, _, rest = self.pending.partition("\n")
            self.pending = rest
            return line.rstrip("\r")
        line, self.pending = self.pending, ""
        return line

    def write(self, text: str) -> None:
        self.written.append(text)

    def available(self) -> int:
        return len(self.pending)

    def close(self) -> None:
        self.closed = True


class WindowsSerial(SerialPort):
    """A real port, driven through the Windows communications API."""

    GENERIC_READ = 0x80000000
    GENERIC_WRITE = 0x40000000
    OPEN_EXISTING = 3
    PURGE_TXCLEAR = 0x0004
    PURGE_RXCLEAR = 0x0008

    def __init__(self, spec: SerialSpec):
        import ctypes

        self.spec = spec
        self.ctypes = ctypes
        self.kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
        self.dcb_type = _dcb_type(ctypes)
        device = f"\\\\.\\COM{spec.port}"
        handle = self.kernel32.CreateFileA(
            device.encode("latin-1"),
            self.GENERIC_READ | self.GENERIC_WRITE,
            0,
            None,
            self.OPEN_EXISTING,
            0,
            None,
        )
        if handle == -1 or handle == 0xFFFFFFFFFFFFFFFF:
            code = ctypes.get_last_error()
            raise SerialError(
                f"cannot open COM{spec.port}", spec.port, int(code or 0)
            )
        self.handle = handle
        try:
            buffer = spec.buffer or 4096
            self.kernel32.SetupComm(handle, buffer, buffer)
            self._configure()
            self._timeouts()
            self.kernel32.PurgeComm(handle, self.PURGE_TXCLEAR | self.PURGE_RXCLEAR)
        except SerialError:
            self.close()
            raise
        except OSError as error:  # pragma: no cover - depends on Windows
            self.close()
            raise SerialError(str(error), spec.port, 0) from None
        self._errors = self.ctypes.c_ulong()
        self._status = _comstat_type(ctypes)()

    def _configure(self) -> None:
        ctypes = self.ctypes
        dcb = self.dcb_type()
        dcb.DCBlength = ctypes.sizeof(dcb)
        if not self.kernel32.GetCommState(self.handle, ctypes.byref(dcb)):
            raise SerialError(
                f"cannot read the settings of COM{self.spec.port}",
                self.spec.port,
                int(ctypes.get_last_error() or 0),
            )
        dcb.BaudRate = self.spec.baud
        dcb.ByteSize = self.spec.data
        dcb.Parity = self.spec.parity
        dcb.StopBits = 0 if self.spec.stop == 1 else 2
        dcb.fBinary = 1
        dcb.fParity = 1 if self.spec.parity_check else 0
        dcb.fOutxCtsFlow = 0
        dcb.fOutxDsrFlow = 0
        dcb.fDtrControl = 0
        dcb.fDsrSensitivity = 0
        dcb.fOutX = 0
        dcb.fInX = 0
        dcb.fRtsControl = 1 if self.spec.ignore_rts else 2
        dcb.fAbortOnError = 0
        if not self.kernel32.SetCommState(self.handle, ctypes.byref(dcb)):
            raise SerialError(
                f"cannot set up COM{self.spec.port}",
                self.spec.port,
                int(ctypes.get_last_error() or 0),
            )

    def _timeouts(self) -> None:
        ctypes = self.ctypes
        timeouts = _timeouts_type(ctypes)()
        timeouts.ReadIntervalTimeout = 0xFFFFFFFF
        timeouts.ReadTotalTimeoutMultiplier = 0
        timeouts.ReadTotalTimeoutConstant = max(0, self.spec.dsr_timeout)
        timeouts.WriteTotalTimeoutMultiplier = 0
        timeouts.WriteTotalTimeoutConstant = max(0, self.spec.cts_timeout)
        if not self.kernel32.SetCommTimeouts(self.handle, ctypes.byref(timeouts)):
            raise SerialError(
                f"cannot set the timeouts of COM{self.spec.port}",
                self.spec.port,
                int(ctypes.get_last_error() or 0),
            )

    def read(self, count: int) -> str:
        if count <= 0:
            return ""
        ctypes = self.ctypes
        buffer = ctypes.create_string_buffer(count)
        read = ctypes.c_ulong()
        if not self.kernel32.ReadFile(
            self.handle, buffer, count, ctypes.byref(read), None
        ):
            raise SerialError(
                f"cannot read from COM{self.spec.port}",
                self.spec.port,
                int(ctypes.get_last_error() or 0),
            )
        return buffer.raw[: read.value].decode("latin-1", "replace")

    def read_line(self) -> str:
        text = ""
        while True:
            chunk = self.read(1)
            if not chunk:
                return text
            if chunk == "\n":
                return text.rstrip("\r")
            text += chunk

    def write(self, text: str) -> None:
        ctypes = self.ctypes
        data = text.encode("latin-1", "replace")
        written = ctypes.c_ulong()
        if not self.kernel32.WriteFile(
            self.handle, data, len(data), ctypes.byref(written), None
        ):
            raise SerialError(
                f"cannot write to COM{self.spec.port}",
                self.spec.port,
                int(ctypes.get_last_error() or 0),
            )

    def available(self) -> int:
        ctypes = self.ctypes
        if not self.kernel32.ClearCommError(
            self.handle, ctypes.byref(self._errors), ctypes.byref(self._status)
        ):
            return 0
        return int(self._status.cbInQue)

    def tx_count(self) -> int:
        ctypes = self.ctypes
        if not self.kernel32.ClearCommError(
            self.handle, ctypes.byref(self._errors), ctypes.byref(self._status)
        ):
            return 0
        return int(self._status.cbOutQue)

    def close(self) -> None:
        try:
            self.kernel32.CloseHandle(self.handle)
        except Exception:  # pragma: no cover - best effort
            pass


def _dcb_type(ctypes):
    from ctypes import POINTER, WORD, Structure, c_char, c_ulong

    class DCB(Structure):
        _fields_ = [
            ("DCBlength", c_ulong),
            ("BaudRate", c_ulong),
            ("fBinary", c_ulong, 1),
            ("fParity", c_ulong, 1),
            ("fOutxCtsFlow", c_ulong, 1),
            ("fOutxDsrFlow", c_ulong, 1),
            ("fDtrControl", c_ulong, 2),
            ("fDsrSensitivity", c_ulong, 1),
            ("fTXContinueOnXoff", c_ulong, 1),
            ("fOutX", c_ulong, 1),
            ("fInX", c_ulong, 1),
            ("fErrorChar", c_ulong, 1),
            ("fNull", c_ulong, 1),
            ("fRtsControl", c_ulong, 2),
            ("fAbortOnError", c_ulong, 1),
            ("fDummy2", c_ulong, 17),
            ("wReserved", WORD),
            ("XonLim", WORD),
            ("XoffLim", WORD),
            ("ByteSize", ctypes.c_ubyte),
            ("Parity", ctypes.c_ubyte),
            ("StopBits", ctypes.c_ubyte),
            ("XonChar", c_char),
            ("XoffChar", c_char),
            ("ErrorChar", c_char),
            ("EofChar", c_char),
            ("EvtChar", c_char),
            ("wReserved1", WORD),
        ]

    DCB._pointer_type = POINTER(DCB)  # type: ignore[attr-defined]
    return DCB


def _timeouts_type(ctypes):
    from ctypes import Structure, c_ulong

    class COMMTIMEOUTS(Structure):
        _fields_ = [
            ("ReadIntervalTimeout", c_ulong),
            ("ReadTotalTimeoutMultiplier", c_ulong),
            ("ReadTotalTimeoutConstant", c_ulong),
            ("WriteTotalTimeoutMultiplier", c_ulong),
            ("WriteTotalTimeoutConstant", c_ulong),
        ]

    return COMMTIMEOUTS


def _comstat_type(ctypes):
    from ctypes import Structure, c_ulong

    class COMSTAT(Structure):
        _fields_ = [
            ("flags", c_ulong),
            ("cbInQue", c_ulong),
            ("cbOutQue", c_ulong),
        ]

    return COMSTAT


def open_serial(spec: str, buffer: int = 0) -> SerialPort:
    """Open ``COMn:``, raising :class:`SerialError` when the port is unavailable."""
    settings = parse_spec(spec)
    settings.buffer = max(0, int(buffer))
    if sys.platform.startswith("win"):
        return WindowsSerial(settings)
    raise SerialError(
        "serial communications need Liberty BASIC for Windows", settings.port, 0
    )


__all__ = [
    "BAUD_RATES",
    "SERIAL_PATTERN",
    "is_serial_spec",
    "MemorySerial",
    "SerialError",
    "SerialPort",
    "SerialSpec",
    "WindowsSerial",
    "open_serial",
    "parse_spec",
]
