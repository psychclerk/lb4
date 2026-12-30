import pytest

from liberty_basic import capture
from liberty_basic.errors import LBRuntimeError


def value(expression):
    return capture(f"print {expression}").rstrip("\n")


def test_math_functions():
    assert value("abs(-3)") == "3"
    assert value("int(3.7)") == "3"
    assert value("int(-3.2)") == "-4"
    assert value("fix(-3.2)") == "-3"
    assert value("sqr(9)") == "3"
    assert value("sgn(-9)") == "-1"
    assert value("exp(0)") == "1"
    assert value("log(1)") == "0"
    assert value("sin(0)") == "0"
    assert value("cos(0)") == "1"
    assert value("atn(0)") == "0"
    assert value("pi > 3.14 and pi < 3.15") == "1"


def test_sqr_of_negative_is_an_error():
    with pytest.raises(LBRuntimeError):
        capture("print sqr(-1)")


def test_string_functions():
    assert value('len("hello")') == "5"
    assert value('left$("abcdef", 3)') == "abc"
    assert value('right$("abcdef", 2)') == "ef"
    assert value('mid$("abcdef", 2, 3)') == "bcd"
    assert value('mid$("abcdef", 4)') == "def"
    assert value('upper$("abc")') == "ABC"
    assert value('lower$("ABC")') == "abc"
    assert value('trim$("  x  ")') == "x"
    assert value("chr$(65)") == "A"
    assert value('asc("A")') == "65"
    assert value("str$(12.5)") == "12.5"
    assert value('val("42abc")') == "42"
    assert value("hex$(255)") == "FF"
    assert value('space$(3) + "|"') == "   |"
    assert value('string$(3, "*")') == "***"


def test_instr_and_words():
    assert value('instr("hello", "l")') == "3"
    assert value('instr(4, "hello", "l")') == "4"
    assert value('instr("hello", "z")') == "0"
    assert value('word$("a b c", 2)') == "b"
    assert value('wordcount("a b c")') == "3"
    assert value('word$("a,b,c", 3, ",")') == "c"


def test_using_formats_numbers():
    assert value('using("%5.2f", 3.14159)') == " 3.14"
    assert value('using("%d", 3.9)') == "3"


def test_rnd_and_randomize():
    source = """
    randomize 42
    a = rnd(1)
    randomize 42
    b = rnd(1)
    print a = b
    print a >= 0 and a < 1
    """
    assert capture(source) == "1\n1\n"


def test_date_and_time_functions():
    assert capture('print len(date$)\nprint len(time$)').split() == ["10", "8"]


def test_bare_zero_argument_functions():
    assert capture("print pi") == "3.1415926536\n"
    assert capture("print timer >= 0") == "1\n"
    assert capture("print len(date$) = 10") == "1\n"


def test_wrong_argument_count():
    with pytest.raises(LBRuntimeError):
        capture('print left$("abc")')
