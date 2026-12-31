"""The Windows API bridge: STRUCT, CALLBACK, CALLDLL, CALLFN, WINSTRING, INP/OUT.

The pure-Python half (structures, typed arguments, strings read out of memory)
runs everywhere, and the calls themselves are exercised against the host C
library, which every platform has, so the same machinery that reaches
``user32.dll`` on Windows is tested here without a Windows machine.
"""

from __future__ import annotations

import ctypes.util

import pytest

from liberty_basic import capture
from liberty_basic.errors import LBRuntimeError
from liberty_basic.parser import parse
from liberty_basic.runtime import Interpreter, ProgramIO


def run(source: str) -> ProgramIO:
    io = ProgramIO()
    io.read_line = lambda prompt="": ""  # type: ignore[assignment]
    Interpreter(parse(source), io).run()
    return io


LIBC = ctypes.util.find_library("c") or "libc.so.6"


def has_libc() -> bool:
    try:
        Interpreter(parse(""), ProgramIO())
    except Exception:  # pragma: no cover - defensive
        return False
    return bool(LIBC)


needs_libc = pytest.mark.skipif(not has_libc(), reason="no C library to call")


def test_struct_holds_typed_fields():
    io = run(
        """
        struct winRect, orgX as long, orgY as long, cnrX as long, cnrY as long
        winRect.orgX.struct = 100
        winRect.cnrY.struct = 250
        print winRect.orgX.struct; ","; winRect.cnrY.struct
        print len(winRect.struct)
        """
    )
    assert io.get_text() == "100,250\n16\n"


def test_struct_field_types_keep_their_width():
    io = run(
        """
        struct mixed, small as short, big as double, pointer as ptr
        mixed.small.struct = 7
        mixed.big.struct = 2.5
        print mixed.small.struct
        print mixed.big.struct
        print len(mixed.struct)
        """
    )
    assert io.get_text() == "7\n2.5\n24\n"


def test_struct_pointer_fields_hold_strings():
    io = run(
        """
        struct demo, name$ as ptr, length as long
        demo.name$.struct = "HELLO"
        demo.length.struct = 5
        print winstring(demo.name$.struct)
        print demo.length.struct
        """
    )
    assert io.get_text() == "HELLO\n5\n"


def test_struct_field_can_be_a_fixed_size_array():
    io = run(
        """
        struct osver, size as long, servicePack as char[16], flags as long[2]
        osver.size.struct = 148
        osver.servicePack.struct = "Service Pack 2"
        osver.flags.struct = 3
        print len(osver.struct)
        print winstring(osver.servicePack.struct)
        print osver.flags.struct
        """
    )
    lines = io.get_text().splitlines()
    assert lines[0] == "28"
    assert lines[1] == "Service Pack 2"
    assert lines[2] != "0", "an array field reports where it lives"


def test_a_char_field_without_a_size_is_an_error():
    with pytest.raises(LBRuntimeError) as info:
        run("struct a, text as char\n")
    assert "needs a size" in str(info.value)


def test_struct_error_paths():
    with pytest.raises(LBRuntimeError) as info:
        run("struct a, x as long\na.y.struct = 1\n")
    assert "no field called y" in str(info.value)

    with pytest.raises(LBRuntimeError) as info:
        run("print missing.field.struct\n")
    assert "is not a STRUCT" in str(info.value)

    with pytest.raises(LBRuntimeError) as info:
        run("struct a, x as widget\n")
    assert "is not a CALLDLL type" in str(info.value)

    with pytest.raises(LBRuntimeError) as info:
        run("struct a, x as void\n")
    assert "only a return type" in str(info.value)


def test_callback_publishes_an_address_and_calls_back():
    io = run(
        """
        callback address, triple(ulong), long
        print "nonzero="; address > 0
        function triple(n)
            triple = n * 3
        end function
        """
    )
    assert io.get_text() == "nonzero=1\n"


def test_callfn_calls_the_callback_address():
    io = run(
        """
        callback address, triple(ulong), long
        callfn address, 4 as long, r as long
        print r
        function triple(n)
            triple = n * 3
        end function
        """
    )
    assert io.get_text() == "12\n"


def test_callfn_needs_a_function_address():
    with pytest.raises(LBRuntimeError) as info:
        run("callfn 0, 1 as long, r as long\n")
    assert "function address" in str(info.value)


@needs_libc
def test_calldll_calls_the_c_library():
    io = run(
        f"""
        open "{LIBC}" for dll as #lib
        calldll #lib, "strlen", "hello" as ptr, n as long
        print n
        close #lib
        """
    )
    assert io.get_text() == "5\n"


@needs_libc
def test_calldll_passes_a_struct_and_reads_it_back():
    io = run(
        f"""
        open "{LIBC}" for dll as #lib
        struct buf, a as long, b as long, c as long, d as long
        calldll #lib, "memset", buf as struct, 65 as long, 16 as long, r as long
        print buf.a.struct
        print buf.d.struct
        close #lib
        """
    )
    assert io.get_text() == "1094795585\n1094795585\n"


@needs_libc
def test_calldll_writes_back_into_a_null_terminated_string():
    io = run(
        f"""
        open "{LIBC}" for dll as #lib
        buffer$ = space$(10) + chr$(0)
        calldll #lib, "strcpy", buffer$ as ptr, "hi" as ptr, r as ptr
        print left$(buffer$, 2)
        close #lib
        """
    )
    assert io.get_text() == "hi\n"


def test_calldll_error_paths():
    with pytest.raises(LBRuntimeError) as info:
        run('calldll #nope, "x", 1 as long, r as long\n')
    assert "is not open" in str(info.value)

    with pytest.raises(LBRuntimeError) as info:
        run('open "no-such-library-xyz" for dll as #lib\n')
    assert "cannot open the DLL" in str(info.value)

    with pytest.raises(LBRuntimeError) as info:
        run("calldll #user32, \"noSuchCall\", 1 as long, r as long\n")
    assert "has no function called" in str(info.value)


@needs_libc
def test_calldll_reports_a_missing_function():
    with pytest.raises(LBRuntimeError) as info:
        run(
            f'open "{LIBC}" for dll as #lib\n'
            'calldll #lib, "noSuchFunctionName", 1 as long, r as long\n'
        )
    assert "has no function called" in str(info.value)


def test_calldll_needs_a_result_variable():
    with pytest.raises(Exception) as info:
        parse('calldll #lib, "f", 1 as long, 2 as long\n')
    assert "for its result" in str(info.value)


def test_winstring_of_a_null_pointer_is_empty():
    assert capture("print len(winstring(0))") == "0\n"


def test_inp_and_out_need_the_windows_port_driver():
    with pytest.raises(LBRuntimeError) as info:
        run("print inp(96)\n")
    assert "ntport" in str(info.value)

    with pytest.raises(LBRuntimeError) as info:
        run("out 96, 1\n")
    assert "ntport" in str(info.value)


def test_a_struct_is_not_a_number():
    with pytest.raises(LBRuntimeError) as info:
        run("struct a, x as long\nprint a.struct\n")
    assert "is a STRUCT" in str(info.value)
