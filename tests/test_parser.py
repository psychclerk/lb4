import pytest

from liberty_basic.errors import LBCompileError
from liberty_basic.parser import parse


def ops(program):
    return [instruction.op for instruction in program.code]


def test_labels_resolve_to_instruction_indices():
    program = parse("goto [done]\nprint 1\n[done]\nend")
    assert program.code[0].op == "jump"
    assert program.code[0].target == program.labels["done"]
    assert program.code[program.labels["done"]].op == "end"


def test_numeric_line_labels():
    program = parse('10 print "a"\n20 goto 10')
    assert program.labels["10"] == 0
    assert program.code[-2].target == 0


def test_unknown_label_is_a_syntax_error():
    with pytest.raises(LBCompileError):
        parse("goto [nowhere]")


def test_colon_separates_statements():
    program = parse("x = 1 : y = 2 : print x; y")
    assert ops(program)[:3] == ["assign", "assign", "print"]


def test_one_line_for_loop():
    program = parse("for i = 1 to 3 : print i : next i")
    assert "for_init" in ops(program)
    assert "for_next" in ops(program)


def test_if_block_patches_and_jumps():
    program = parse("if a then\n print 1\nelse\n print 2\nend if\nend")
    assert program.code[0].op == "if_false"
    assert program.code[0].target == 3
    assert program.code[2].op == "jump"
    assert program.code[2].target == 4


def test_inline_if_with_else():
    program = parse("if a then print 1 else print 2")
    assert ops(program).count("if_false") == 1
    assert ops(program).count("jump") == 1


def test_missing_terminator_is_reported():
    with pytest.raises(LBCompileError):
        parse("if a then\n print 1\n")
    with pytest.raises(LBCompileError):
        parse("for i = 1 to 2\n print i\n")


def test_call_names_a_routine_that_exists():
    with pytest.raises(LBCompileError) as info:
        parse("call NoSuchSub 1\n")
    assert "is not a SUB or FUNCTION" in str(info.value)


def test_unexpected_terminator_is_reported():
    with pytest.raises(LBCompileError):
        parse("next i")
    with pytest.raises(LBCompileError):
        parse("wend")


def test_sub_and_function_are_skipped_in_the_main_flow():
    program = parse("print 1\nsub s()\nprint 2\nend sub\nprint 3")
    assert program.code[1].op == "jump"
    assert "s" in program.routines
    assert program.code[program.routines["s"].start].op == "enter"


def test_sub_without_parentheses_is_known_before_its_definition():
    program = parse("call later\nsub later\nprint 1\nend sub")
    assert program.code[0].op == "call"
    assert program.code[0].routine.start == program.routines["later"].start


def test_unknown_statement_is_a_syntax_error():
    with pytest.raises(LBCompileError):
        parse("frobnicate 1")


def test_unterminated_block_is_reported_by_line():
    with pytest.raises(LBCompileError) as info:
        parse("x = 1\nwhile x\nprint x\n")
    assert "WEND" in str(info.value)


def test_open_joins_its_title_with_semicolons():
    program = parse('title$ = "Freeform3"\nopen title$;" - untitled" for graphics as #form\nend')
    assert program.code[1].op == "open"


def test_control_declaration_may_leave_out_commas():
    program = parse('button #bb.cancel "Cancel",[cancel],UL,139,145,75,25\nend')
    spec = program.code[0].spec
    assert spec["label"].value == "Cancel"
    assert spec["corner"].value == "ul"
    assert len(spec["geometry"]) == 4


def test_dotted_names_are_variables():
    program = parse('menu.offset = 20\nprint menu.offset\nend')
    assert program.code[0].op == "assign"
    assert program.code[0].name == "menu.offset"


def test_dotted_parameter_names():
    program = parse("FUNCTION postRender(idx, menu.offset)\npostRender = menu.offset\nEND FUNCTION\n")
    assert program.routines["postrender"].params == ["idx", "menu.offset"]


def test_assignment_joins_pieces_with_semicolons():
    program = parse('a$ = "x"\nb$ = "[quit.";a$;"]"\nend')
    assert program.code[1].op == "assign"


def test_continuation_underscore_may_touch_a_word():
    program = parse('if 1 = 1 or_\n   2 = 2 then print "ok"\nend')
    assert "print" in ops(program)


def test_listbox_array_may_leave_the_parenthesis_open():
    program = parse('listbox #w.list, array$(, [pick], 5, 25, 100, 60\nend')
    assert program.code[0].spec["array"].value == "array$"


def test_run_joins_its_command_with_semicolons():
    program = parse('help$ = "x.hlp"\nrun "winhlp32 ";help$\nend')
    assert program.code[1].op == "run"
