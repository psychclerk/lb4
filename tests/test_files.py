import pytest

from liberty_basic import capture
from liberty_basic.errors import LBRuntimeError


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
