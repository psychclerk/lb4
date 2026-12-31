"""The FreeForm designer example: its bitmap assets, its canvas and its code."""

import shutil
import tempfile
import time
from pathlib import Path

from gui_support import Runner
from liberty_basic.parser import parse

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"
ASSETS = EXAMPLES / "bmp"
DESIGNER = EXAMPLES / "freeform_designer.bas"


def pause(seconds=0.2):
    time.sleep(seconds)


def settle(predicate, what, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            if predicate():
                return
        except Exception:  # noqa: BLE001 - the window may not exist yet
            pass
        time.sleep(0.005)
    raise AssertionError(f"timed out waiting for {what}")


def design(source=None):
    """Start the designer, whatever the current directory is."""
    runner = Runner(
        source or DESIGNER.read_text(encoding="utf-8"), program_dir=str(EXAMPLES)
    ).start()
    window = runner.wait_for_window("design")
    settle(lambda: window.controls, "the tool bar")
    return runner, window


def output_menu(window, title, item=0):
    for menu_title, items in window.menus:
        if menu_title == title:
            return items[item][1]
    raise AssertionError(f"no {title} menu")


def produce(window):
    window.fire(output_menu(window, "&Output"), "#design")


def produced_code(runner):
    viewer = runner.wait_for_window("view")
    settle(lambda: viewer.controls["code"].text, "the produced code")
    return viewer.controls["code"].text


def close_viewer(runner):
    runner.window("view").fire("[closeCode]", "#view")
    deadline = time.monotonic() + 5.0
    while "view" in runner.interpreter.handles and time.monotonic() < deadline:
        time.sleep(0.01)


def drawn_strings(runner):
    """Every string the designer drew on its canvas, with the point it used."""
    backend = runner.interpreter.handles["design"].backend
    place = (0, 0)
    strings = []
    for command in backend.log:
        if command.verb == "place":
            place = (command.args[0], command.args[1])
        elif command.verb == "text":
            strings.append((str(command.args[0]), place[0], place[1]))
    return strings


def test_the_designer_ships_every_bitmap_it_loads():
    names = [
        "statictext",
        "textbox",
        "button",
        "bmpbutton",
        "listbox",
        "combobox",
        "checkbox",
        "radiobutton",
        "groupbox",
        "texteditor",
        "graphicbox",
        "inspect",
        "delete",
        "code",
        "toolbar2",
        "sysbox",
        "sysboxd",
        "min",
        "max",
        "max2",
        "close",
        "combo",
        "radio",
        "check",
        "scrldown",
    ]
    for name in names:
        data = (ASSETS / f"{name}.bmp").read_bytes()
        assert data[:2] == b"BM", name
        width = int.from_bytes(data[18:22], "little")
        height = int.from_bytes(data[22:26], "little")
        assert width >= 12 and height >= 12, name


def test_the_freeform_assets_are_named_where_freeform303_looks():
    for name in (
        "95sysbx.bmp",
        "95sysbxd.bmp",
        "95minbx.bmp",
        "95maxbx.bmp",
        "95maxbx2.bmp",
        "95exit.bmp",
        "cmbobttn.bmp",
        "radibttn.bmp",
        "checkbox.bmp",
        "scrlup.bmp",
        "scrldown.bmp",
        "scrlleft.bmp",
        "scrlrght.bmp",
        "toolbar2.bmp",
        "gridbutton.bmp",
        "button01.bmp",
        "button26.bmp",
    ):
        assert (ASSETS / name).exists(), name


def test_the_designer_starts_from_any_directory():
    assert Path.cwd() != EXAMPLES, "the test should not run in the examples folder"
    runner, window = design()
    assert window.kind == "graphics"
    assert runner.interpreter.default_dir == str(EXAMPLES)
    assert (Path(runner.interpreter.default_dir) / "bmp" / "button.bmp").exists()


def test_a_tool_places_a_control_and_the_code_says_so():
    runner, window = design()
    runner.click("design", "tbutton")
    settle(lambda: "button" in window.controls["info"].text, "the new button")
    runner.click("design", "ttext")
    settle(lambda: "textbox" in window.controls["info"].text, "the new textbox")
    produce(window)
    code = produced_code(runner)
    assert 'button #main.button1, "Button", [button1Click], UL, 8, 8, 100, 26' in code
    assert "textbox #main.textbox1, 116, 8, 130, 24" in code
    assert 'open "Untitled Form" for dialog as #main' in code
    assert "[button1Click]" in code
    assert "close #main" in code


def test_the_code_the_designer_writes_runs():
    runner, window = design()
    runner.click("design", "tbutton")
    settle(lambda: "button" in window.controls["info"].text, "the new button")
    produce(window)
    code = produced_code(runner)
    program = parse(code)
    assert program.code

    notes = []
    built = Runner(code).start()
    built.io.notice = lambda message: notes.append(message)
    form = built.wait_for_window("main")
    settle(lambda: form.controls.get("button1") is not None, "the produced button")
    built.click("main", "button1")
    settle(lambda: notes, "the click branch")
    assert notes[0] == "button1Click ran."


def test_a_control_is_dragged_with_the_mouse():
    runner, window = design()
    runner.click("design", "tbutton")
    settle(lambda: "button" in window.controls["info"].text, "the new button")
    pause()
    backend = runner.interpreter.handles["design"].backend
    backend.note_mouse(31, 174)  # the new button sits at 8,8 of the client area
    backend.fire(backend.whens["leftbuttondown"])
    pause()
    backend.note_mouse(200, 300)
    backend.fire(backend.whens["leftbuttonmove"])
    settle(
        lambda: "177,134" in window.controls["info"].text,
        "the control following the pointer",
    )
    backend.fire(backend.whens["leftbuttonup"])
    produce(window)
    code = produced_code(runner)
    assert "8, 8, 100, 26" not in code
    assert "177, 134, 100, 26" in code


def test_control_properties_rename_and_move_the_picked_control():
    runner, window = design()
    runner.click("design", "ttext")
    settle(lambda: "textbox" in window.controls["info"].text, "the new textbox")
    window.fire(output_menu(window, "&Control"), "#design")
    dialog = runner.wait_for_window("cp")
    settle(lambda: dialog.controls, "the properties dialog")
    assert dialog.controls["kind"].text == "TEXTBOX"
    assert dialog.controls["name"].text == "textbox1"
    dialog.controls["name"].text = "entry"
    dialog.controls["x"].text = "40"
    dialog.controls["y"].text = "60"
    runner.click("cp", "ok")
    settle(lambda: "entry" in window.controls["info"].text, "the renamed control")
    assert "40,60" in window.controls["info"].text.replace(" ", "")
    produce(window)
    code = produced_code(runner)
    assert "textbox #main.entry, 40, 60, 130, 24" in code
    assert "textbox1" not in code


def test_window_properties_change_the_title_handle_and_menus():
    runner, window = design()
    window.fire(output_menu(window, "&Window"), "#design")
    dialog = runner.wait_for_window("wp")
    settle(lambda: dialog.controls, "the window dialog")
    dialog.controls["title"].text = "Name Getter"
    dialog.controls["handle"].text = "frm"
    dialog.controls["width"].text = "380"
    dialog.controls["height"].text = "260"
    dialog.controls["menus"].text = "&File,&Help"
    runner.click("wp", "ok")
    settle(lambda: dialog.closed, "the dialog closing")
    produce(window)
    code = produced_code(runner)
    assert "WindowWidth = 380" in code
    assert 'open "Name Getter" for dialog as #frm' in code
    assert 'menu #frm, "&Help", "&About", [helpMenu]' in code
    assert "print #frm" in code
    assert parse(code).code


def test_a_form_is_saved_and_opened_again():
    folder = tempfile.mkdtemp()
    saved = Path(folder) / "form.ffd"
    try:
        runner, window = design()
        runner.click("design", "tbutton")
        settle(lambda: "button" in window.controls["info"].text, "the new button")
        runner.io.file_dialog = lambda title, template: str(saved)
        window.fire(output_menu(window, "&File", 2), "#design")
        settle(lambda: saved.exists(), "the saved form")
        text = saved.read_text(encoding="utf-8")
        assert text.startswith("!form|")
        assert "button|button1|Button" in text

        runner.click("design", "ttext")
        settle(lambda: "textbox" in window.controls["info"].text, "the new textbox")
        window.fire(output_menu(window, "&File", 0), "#design")
        produce(window)
        first = produced_code(runner)
        assert "button #main" not in first
        close_viewer(runner)

        window.fire(output_menu(window, "&File", 1), "#design")
        settle(
            lambda: window.controls["info"].text.startswith("Untitled"),
            "the reopened form",
        )
        produce(window)
        again = produced_code(runner)
        assert 'button #main.button1, "Button", [button1Click], UL, 8, 8, 100, 26' in again
        assert "textbox" not in again
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def test_delete_removes_the_picked_control():
    runner, window = design()
    runner.click("design", "tbutton")
    settle(lambda: "button" in window.controls["info"].text, "the new button")
    runner.click("design", "tdelete")
    settle(lambda: "0 control(s)" in window.controls["info"].text, "the empty form")
    produce(window)
    code = produced_code(runner)
    assert "button #main" not in code
    assert "[button1Click]" not in code


def hairlines(runner):
    """The y of every hairline the designer drew under a bar, in order."""
    backend = runner.interpreter.handles["design"].backend
    colour = None
    place = (0, 0)
    lines = []
    for command in backend.log:
        if command.verb == "color":
            colour = tuple(command.args)
        elif command.verb == "place":
            place = (command.args[0], command.args[1])
        elif command.verb == "line":
            if colour == (232, 232, 232):
                lines.append(place[1])
            elif colour == (226, 226, 226):
                lines.append(place[1])
            place = (command.args[0], command.args[1])
    return lines


def test_the_mock_window_captions_sit_inside_their_bars():
    runner, window = design()
    pause()
    bars = [y for y in hairlines(runner) if y > 40]
    assert len(bars) >= 2, bars
    title_bottom, menu_bottom = bars[0], bars[1]

    strings = drawn_strings(runner)
    titles = [entry for entry in strings if entry[0] == "Untitled Form"]
    assert titles, "the mock window shows its title"
    for text, x, y in titles:
        assert title_bottom - 30 <= y and y + 12 <= title_bottom, f"{text} at y {y}"
    for caption in ("&File", "&Help"):
        placed = [entry for entry in strings if entry[0] == caption]
        assert placed, f"the menu shows {caption}"
        for text, x, y in placed:
            assert title_bottom < y and y + 12 <= menu_bottom, f"{text} at y {y}"


def test_the_designer_draws_a_flat_light_window():
    runner, window = design()
    pause()
    backend = runner.interpreter.handles["design"].backend
    colours = {
        tuple(command.args)
        for command in backend.log
        if command.verb == "color"
    }
    assert (240, 240, 240) in colours, "the desk"
    assert (255, 255, 255) in colours, "the window body"
    assert (0, 103, 192) in colours, "the accent"
    assert (0, 0, 128) not in colours, "no navy title bar"
    assert (212, 208, 200) not in colours, "no buttonface bevels"
    verbs = [command.verb for command in backend.log]
    assert "drawbmp" not in verbs, "the chrome is drawn, not stamped from bitmaps"


def test_every_control_of_the_designer_fits_in_its_window():
    runner, window = design()
    pause()
    assert window.width == 700
    assert window.height == 520
    for control in window.controls.values():
        assert control.x >= 0, control.name
        assert control.y >= 0, control.name
        assert control.x + control.width <= window.width, control.name
        assert control.y + control.height <= window.height, control.name
