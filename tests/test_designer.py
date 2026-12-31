"""The FreeForm designer example: its bitmap assets, its canvas and its code."""

import contextlib
import os
import shutil
import tempfile
import time
from pathlib import Path

from gui_support import Runner
from liberty_basic.parser import parse

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"
ASSETS = EXAMPLES / "bmp"
DESIGNER = EXAMPLES / "freeform_designer.bas"


@contextlib.contextmanager
def in_examples():
    here = os.getcwd()
    os.chdir(EXAMPLES)
    try:
        yield
    finally:
        os.chdir(here)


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
    runner = Runner(source or DESIGNER.read_text(encoding="utf-8")).start()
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


def test_a_tool_places_a_control_and_the_code_says_so():
    with in_examples():
        runner, window = design()
        runner.click("design", "tbutton")
        settle(lambda: "button" in window.controls["info"].text, "the new button")
        runner.click("design", "ttext")
        settle(lambda: "textbox" in window.controls["info"].text, "the new textbox")
        assert "2 control(s)" not in window.controls["info"].text
        produce(window)
        code = produced_code(runner)
    assert 'button #main.button1, "Button", [button1Click], UL, 8, 8, 100, 26' in code
    assert "textbox #main.textbox1, 20, 8, 130, 24" in code
    assert 'open "Untitled Form" for dialog as #main' in code
    assert "[button1Click]" in code
    assert "close #main" in code


def test_the_code_the_designer_writes_runs():
    with in_examples():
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
    with in_examples():
        runner, window = design()
        runner.click("design", "tbutton")
        settle(lambda: "button" in window.controls["info"].text, "the new button")
        pause()
        backend = runner.interpreter.handles["design"].backend
        backend.note_mouse(24 + 50, 146 + 10)
        backend.fire(backend.whens["leftbuttondown"])
        pause()
        backend.note_mouse(200, 300)
        backend.fire(backend.whens["leftbuttonmove"])
        settle(
            lambda: "134,152" in window.controls["info"].text,
            "the control following the pointer",
        )
        backend.fire(backend.whens["leftbuttonup"])
        produce(window)
        code = produced_code(runner)
    assert "8, 8, 100, 26" not in code
    assert "134, 152, 100, 26" in code


def test_control_properties_rename_and_move_the_picked_control():
    with in_examples():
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
    with in_examples():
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
    with in_examples():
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
        settle(lambda: window.controls["info"].text.startswith("Untitled"), "the reopened form")
        produce(window)
        again = produced_code(runner)
    assert 'button #main.button1, "Button", [button1Click], UL, 8, 8, 100, 26' in again
    assert "textbox" not in again
    shutil.rmtree(folder, ignore_errors=True)


def test_delete_removes_the_picked_control():
    with in_examples():
        runner, window = design()
        runner.click("design", "tbutton")
        settle(lambda: "button" in window.controls["info"].text, "the new button")
        runner.click("design", "tdelete")
        settle(lambda: "0 control(s)" in window.controls["info"].text, "the empty form")
        produce(window)
        code = produced_code(runner)
    assert "button #main" not in code
    assert "[button1Click]" not in code
