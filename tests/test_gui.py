"""Windows, controls, text windows and the event model, run headlessly."""

import threading
import time
from pathlib import Path

import pytest

from gui_support import Runner

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


def freeform_source() -> str:
    return (EXAMPLES / "freeform.bas").read_text(encoding="utf-8")


def settle(predicate, what: str, timeout: float = 5.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            if predicate():
                return
        except Exception:  # noqa: BLE001 - the model may not exist yet
            pass
        time.sleep(0.005)
    raise AssertionError(f"timed out waiting for {what}")


def test_button_click_branches_to_its_label():
    source = """
    button #main.ok, "OK", [clicked], UL, 10, 10
    open "Test" for dialog as #main
    print #main, "trapclose [quit]"
    wait
[clicked]
    print "clicked"
    close #main
    end
[quit]
    print "closed"
    end
    """
    runner = Runner(source).start()
    runner.wait_for_window("main")
    runner.click("main", "ok")
    runner.join()
    assert runner.output() == "clicked\n"


def test_trapclose_runs_the_handler():
    source = """
    open "Test" for window as #w
    print #w, "trapclose [closing]"
    wait
[closing]
    print "bye"
    close #w
    end
    """
    runner = Runner(source).start()
    window = runner.wait_for_window("w")
    window.close_requested()
    runner.join()
    assert runner.output() == "bye\n"


def test_button_with_a_plain_name_feeds_input():
    source = """
    button #main.yes, "Yes", yes, UL, 10, 10
    button #main.no, "No", no, UL, 10, 40
    open "Test" for window as #main
    input answer$
    print "answer="; answer$
    close #main
    end
    """
    runner = Runner(source).start()
    runner.wait_for_window("main")
    runner.click("main", "yes")
    runner.join()
    assert runner.output() == "answer=yes\n"


def test_subroutine_event_handlers_receive_the_handle():
    source = """
    button #main.ok, "OK", onOk, UL, 10, 10
    open "Test" for window as #main
    wait
sub onOk handle$
    print "handle="; handle$
    close #main
    end
end sub
    """
    runner = Runner(source).start()
    runner.wait_for_window("main")
    runner.click("main", "ok")
    runner.join()
    assert runner.output() == "handle=#main.ok\n"


def test_textbox_and_statictext_commands():
    source = """
    statictext #w.label, "Name:", 10, 10, 60, 20
    textbox #w.name, 80, 10, 120, 24
    open "Test" for dialog as #w
    #w.name "Ada"
    print #w.name, "!contents? who$"
    #w.label "Hello"
    print "who="; who$
    print #w.name, "!contents?"
    input #w.name, again$
    print "again="; again$
    close #w
    end
    """
    runner = Runner(source)
    runner.interpreter.run()
    assert runner.output() == "who=Ada\nagain=Ada\n"


def test_checkbox_set_reset_and_value():
    source = """
    checkbox #w.cb, "Check", [setIt], [resetIt], 10, 10, 120, 20
    open "Test" for window as #w
    #w.cb "set"
    print #w.cb, "value? state$"
    print "state="; state$
    #w.cb "reset"
    print #w.cb, "value? state$"
    print "state="; state$
    close #w
    end
    """
    runner = Runner(source)
    runner.interpreter.run()
    assert runner.output() == "state=set\nstate=reset\n"


def test_checkbox_subs_run_on_user_click():
    source = """
    checkbox #w.cb, "Check", onCheck, onClear, 10, 10, 120, 20
    open "Test" for window as #w
    print #w, "trapclose [quit]"
    wait
sub onCheck handle$
    print "checked "; handle$
end sub
sub onClear handle$
    print "cleared "; handle$
end sub
[quit]
    close #w
    end
    """
    runner = Runner(source).start()
    runner.wait_for_window("w")
    runner.click("w", "cb")
    deadline = time.monotonic() + 5
    while "checked" not in runner.output() and time.monotonic() < deadline:
        time.sleep(0.01)
    runner.click("w", "cb")
    deadline = time.monotonic() + 5
    while "cleared" not in runner.output() and time.monotonic() < deadline:
        time.sleep(0.01)
    runner.window("w").close_requested()
    runner.join()
    assert runner.output().splitlines() == ["checked #w.cb", "cleared #w.cb"]


def test_listbox_selection_and_reload():
    source = """
    dim items$(3)
    items$(0) = "alpha"
    items$(1) = "beta"
    items$(2) = "gamma"
    listbox #w.list, items$(), [picked], 10, 10, 140, 120
    open "Test" for window as #w
    #w.list "selectindex 2"
    print #w.list, "selectionindex? index"
    print #w.list, "selection? text$"
    print "index="; index; " text="; text$
    close #w
    end
    """
    runner = Runner(source)
    runner.interpreter.run()
    assert runner.output() == "index=2 text=beta\n"


def test_radiobuttons_are_exclusive_within_a_groupbox():
    source = """
    groupbox #w.box, "Options:", 10, 10, 200, 100
    radiobutton #w.one, "One", [pickOne], [nil], 20, 40, 120, 20
    radiobutton #w.two, "Two", [pickTwo], [nil], 20, 70, 120, 20
    open "Test" for window as #w
    #w.one "set"
    #w.two "set"
    print #w.one, "value? one$"
    print #w.two, "value? two$"
    print "one="; one$; " two="; two$
    close #w
    end
[nil]
    wait
    """
    runner = Runner(source)
    runner.interpreter.run()
    assert runner.output() == "one=reset two=set\n"


def test_text_window_prints_and_queries():
    source = """
    open "Notes" for text as #t
    #t "Hello"
    #t "World"
    print #t, "!contents? all$"
    print "all=<"; all$; ">"
    print #t, "!lines count"
    print "lines="; count
    print #t, "!line 1 first$"
    print "first="; first$
    close #t
    end
    """
    runner = Runner(source)
    runner.interpreter.run()
    assert runner.output() == "all=<Hello\nWorld\n>\nlines=3\nfirst=Hello\n"


def test_texteditor_commands_and_clipboard():
    source = """
    texteditor #w.te, 10, 10, 200, 120
    open "Test" for window as #w
    #w.te "!contents seed$"
    #w.te "!cls"
    #w.te "!contents one"
    #w.te "!selectall"
    #w.te "!copy"
    #w.te "!selection? copied$"
    print "copied="; copied$
    #w.te "!cls"
    #w.te "!insert text"
    print #w.te, "!contents? now$"
    print "now="; now$
    close #w
    end
    """
    runner = Runner(source)
    runner.interpreter.run()
    assert runner.output() == "copied=one\nnow=text\n"


def test_menu_items_fire_handlers():
    source = """
    menu #w, "&File", "E&xit", [leave]
    open "Test" for window as #w
    wait
[leave]
    print "menu"
    close #w
    end
    """
    runner = Runner(source).start()
    window = runner.wait_for_window("w")
    assert window.menus[0][0] == "&File"
    handler = window.menus[0][1][0][1]
    window.fire(handler, "#w")
    runner.join()
    assert runner.output() == "menu\n"


def test_timer_fires_an_event():
    source = """
    timer 10, [tick]
    wait
[tick]
    count = count + 1
    timer 0
    print "ticks="; count
    end
    """
    runner = Runner(source).start()
    runner.join()
    assert runner.output() == "ticks=1\n"


def test_a_timer_branch_that_waits_returns_to_the_program_it_interrupted():
    source = """
    open "Test" for graphics_nsb as #g
    print #g, "down;flush"
    timer 10, [tick]
    input #g, nothing
    print "main continued ticks="; ticks
    timer 0
    close #g
    end
[tick]
    ticks = ticks + 1
    wait
    """
    runner = Runner(source).start()
    runner.join()
    assert runner.output() == "main continued ticks=1\n"


def test_a_timer_keeps_firing_after_its_branch_waits():
    source = """
    open "Test" for graphics_nsb as #g
    print #g, "down;flush"
    timer 10, [tick]
[loop]
    wait
    goto [loop]
[tick]
    ticks = ticks + 1
    if ticks < 3 then [waitForMore]
    timer 0
    close #g
    print "done"
    end
[waitForMore]
    wait
    """
    runner = Runner(source).start()
    runner.join()
    assert runner.output() == "done\n"


def test_a_control_takes_text_after_a_bang():
    source = """
    dim colours$(3)
    colours$(0) = "2"
    colours$(1) = "white"
    colours$(2) = "black"
    combobox #w.pick, colours$(, [picked], 10, 10, 100, 100
    textbox #w.name, 10, 120, 100, 20
    open "Test" for dialog as #w
    print #w.pick, "reload"
    print #w.pick, "!palegray"
    print #w.pick, "contents? entry$"
    print #w.name, "!typed in"
    print #w.name, "contents? typed$"
    close #w
    print entry$; "|"; typed$
    end
    """
    runner = Runner(source).start()
    runner.join()
    assert runner.output() == "palegray|typed in\n"


def test_scan_dispatches_without_blocking():
    source = """
    button #w.go, "Go", go, UL, 10, 10
    open "Test" for window as #w
[loop]
    scan
    if done = 0 then goto [loop]
    close #w
    print "got "; got$
    end
sub go handle$
    done = 1
    got$ = handle$
end sub
    global done, got$
    """
    runner = Runner(source).start()
    window = runner.wait_for_window("w")
    window.click("go")
    runner.join()
    assert runner.output() == "got #w.go\n"


def test_window_commands_change_controls():
    source = """
    button #w.ok, "OK", [leave], UL, 10, 10
    statictext #w.label, "old", 10, 40, 100, 20
    open "Test" for window as #w
    print #w.ok, "!disable"
    print #w.ok, "!show"
    print #w.ok, "!locate 20 30 90 25"
    print #w.label, "new"
    print #w.label, "!font courier_new 10 bold"
    print #w, "refresh"
[leave]
    close #w
    end
    """
    runner = Runner(source)
    runner.interpreter.run()
    assert runner.output() == ""


def test_wait_returns_when_there_are_no_windows():
    from liberty_basic import capture

    assert capture('print "a"\nwait\nprint "b"') == "a\nb\n"


def test_unknown_control_command_raises():
    from liberty_basic.errors import LBRuntimeError

    source = """
    checkbox #w.cb, "Check", [a], [b], 10, 10, 100, 20
    open "Test" for window as #w
    #w.cb "wibble"
    close #w
    """
    runner = Runner(source)
    with pytest.raises(LBRuntimeError):
        runner.interpreter.run()


def test_stylebits_store_textbox_and_window_styles():
    source = """
    stylebits #main.pw, _ES_PASSWORD, 0, 0, 0
    stylebits #main.rj, _ES_RIGHT, 0, 0, 0
    stylebits #main, 0, _WS_MAXIMIZEBOX, 0, 0
    textbox #main.pw, 10, 10, 100, 24
    textbox #main.rj, 10, 40, 100, 24
    open "Test" for window as #main
    print #main.pw, "secret"
    print #main.pw, "!contents? pw$"
    print #main.rj, "aligned"
    print "pw="; pw$
    print #main, "trapclose [quit]"
    wait
[quit]
    close #main
    end
    """
    runner = Runner(source).start()
    window = runner.wait_for_window("main")
    password = runner.control("main", "pw")
    right = runner.control("main", "rj")
    assert password.style_add == 0x20
    assert password.has_style(0x20)
    assert right.style_add == 0x02
    assert right.style_remove == 0
    assert window.style_remove & 0x10000
    assert window.style_add == 0
    window.close_requested()
    runner.join()
    assert runner.output() == "pw=secret\n"


def test_stylebits_on_a_text_window_reach_the_editor():
    source = """
    stylebits #main, _ES_READONLY, 0, 0, 0
    open "Text" for text as #main
    print #main, "trapclose [quit]"
    wait
[quit]
    close #main
    end
    """
    runner = Runner(source).start()
    window = runner.wait_for_window("main")
    editor = window.controls[""]
    assert editor.style_add == 0x0800
    assert editor.has_style(0x0800)
    window.close_requested()
    runner.join()


def test_menu_handler_naming_a_sub_without_parameters_passes_nothing():
    source = """
    nomainwin
    menu #main, "&Tools", "&Run", plainSub
    open "menu" for window as #main
    wait

Sub plainSub
    print "plain sub ran"
    close #main
    end
End Sub
    """
    runner = Runner(source).start()
    window = runner.wait_for_window("main")
    window.fire("plainsub", "#main")
    runner.join()
    assert runner.output() == "plain sub ran\n"


def test_contents_result_target_is_case_insensitive():
    from liberty_basic import capture

    output = capture(
        """
        nomainwin
        textbox #main.field, 10, 10, 100, 24
        open "case" for window as #main
        print #main.field, "stored"
        print #main.field, "!contents? MixedCase$"
        print MixedCase$
        close #main
        end
        """
    )
    assert output == "stored\n"


def test_confirm_answers_a_string_variable_with_yes_or_no():
    from liberty_basic.parser import parse
    from liberty_basic.runtime import Interpreter, ProgramIO

    class Asking(ProgramIO):
        def __init__(self, answer: bool):
            super().__init__()
            self.answer = answer

        def confirm(self, message: str) -> bool:
            return self.answer

    source = 'confirm "sure?"; reply$\nprint reply$'
    for answer, expected in ((True, "yes\n"), (False, "no\n")):
        io = Asking(answer)
        Interpreter(parse(source), io).run()
        assert io.get_text() == expected


def test_a_graphics_window_keeps_the_style_it_was_opened_with():
    from liberty_basic.parser import parse
    from liberty_basic.runtime import Interpreter, ProgramIO

    class Recording(ProgramIO):
        def __init__(self):
            super().__init__()
            self.models = {}

        def create_graphics(self, title, width, height, bitmap_path, window=None):
            if window is not None:
                self.models[window.handle_base] = window
            return super().create_graphics(title, width, height, bitmap_path, window)

    source = """
    nomainwin
    button #g.ok, "OK", [done], LL, 5, 10
    WindowWidth = 150
    WindowHeight = 280
    open "fixed" for graphics_nsb_nf as #g
    print #g, "trapclose [done]"
    wait
[done]
    close #g
    end
    """
    io = Recording()
    interpreter = Interpreter(parse(source), io)
    thread = threading.Thread(target=interpreter.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline and "g" not in io.models:
        time.sleep(0.005)
    graphics = io.models["g"]
    parts = graphics.style.lower().split("_")
    assert parts[0] == "graphics"
    assert "nsb" in parts
    assert "nf" in parts


def test_an_anchored_position_needs_the_controls_real_size():
    from liberty_basic.widgets import place_control

    assert place_control("ll", 110, 100, 35, 24, 150, 280) == (110, 156)
    assert place_control("lr", 10, 10, 40, 25, 150, 280) == (100, 245)
    assert place_control("ur", 10, 10, 40, 25, 150, 280) == (100, 10)
    assert place_control("ul", 5, 5, 0, 0, 150, 280) == (5, 5)


def test_notice_takes_its_first_line_as_the_dialog_title():
    from liberty_basic.widgets import message_parts

    message = "About Calc" + chr(13) + "Calc, a Liberty BASIC Application"
    assert message_parts(message, "Notice") == (
        "About Calc",
        "Calc, a Liberty BASIC Application",
    )
    assert message_parts("only one line", "Notice") == ("Notice", "only one line")


def test_the_freeform_example_builds_the_form_it_declares():
    runner = Runner(freeform_source()).start()
    window = runner.wait_for_window("form")
    settle(lambda: len(window.controls) == 14, "every control")
    assert (window.kind, window.width, window.height) == ("dialog", 460, 360)
    kinds = {name: control.kind for name, control in window.controls.items()}
    assert kinds["tasks"] == "listbox"
    assert kinds["priority"] == "combobox"
    assert kinds["gauge"] == "graphicbox"
    assert kinds["done"] == "checkbox"
    assert kinds["entry"] == "groupbox"
    assert [control.label for control in window.controls.values() if control.kind == "button"] == [
        "&Add task",
        "&Remove",
    ]
    priority = window.controls["priority"]
    assert priority.items == ["Low", "Normal", "High"]
    assert priority.selected == 2
    tasks = window.controls["tasks"]
    assert tasks.items == ["[High] Post the invoice", "[Low] Read the manual"]
    assert window.controls["status"].label == "2 task(s) in the list."
    assert [title for title, items in window.menus] == ["&File", "&Help"]
    window.close_requested()
    runner.join()


def test_the_freeform_example_runs_its_handlers():
    runner = Runner(freeform_source()).start()
    window = runner.wait_for_window("form")
    settle(lambda: window.controls["tasks"].items, "the seeded tasks")
    tasks = window.controls["tasks"]
    notes = []
    runner.io.notice = lambda message: notes.append(message)

    window.controls["tasktext"].text = "  Buy milk  "
    runner.click("form", "add")
    settle(lambda: len(tasks.items) == 3, "the added task")
    assert tasks.items[-1] == "[Normal] Buy milk"
    assert window.controls["tasktext"].text == ""
    assert window.controls["selected"].label == "[Normal] Buy milk"
    assert window.controls["status"].label == "3 task(s) in the list."

    runner.click("form", "done")
    settle(lambda: window.controls["done"].checked, "the task being ticked")
    runner.click("form", "done")
    settle(lambda: not window.controls["done"].checked, "the task being unticked")

    runner.io.confirm = lambda message: False
    runner.click("form", "remove")
    settle(lambda: window.controls["status"].label == "Kept the task.", "the refused removal")
    assert len(tasks.items) == 3

    runner.io.confirm = lambda message: True
    runner.click("form", "remove")
    settle(lambda: len(tasks.items) == 2, "the removal")
    assert tasks.items == ["[High] Post the invoice", "[Low] Read the manual"]
    assert window.controls["selected"].label == "(no task picked)"

    runner.click("form", "add")
    settle(lambda: window.controls["status"].label == "Type a task first.", "the empty task")

    window.fire("[newList]", "#form")
    settle(lambda: tasks.items == [], "the cleared list")
    assert window.controls["status"].label == "0 task(s) in the list."

    window.fire("[about]", "#form")
    settle(lambda: notes, "the notice")
    assert notes[0].split(chr(13))[0] == "FreeForm To-Do"

    window.close_requested()
    runner.join()
