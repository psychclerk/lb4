import os
import shutil
import tempfile
from pathlib import Path

import pytest

from liberty_basic import capture
from liberty_basic.errors import LBRuntimeError
from liberty_basic.runtime import host_path


def test_write_read_roundtrip(tmp_path):
    path = tmp_path / "out.txt"
    source = f'''
    open "{path}" for output as #out
    print #out, "alpha"
    print #out, "beta"; "-"; 2
    close #out
    open "{path}" for input as #in
    line input #in, a$
    line input #in, b$
    print a$; "/"; b$
    close #in
    '''
    assert capture(source) == "alpha/beta-2\n"


def test_eof_loop(tmp_path):
    path = tmp_path / "rows.txt"
    path.write_text("one\ntwo\nthree\n", encoding="utf-8")
    source = f'''
    open "{path}" for input as #f
    n = 0
    while eof(#f) = 0
        line input #f, row$
        n = n + 1
    wend
    close #f
    print n
    '''
    assert capture(source) == "3\n"


def test_append_mode(tmp_path):
    path = tmp_path / "log.txt"
    path.write_text("first\n", encoding="utf-8")
    capture(f'open "{path}" for append as #f\nprint #f, "second"\nclose #f')
    assert path.read_text(encoding="utf-8") == "first\nsecond\n"


def test_input_from_file(tmp_path):
    path = tmp_path / "nums.txt"
    path.write_text("3, 4\n", encoding="utf-8")
    source = f'''
    open "{path}" for input as #f
    input #f, a, b
    close #f
    print a * b
    '''
    assert capture(source) == "12\n"


def test_input_dollar_reads_characters(tmp_path):
    path = tmp_path / "chars.txt"
    path.write_text("abcdef", encoding="utf-8")
    source = f'''
    open "{path}" for input as #f
    print input$(3, #f)
    close #f
    '''
    assert capture(source) == "abc\n"


def test_reading_a_missing_file_reports_an_error(tmp_path):
    missing = tmp_path / "nope.txt"
    with pytest.raises(LBRuntimeError):
        capture(f'open "{missing}" for input as #f')


def test_using_a_closed_handle_reports_an_error():
    with pytest.raises(LBRuntimeError):
        capture("close #missing")


def test_close_without_handles_closes_everything(tmp_path):
    path = tmp_path / "x.txt"
    assert capture(f'open "{path}" for output as #a\nclose\nprint "ok"') == "ok\n"


def test_a_path_written_the_windows_way_names_the_same_folder():
    assert host_path("bmp\\button.bmp") == os.path.join("bmp", "button.bmp")
    assert host_path("plain.txt") == "plain.txt"


def test_a_program_can_open_a_file_through_a_windows_path():
    folder = tempfile.mkdtemp()
    here = os.getcwd()
    os.chdir(folder)
    try:
        os.mkdir("bmp")
        capture('open "bmp\\note.txt" for output as #out\nprint #out, "hello"\nclose #out')
        with open(os.path.join("bmp", "note.txt"), encoding="utf-8") as stream:
            assert stream.read().strip() == "hello"
        assert (
            capture(
                'open "bmp\\note.txt" for input as #in\n'
                "line input #in, text$\n"
                "close #in\n"
                "print text$"
            )
            == "hello\n"
        )
    finally:
        os.chdir(here)
        shutil.rmtree(folder, ignore_errors=True)


def test_a_program_finds_the_files_beside_it_wherever_it_is_started():
    folder = tempfile.mkdtemp()
    here = os.getcwd()
    assets = Path(__file__).resolve().parent.parent / "examples" / "bmp"
    try:
        os.makedirs(os.path.join(folder, "bmp"))
        os.makedirs(os.path.join(folder, "out"))
        with open(os.path.join(folder, "data.txt"), "w", encoding="utf-8") as stream:
            stream.write("beside the program")
        shutil.copy(str(assets / "sysbox.bmp"), os.path.join(folder, "bmp", "sysbox.bmp"))

        output = capture(
            'print DefaultDir$\n'
            'open "data.txt" for input as #in\n'
            "line input #in, v$\n"
            "close #in\n"
            "print v$\n"
            'open "out\\note.txt" for output as #out\n'
            'print #out, "made"\n'
            "close #out\n"
            'loadbmp "glyph", "bmp\\sysbox.bmp"\n'
            'print "loaded"',
            program_dir=folder,
        )

        assert output.splitlines() == [folder, "beside the program", "loaded"]
        assert os.path.exists(os.path.join(folder, "out", "note.txt"))
        assert os.getcwd() == here, "the port runs a program without leaving its cwd"
    finally:
        os.chdir(here)
        shutil.rmtree(folder, ignore_errors=True)


def test_an_absolute_path_is_left_alone():
    folder = tempfile.mkdtemp()
    try:
        absolute = os.path.join(folder, "somewhere.txt")
        capture(
            f'open "{absolute}" for output as #out\nprint #out, "here"\nclose #out',
            program_dir=tempfile.mkdtemp(),
        )
        assert os.path.exists(absolute)
    finally:
        shutil.rmtree(folder, ignore_errors=True)
