from pathlib import Path

import pytest

from liberty_basic import capture
from liberty_basic.errors import LBRuntimeError
from liberty_basic.graphics import COLORS, Command, NullGraphics, parse_commands


def verbs(text):
    return [command.verb for command in parse_commands(text)]


def test_command_splitting_and_quotes():
    assert verbs("cls; color red; size 3") == ["cls", "color", "size"]
    assert verbs('font "DejaVu Sans" 14 bold; flush') == ["font", "flush"]
    assert parse_commands('font "DejaVu Sans" 14 bold')[0].args == (
        "DejaVu Sans",
        14.0,
        True,
        False,
    )


def test_geometry_commands():
    commands = parse_commands("line 1 2 3 4; box 5 6 7 8; circle 9 10 11; place 1 1; set 2 2")
    assert commands[0] == Command("line", (1, 2, 3, 4))
    assert commands[1] == Command("box", (5, 6, 7, 8))
    assert commands[2] == Command("circle", (9, 10, 11))
    assert commands[3] == Command("place", (1, 1))
    assert commands[4] == Command("set", (2, 2))


def test_colors_by_name_and_number():
    assert parse_commands("color red")[0].args == COLORS["red"]
    assert parse_commands("backcolor 10 20 30")[0].args == (10, 20, 30)
    with pytest.raises(LBRuntimeError):
        parse_commands("color chartreuse")


def test_text_command_keeps_its_payload():
    commands = parse_commands("place 10 20; \\ hello there; flush")
    assert commands[1] == Command("text", ("hello there",))


def test_trapclose_label():
    assert parse_commands("trapclose [quit]")[0] == Command("trapclose", ("[quit]",))


def test_fill_with_a_colour_fills_the_surface():
    assert parse_commands("fill white")[0].verb == "fillcolor"
    assert parse_commands("fill 5 5")[0] == Command("fill", (5, 5))


def test_a_bare_segment_reports_its_number():
    backend = NullGraphics("t", 100, 50)
    backend.execute(parse_commands("segment; delsegment 1"))
    assert backend.take_results() == [[("segment", 1.0)]]


def test_state_tracking_in_the_headless_backend():
    backend = NullGraphics("t", 100, 50)
    backend.execute(parse_commands("color red; size 4; place 3 4; trapclose [bye]"))
    assert backend.state.color == COLORS["red"]
    assert backend.state.pen == 4
    assert (backend.state.x, backend.state.y) == (3.0, 4.0)
    assert backend.state.trapclose == "[bye]"
    assert len(backend.log) == 4


def test_unknown_commands_are_kept_as_unsupported():
    assert verbs("wibble 1 2") == ["unsupported"]


def test_graphics_program_runs_headlessly():
    source = '''
    open "t" for graphics as #g
    print #g, "cls; color blue; boxfilled 10 10 90 90; flush"
    close #g
    print "closed"
    '''
    assert capture(source) == "closed\n"


def test_bad_graphics_command_reports_an_error():
    source = '''
    open "t" for graphics as #g
    print #g, "circle a b c"
    '''
    with pytest.raises(LBRuntimeError):
        capture(source)


def test_window_size_variables_are_honoured():
    from liberty_basic.parser import parse
    from liberty_basic.runtime import Interpreter, ProgramIO

    class RecordingIO(ProgramIO):
        def __init__(self):
            super().__init__()
            self.sizes = []

        def create_graphics(self, title, width, height, bitmap_path, window=None):
            self.sizes.append((title, width, height, bitmap_path))
            return NullGraphics(title, width, height)

    io = RecordingIO()
    Interpreter(
        parse('WindowWidth = 320\nWindowHeight = 200\nopen "t" for graphics as #g'), io
    ).run()
    assert io.sizes == [("t", 320, 200, None)]


def test_box_and_circle_may_start_at_the_pen():
    from liberty_basic.graphics import (
        box_corners,
        circle_centre,
        line_points,
        parse_commands,
    )

    commands = parse_commands("box 100 50; boxfilled 20 30; circle 8; circlefilled 4")
    assert [command.args for command in commands] == [(100, 50), (20, 30), (8,), (4,)]
    place = (5.0, 7.0)
    assert box_corners(commands[0].args, place) == (5, 7, 100, 50)
    assert circle_centre(commands[2].args, place) == (5, 7, 8)
    assert line_points((1, 2), place) == (5, 7, 1, 2)
    assert box_corners((1, 2, 3, 4), place) == (1, 2, 3, 4)


def test_trapclose_keeps_a_graphics_window_waiting():
    from liberty_basic.graphics import NullGraphics, parse_commands

    headless = NullGraphics("t", 100, 80)
    headless.execute(parse_commands("trapclose [quit]"))
    assert headless.accepts_events() is False

    class LiveGraphics(NullGraphics):
        live = True

    windowed = LiveGraphics("t", 100, 80)
    windowed.execute(parse_commands("trapclose [quit]"))
    assert windowed.accepts_events() is True


def test_controls_on_a_graphics_window_take_commands():
    output = capture(
        "nomainwin\n"
        'textbox #g.field, 10, 10, 100, 24\n'
        'button #g.go, "Go", [go], UL, 10, 40\n'
        'open "g" for graphics as #g\n'
        'print #g.field, "hello"\n'
        'print #g.field, "!contents? name$"\n'
        "print name$\n"
        'print #g.go, "contents? label$"\n'
        "print label$\n"
        "close #g\n"
        "end\n"
        "[go]\n"
        "wait\n"
    )
    assert output == "hello\nGo\n"


def test_wait_on_a_headless_graphics_surface_stops_the_program():
    output = capture(
        'open "t" for graphics as #g\n'
        'print #g, "trapclose [quit]"\n'
        'print "drawn"\n'
        "wait\n"
        'print "unreachable"\n'
        "[quit]\n"
        'print "branch"\n'
        "close #g\n"
        "end\n"
    )
    assert output == "drawn\n"


def test_the_system_colour_names_are_available_to_programs():
    assert parse_commands("backcolor buttonface")[0].args == COLORS["buttonface"]
    assert parse_commands("fill highlighttext")[0].args == (255, 255, 255)


def test_a_sprite_measures_the_bitmap_a_program_names():
    picture = Path(__file__).resolve().parent.parent / "examples" / "bmp" / "toolbar2.bmp"
    backend = NullGraphics("t", 100, 100)
    backend.sprites.run("addsprite", ("ball", str(picture)), backend)
    sprite = backend.sprites.get("ball")
    width, height = sprite.size(backend)
    assert width > 1
    assert height > 0
