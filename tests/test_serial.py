"""Serial ports: ``OPEN "COMn:..." FOR RANDOM`` and ONCOMERROR.

A real COM port only exists on a Windows machine with a modem attached, so the
tests drive the interpreter with an in-memory port: the specification parsing,
the PRINT/INPUT$/LOF/TXCOUNT plumbing and the ONCOMERROR contract are all
exercised here, and the Windows backend is used when the host has one.
"""

from __future__ import annotations

import pytest

from liberty_basic import serial
from liberty_basic.errors import LBRuntimeError
from liberty_basic.parser import parse
from liberty_basic.runtime import Interpreter, ProgramIO


class LoopbackPort(serial.SerialPort):
    """A port that echoes what the program wrote, for tests."""

    def __init__(self, spec: serial.SerialSpec):
        self.spec = spec
        self.pending = "READY\n"
        self.written: list[str] = []
        self.closed = False

    def read(self, count: int) -> str:
        text = self.pending[: max(0, count)]
        self.pending = self.pending[len(text) :]
        return text

    def read_line(self) -> str:
        line, _, rest = self.pending.partition("\n")
        self.pending = rest
        return line

    def write(self, text: str) -> None:
        self.written.append(text)

    def available(self) -> int:
        return len(self.pending)

    def tx_count(self) -> int:
        return sum(len(text) for text in self.written)

    def close(self) -> None:
        self.closed = True


def run(source: str, factory=None) -> tuple[ProgramIO, Interpreter]:
    io = ProgramIO()
    io.read_line = lambda prompt="": ""  # type: ignore[assignment]
    interpreter = Interpreter(parse(source), io)
    if factory is not None:
        interpreter.serial_factory = factory
    interpreter.run()
    return io, interpreter


def loopback(spec: str, buffer: int = 0) -> LoopbackPort:
    return LoopbackPort(serial.parse_spec(spec))


def test_parse_spec_reads_every_field():
    spec = serial.parse_spec("COM2:19200,e,7,2,cs500,ds0,pe,rs")
    assert (spec.port, spec.baud, spec.parity, spec.data, spec.stop) == (2, 19200, 2, 7, 2)
    assert spec.cts_timeout == 500
    assert spec.dsr_timeout == 0
    assert spec.parity_check is True
    assert spec.ignore_rts is True


def test_parse_spec_defaults_and_short_form():
    spec = serial.parse_spec("com4:9600,n,8,1")
    assert (spec.port, spec.baud, spec.parity, spec.data, spec.stop) == (4, 9600, 0, 8, 1)
    assert serial.parse_spec("com1:9600,n,8,1,ds").dsr_timeout == 0
    assert serial.parse_spec("com1").baud == 2400


def test_parse_spec_rejects_bad_settings():
    with pytest.raises(LBRuntimeError) as info:
        serial.parse_spec("com1:9999,n,8,1")
    assert "baud rate" in str(info.value)

    with pytest.raises(LBRuntimeError) as info:
        serial.parse_spec("com1:9600,x,8,1")
    assert "parity" in str(info.value)

    with pytest.raises(LBRuntimeError) as info:
        serial.parse_spec("com1:9600,n,9,1")
    assert "data bit" in str(info.value)

    with pytest.raises(LBRuntimeError) as info:
        serial.parse_spec("com1:9600,n,8,3")
    assert "stop bit" in str(info.value)

    with pytest.raises(LBRuntimeError) as info:
        serial.parse_spec("com1:9600,n,8,1,zz")
    assert "communications option" in str(info.value)


def test_only_com_specs_are_serial_ports():
    assert serial.is_serial_spec("COM1:9600,n,8,1")
    assert serial.is_serial_spec("com12:")
    assert not serial.is_serial_spec("comma.txt")
    assert not serial.is_serial_spec("compass.bas")


def test_print_input_lof_and_txcount_use_the_port(capsys):
    io, interpreter = run(
        """
        open "COM3:19200,n,8,1,ds0" for random as #com
        print #com, "ATZ"
        count = lof(#com)
        data$ = input$(#com, count)
        print "got="; data$
        print "queued="; txcount(#com)
        close #com
        """,
        loopback,
    )
    handle = interpreter.handles.get("com") if interpreter.handles else None
    assert io.get_text() == "got=READY\n\nqueued=4\n"
    assert handle is None or handle.closed


def test_serial_handle_reports_and_closes():
    port = LoopbackPort(serial.parse_spec("com1:9600,n,8,1"))
    handle = __import__("liberty_basic.runtime", fromlist=["SerialHandle"]).SerialHandle(
        "com1", port
    )
    handle.write("x")
    assert port.written == ["x"]
    assert handle.size() == len("READY\n")
    assert handle.eof() is False
    handle.close()
    assert port.closed is True and handle.closed is True


def test_a_port_that_will_not_open_raises_clearly():
    with pytest.raises(LBRuntimeError) as info:
        run('open "COM9:9600,n,8,1" for random as #com\n')
    assert "serial communications need Liberty BASIC for Windows" in str(info.value)


def test_oncomerror_catches_the_failure_and_sets_the_variables():
    io, _ = run(
        """
        oncomerror [report]
        open "COM9:9600,n,8,1" for random as #com
        print "not reached"
        end
[report]
        print "port="; ComPortNumber
        print "error="; len(ComError$) > 0
        oncomerror
        """
    )
    assert io.get_text() == "port=9\nerror=1\n"


def test_oncomerror_without_a_label_disables_handling():
    with pytest.raises(LBRuntimeError):
        run("oncomerror\nopen \"COM9:9600,n,8,1\" for random as #com\n")


def test_a_write_fault_reaches_the_handler():
    class Broken(LoopbackPort):
        def write(self, text: str) -> None:
            raise serial.SerialError("cannot write to COM1", 1, 2)

    io, _ = run(
        """
        oncomerror [report]
        open "COM1:9600,n,8,1" for random as #com
        print #com, "ATZ"
        print "not reached"
        end
[report]
        print "code="; ComErrorNumber
        """,
        lambda spec, buffer=0: Broken(serial.parse_spec(spec)),
    )
    assert io.get_text() == "code=2\n"


def test_com_variable_sets_the_buffer_size():
    seen = {}

    def factory(spec: str, buffer: int = 0):
        seen["buffer"] = buffer
        return LoopbackPort(serial.parse_spec(spec))

    run(
        """
        com = 16384
        open "COM1:9600,n,8,1" for random as #com
        close #com
        """,
        factory,
    )
    assert seen["buffer"] == 16384
