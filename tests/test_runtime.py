import pytest

from liberty_basic import capture
from liberty_basic.errors import LBRuntimeError


def test_print_join_and_newline():
    assert capture('print "a"; "b"') == "ab\n"
    assert capture('print "a";\nprint "b"') == "ab\n"
    assert capture('print "a",\nprint "b"') == "a             b\n"


def test_print_zones():
    assert capture("print 1, 2") == "1             2\n"
    assert capture('print "abcdefghijklmn", "x"') == "abcdefghijklmn" + " " * 14 + "x\n"


def test_number_formatting():
    assert capture("print 1/3") == "0.3333333333\n"
    assert capture("print 2^0.5") == "1.4142135624\n"
    assert capture("print 10/2") == "5\n"
    assert capture("print -0.5") == "-0.5\n"
    assert capture("print 1e16") == "1E+16\n"


def test_string_and_number_variables():
    assert capture('a$ = 12\nprint a$; "!"') == "12!\n"
    assert capture("a = 3\nb = a * 2\nprint b") == "6\n"
    with pytest.raises(LBRuntimeError):
        capture('a = "text"')


def test_case_insensitive_names():
    assert capture("X = 5\nprint x\nWindowWidth = 7\nprint windowwidth") == "5\n7\n"


def test_for_loop_with_step():
    source = """
    total = 0
    for i = 10 to 1 step -2
        total = total + i
    next i
    print total
    for i = 5 to 1
        print "never"
    next i
    print "done"
    """
    assert capture(source) == "30\ndone\n"


def test_exit_for():
    source = """
    for i = 1 to 10
        if i = 3 then exit for
    next i
    print i
    """
    assert capture(source) == "3\n"


def test_while_and_do_loops():
    source = """
    n = 0
    while n < 3
        n = n + 1
    wend
    print n
    k = 0
    do
        k = k + 2
    loop until k >= 4
    print k
    m = 10
    do until m = 7
        m = m - 1
    loop
    print m
    p = 0
    do while p < 2
        p = p + 1
    loop
    print p
    """
    assert capture(source) == "3\n4\n7\n2\n"


def test_select_case_all_forms():
    source = """
    for each = 1 to 4
        select case each
            case 1
                print "one"
            case 2 to 3
                print "few"
            case is >= 4
                print "many"
        end select
    next each
    select case "x"
        case "y", "x"
            print "matched"
        case else
            print "no"
    end select
    select case 99
        case 1
            print "no"
        case else
            print "else"
    end select
    """
    assert capture(source) == "one\nfew\nfew\nmany\nmatched\nelse\n"


def test_gosub_and_labels():
    source = """
    gosub [sub1]
    print "after"
    goto [done]
    [sub1]
    print "inside"
    return
    [done]
    print "end"
    """
    assert capture(source) == "inside\nafter\nend\n"


def test_if_then_line_number():
    source = """
    x = 3
    if x = 3 then 100
    print "not taken"
    end
    100 print "jumped"
    """
    assert capture(source) == "jumped\n"


def test_if_then_else_line_numbers():
    source = """
    x = 1
    if x = 2 then 100 else 200
    100 print "hundred"
    200 print "two hundred"
    """
    assert capture(source) == "two hundred\n"


def test_numeric_line_labels():
    assert (
        capture('10 print "ten"\n20 goto 40\n30 print "skipped"\n40 print "forty"')
        == "ten\nforty\n"
    )


def test_sub_and_function():
    source = """
    print double(21)
    call greet("world")
    greet "again"
    function double(n)
        double = n * 2
    end function
    sub greet(who$)
        print "hi "; who$
    end sub
    """
    assert capture(source) == "42\nhi world\nhi again\n"


def test_recursion_and_locals():
    source = """
    print fact(5)
    x = 100
    call change
    print x
    function fact(n)
        if n <= 1 then
            fact = 1
        else
            fact = n * fact(n - 1)
        end if
    end function
    sub change
        x = 1
        print "local "; x
    end sub
    """
    assert capture(source) == "120\nlocal 1\n100\n"


def test_global_declaration():
    source = """
    global counter
    counter = 0
    call bump
    call bump
    print counter
    sub bump
        counter = counter + 1
    end sub
    """
    assert capture(source) == "2\n"


def test_arrays():
    source = """
    dim grid(2, 2)
    for r = 0 to 2
        for c = 0 to 2
            grid(r, c) = r * 10 + c
        next c
    next r
    print grid(1, 2)
    names$(1) = "ada"
    print names$(1)
    auto(3) = 7
    print auto(3)
    """
    assert capture(source) == "12\nada\n7\n"


def test_array_bounds_error():
    with pytest.raises(LBRuntimeError):
        capture("dim a(2)\na(3) = 1")


def test_division_by_zero():
    with pytest.raises(LBRuntimeError):
        capture("print 1/0")


def test_instruction_limit():
    with pytest.raises(LBRuntimeError):
        capture("while 1\nwend", max_steps=10_000)


def test_input_and_line_input():
    source = """
    input "name"; n$
    input a, b
    line input "text"; t$
    print n$; "-"; a + b; "-"; t$
    """
    assert (
        capture(source, inputs=["ada", "2,3", " hello there "])
        == "nametextada-5- hello there \n"
    )


def test_input_converts_numbers():
    assert capture("input a\nprint a * 2", inputs=["21"]) == "42\n"


def test_stop_statement_and_end():
    assert capture('print "a"\nend\nprint "b"') == "a\n"


def test_boolean_and_bitwise_logic():
    source = """
    print 1 and 0
    print 1 and 1
    print 0 or 3
    print not 0
    print 5 mod 3
    print 2 = 2
    print 2 <> 2
    print 7 and 11
    print 7 or 11
    print 7 xor 11
    """
    assert capture(source) == "0\n1\n3\n-1\n2\n1\n0\n3\n15\n12\n"


def test_string_comparison_and_concatenation():
    assert capture('print "abc" < "abd"\nprint "a" + "b"') == "1\nab\n"


def test_error_reports_a_line_number():
    try:
        capture('print "ok"\nprint 1/0')
    except LBRuntimeError as error:
        assert error.line == 2
    else:  # pragma: no cover
        raise AssertionError("expected a runtime error")


def test_graphics_handles_work_headlessly():
    source = """
    open "chart" for graphics as #g
    print #g, "color red; boxfilled 1 2 3 4"
    close #g
    print "drawn"
    """
    assert capture(source) == "drawn\n"


def test_notice():
    assert capture('notice "hello"') == "hello\n"


def test_repeated_function_calls_do_not_leak_call_depth():
    source = """
    total = 0
    for i = 1 to 400
        total = total + double(i)
    next i
    print total
    print depth(3)
    function double(n)
        double = n * 2
    end function
    function depth(n)
        if n <= 1 then
            depth = 1
        else
            depth = 1 + depth(n - 1)
        end if
    end function
    """
    assert capture(source) == "160400\n3\n"


def test_controls_without_a_name_are_named_automatically():
    source = """
    nomainwin
    button #main, "One", [one], UL, 10, 10
    button #main, "Two", [two], UL, 10, 40
    open "names" for window as #main
    print #main.button1, "contents? first$"
    print first$
    print #main.button2, "contents? second$"
    print second$
    close #main
    end
    [one]
    wait
    [two]
    wait
    """
    assert capture(source) == "One\nTwo\n"
