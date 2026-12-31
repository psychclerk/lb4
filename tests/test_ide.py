"""IDE tests: helpers plus a real GUI smoke test.

The GUI tests are skipped when no display is available (headless CI), because
wxPython cannot create windows there.
"""

from __future__ import annotations

import os
import time

import pytest

try:
    import wx
except ImportError as error:  # pragma: no cover - depends on the machine
    pytest.skip(f"wxPython is not available: {error}", allow_module_level=True)

from liberty_basic import ide

HAS_DISPLAY = bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))
needs_display = pytest.mark.skipif(not HAS_DISPLAY, reason="no display available")


@pytest.fixture(scope="module")
def qapp():
    app = wx.GetApp()
    if app is None:
        try:
            app = wx.App(False)
        except Exception as error:  # pragma: no cover - depends on the machine
            pytest.skip(f"cannot start wxPython: {error}")
    return app


def pump(seconds: float = 0.05) -> None:
    end = time.time() + seconds
    app = wx.GetApp()
    while time.time() < end:
        if app is not None:
            app.Yield()
        time.sleep(0.01)


def wait_for(predicate, timeout: float = 10.0) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        pump(0.03)
        if predicate():
            return True
    return False


def test_enable_dpi_awareness_is_safe_to_call():
    ide.enable_dpi_awareness()


def test_style_ids_resolve_for_the_merged_lexer():
    assert ide.style_id("KEYWORD") >= 0
    assert ide.style_id("STRING") >= 0
    assert ide.style_id("NUMBER") >= 0
    assert ide.style_id("NOT_A_STYLE") == 0


def test_keyword_lists_are_lowercase():
    for word in ide.KEYWORDS.split():
        assert word == word.lower()
    assert "print" in ide.KEYWORDS.split()
    assert "mid$" in ide.FUNCTIONS.split()


@needs_display
def test_frame_builds_the_expected_widgets(qapp):
    frame = ide.IdeFrame()
    try:
        assert frame.editor.GetText()
        assert frame.editor.GetLexer() == wx.stc.STC_LEX_POWERBASIC
        assert frame.output.GetValue() == ""
        assert frame.GetMenuBar() is not None
        assert frame.GetStatusBar() is not None
        assert frame.notebook.GetPageCount() == 1
    finally:
        frame.Destroy()


@needs_display
def test_run_program_prints_into_the_output_pane(qapp):
    frame = ide.IdeFrame()
    try:
        frame.editor.SetText('print "hello"; 1 + 1\nprint "done"')
        frame.on_run(None)
        assert wait_for(lambda: frame.worker is not None and not frame.worker.is_alive())
        pump(0.2)
        text = frame.output.GetValue()
        assert "hello2" in text
        assert "done" in text
    finally:
        frame.Destroy()


@needs_display
def test_syntax_error_is_reported_with_a_line(qapp):
    frame = ide.IdeFrame()
    try:
        frame.editor.SetText("print 1\nfrobnicate")
        frame.on_run(None)
        assert wait_for(lambda: frame.worker is not None and not frame.worker.is_alive())
        pump(0.2)
        assert "line 2" in frame.output.GetValue()
    finally:
        frame.Destroy()


@needs_display
def test_stop_button_interrupts_an_endless_program(qapp):
    frame = ide.IdeFrame()
    try:
        frame.editor.SetText("while 1\nwend")
        frame.on_run(None)
        pump(0.2)
        frame.on_stop(None)
        assert wait_for(lambda: frame.worker is not None and not frame.worker.is_alive())
        pump(0.2)
        assert "Stopped" in frame.output.GetValue()
    finally:
        frame.Destroy()


@needs_display
def test_graphics_window_accumulates_commands(qapp):
    frame = ide.IdeFrame()
    try:
        frame.editor.SetText(
            'open "t" for graphics as #g\nprint #g, "color red; box 1 2 3 4"\nwait'
        )
        frame.on_run(None)
        assert wait_for(lambda: len(frame.graphics) == 1)
        backend = frame.graphics[0]
        assert wait_for(lambda: len(backend.commands) >= 2)
        assert backend.commands[0].verb == "color"
        assert backend.window is not None
        frame.on_stop(None)
        assert wait_for(lambda: frame.worker is not None and not frame.worker.is_alive())
        pump(0.2)
        assert not frame.graphics
    finally:
        frame.Destroy()


TURTLE_WINDOW = """
    nomainwin
    button #1, "Triangle", [triangle], LR, 170, 10
    button #1, "Square", [square], LR, 90, 10
    menu #1, &Colors, &red, [red], &blue, [blue]
    open "turtle" for graphics_nsb as #1
    print #1, "trapclose [quit]"
    wait

[triangle]
    print #1, "color red; turn 122; go 40"
    wait

[square]
    print #1, "color blue; go 60"
    wait

[red]
    wait

[blue]
    wait

[quit]
    close #1
    end
"""


@needs_display
def test_controls_declared_for_a_graphics_window_are_drawn(qapp):
    frame = ide.IdeFrame()
    try:
        frame.editor.SetText(TURTLE_WINDOW)
        frame.on_run(None)

        def drawn():
            if not frame.graphics:
                return False
            renderer = frame.graphics[0].renderer
            return renderer is not None and len(renderer.widgets) == 2

        assert wait_for(drawn)
        backend = frame.graphics[0]
        renderer = backend.renderer
        assert sorted(renderer.widgets) == ["button1", "button2"]
        assert renderer.widgets["button1"].GetLabel() == "Triangle"
        assert backend.model is renderer.window
        menu_bar = renderer.frame.GetMenuBar()
        assert menu_bar is not None
        assert menu_bar.GetMenuCount() == 1
        assert menu_bar.GetMenuLabelText(0) == "Colors"

        before = len(backend.commands)
        renderer.widgets["button1"].GetEventHandler().ProcessEvent(
            wx.CommandEvent(wx.wxEVT_BUTTON, renderer.widgets["button1"].GetId())
        )
        assert wait_for(lambda: len(backend.commands) > before)
        verbs = [command.verb for command in backend.commands[before:]]
        assert "turn" in verbs and "go" in verbs
        assert backend.state.color == (255, 0, 0)

        frame.on_stop(None)
        assert wait_for(lambda: frame.worker is not None and not frame.worker.is_alive())
    finally:
        frame.Destroy()


@needs_display
def test_notice_is_marshalled_to_the_gui_thread(qapp, monkeypatch):
    frame = ide.IdeFrame()
    seen = []
    monkeypatch.setattr(frame, "show_notice", lambda message: seen.append(message))
    try:
        frame.editor.SetText('notice "hello from the worker"\nprint "after"')
        frame.on_run(None)
        assert wait_for(lambda: frame.worker is not None and not frame.worker.is_alive())
        pump(0.2)
        assert seen == ["hello from the worker"]
        assert "after" in frame.output.GetValue()
    finally:
        frame.Destroy()


@needs_display
def test_graphics_render_to_a_png(qapp, tmp_path):
    from liberty_basic.graphics import parse_commands
    from liberty_basic.wxgfx import render_to_png

    path = tmp_path / "render.png"
    commands = parse_commands(
        "cls; color darkblue; boxfilled 10 10 90 60; color red; circlefilled 60 40 20"
    )
    render_to_png(commands, 120, 80, str(path))
    assert path.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    image = wx.Image(str(path))
    assert (image.GetWidth(), image.GetHeight()) == (120, 80)


@needs_display
def test_load_and_save_roundtrip(qapp, tmp_path):
    frame = ide.IdeFrame()
    try:
        path = tmp_path / "prog.bas"
        path.write_text('print "from disk"', encoding="utf-8")
        frame.load_path(str(path))
        assert frame.editor.GetText() == 'print "from disk"'
        frame._write_file(str(path))
        assert path.read_text(encoding="utf-8") == 'print "from disk"'
        assert frame.GetTitle().startswith("prog.bas")
    finally:
        frame.Destroy()


@needs_display
def test_stylebits_reach_the_native_textbox(qapp):
    from liberty_basic.parser import parse
    from liberty_basic.runtime import Interpreter, ProgramIO
    from liberty_basic.wxwidgets import create_renderer

    flags: dict[str, int] = {}

    class StyleIO(ProgramIO):
        def create_window(self, window):
            renderer = create_renderer(window)
            original = renderer.refresh

            def refresh(target):
                original(target)
                flags.update(
                    {
                        name: widget.GetWindowStyleFlag()
                        for name, widget in renderer.widgets.items()
                    }
                )

            renderer.refresh = refresh
            return renderer

    source = """
    nomainwin
    stylebits #notes, _ES_READONLY, 0, 0, 0
    open "notes" for text as #notes
    close #notes
    stylebits #main.pw, _ES_PASSWORD, 0, 0, 0
    stylebits #main.rj, _ES_CENTER, 0, 0, 0
    textbox #main.pw, 10, 10, 100, 24
    textbox #main.rj, 10, 40, 100, 24
    open "styles" for window as #main
    print #main.pw, "secret"
    close #main
    end
    """
    Interpreter(parse(source), StyleIO()).run()
    assert flags[""] & wx.TE_READONLY
    assert flags["pw"] & wx.TE_PASSWORD
    assert flags["rj"] & wx.TE_CENTRE


@needs_display
def test_window_style_suffixes_reach_the_frame(qapp):
    from liberty_basic.widgets import Window
    from liberty_basic.wxwidgets import create_renderer

    def style_for(kind, suffix):
        window = Window("styles", kind, style=suffix)
        window.bind("main")
        renderer = create_renderer(window)
        try:
            return renderer._frame_style(), window
        finally:
            renderer.close(window)

    plain, window = style_for("window", "")
    assert plain & wx.RESIZE_BORDER
    assert window.native_handle == 0

    popup, _ = style_for("window_popup", "_popup")
    assert not popup & wx.CAPTION

    without_frame, _ = style_for("window_nf", "_nf")
    assert not without_frame & wx.RESIZE_BORDER

    dialog, _ = style_for("dialog", "")
    assert not dialog & wx.MAXIMIZE_BOX


@needs_display
def test_native_handles_and_control_styles(qapp):
    from liberty_basic.widgets import Control, Window
    from liberty_basic.wxwidgets import create_renderer

    window = Window("native", "window", width=240, height=160)
    window.bind("main")
    button = window.add_control(Control("button", "main", "ok"))
    button.label = "OK"
    label = window.add_control(Control("statictext", "main", "caption"))
    label.label = "on the right"
    label.style_add = 0x0002
    button.style_add = 0x0200
    renderer = create_renderer(window)
    try:
        renderer.refresh(window)
        assert renderer.widgets["ok"].GetWindowStyleFlag() & wx.BU_RIGHT
        assert renderer.widgets["caption"].GetWindowStyleFlag() & wx.ALIGN_RIGHT
    finally:
        renderer.close(window)


def write_bmp(path) -> None:
    """A minimal 1x1 24-bit bitmap, so HBMP() has a real file to load."""
    import struct

    header = b"BM" + struct.pack("<IHHI", 54 + 4, 0, 0, 54)
    info = struct.pack("<IiiHHIIiiII", 40, 1, 1, 1, 24, 0, 4, 0, 0, 0, 0)
    path.write_bytes(header + info + bytes([0, 0, 255, 0]))


@needs_display
def test_graphicbox_reports_mouse_and_keystrokes(qapp):
    from liberty_basic.widgets import Control, Window
    from liberty_basic.wxwidgets import create_renderer

    window = Window("pointer", "window", width=200, height=160)
    window.bind("main")
    control = window.add_control(Control("graphicbox", "main", "g"))
    control.width, control.height = 120, 100
    renderer = create_renderer(window)
    try:
        renderer.refresh(window)
        backend = control.graphics
        panel = renderer.widgets["g"]
        backend.whens["mousemove"] = "[moved]"
        backend.whens["characterinput"] = "[typed]"

        event = wx.MouseEvent(wx.wxEVT_MOTION)
        event.SetPosition(wx.Point(11, 22))
        panel.on_motion(event)
        assert (backend.mouse_x, backend.mouse_y) == (11.0, 22.0)
        assert ("[moved]", backend.handle_name) in backend.events

        key = wx.KeyEvent(wx.wxEVT_CHAR)
        key.SetUnicodeKey(ord("A"))
        key.SetKeyCode(ord("A"))
        panel.on_key(key)
        assert backend.inkey == "A"
        assert backend.take_inkey() == "A"
        assert backend.inkey == ""
        assert ("[typed]", backend.handle_name) in backend.events
    finally:
        renderer.close(window)


@needs_display
def test_graphics_window_reports_mouse_and_keystrokes(qapp):
    from liberty_basic.wxgfx import WxGraphicsBackend

    backend = WxGraphicsBackend("canvas", 160, 120)
    try:
        canvas = backend.window.canvas
        backend.whens["leftbuttondown"] = "[down]"
        backend.whens["characterinput"] = "[typed]"

        event = wx.MouseEvent(wx.wxEVT_LEFT_DOWN)
        event.SetPosition(wx.Point(7, 9))
        canvas.mouse_button("leftbuttondown", event)
        assert (backend.mouse_x, backend.mouse_y) == (7.0, 9.0)
        assert ("[down]", "#graphics") in backend.events

        key = wx.KeyEvent(wx.wxEVT_CHAR)
        key.SetUnicodeKey(ord("z"))
        key.SetKeyCode(ord("z"))
        canvas.on_key(key)
        assert backend.inkey == "z"
    finally:
        backend.close()


@needs_display
def test_hbmp_returns_the_native_bitmap_handle(qapp, tmp_path):
    from liberty_basic.parser import parse
    from liberty_basic.runtime import Interpreter, ProgramIO
    from liberty_basic.wxgfx import WxGraphicsBackend, bitmap_handle

    path = tmp_path / "dot.bmp"
    write_bmp(path)

    class GfxIO(ProgramIO):
        def create_graphics(self, title, width, height, bitmap_path, window=None):
            return WxGraphicsBackend(title, width, height)

    io = GfxIO()
    interpreter = Interpreter(
        parse(
            f'loadbmp "dot", "{path}"\n'
            'open "t" for graphics as #g\n'
            'print hbmp("dot")\n'
            'print hbmp("dot")\n'
            "close #g\n"
        ),
        io,
    )
    interpreter.run()
    expected = bitmap_handle(path)
    assert interpreter.bitmap_handle("dot") == expected
    assert interpreter.bitmap_handle("dot") == expected
    assert io.get_text() == f"{expected}\n{expected}\n"
    if expected:
        assert expected > 0


@needs_display
def test_hwnd_gives_every_window_and_control_its_own_number(qapp):
    from liberty_basic.widgets import Control, Window
    from liberty_basic.wxwidgets import create_renderer, widget_for_handle

    window = Window("handles", "window", width=200, height=150)
    window.bind("main")
    button = window.add_control(Control("button", "main", "ok"))
    button.label = "OK"
    renderer = create_renderer(window)
    try:
        renderer.refresh(window)
        frame_handle = renderer.frame_handle(window)
        button_handle = renderer.control_handle("ok")
        assert frame_handle
        assert button_handle
        assert frame_handle != button_handle
        assert widget_for_handle(frame_handle) is renderer.frame
        assert widget_for_handle(button_handle) is renderer.widgets["ok"]
        assert renderer.frame_handle(window) == frame_handle
    finally:
        renderer.close(window)


@needs_display
def test_user32_calls_reach_the_windows_they_name(qapp):
    from liberty_basic.parser import parse
    from liberty_basic.runtime import Interpreter, ProgramIO
    from liberty_basic.wxwidgets import create_renderer

    class ShimIO(ProgramIO):
        def __init__(self):
            super().__init__()
            self.models = {}
            self.styles = {}

        def create_window(self, window):
            self.models[window.handle_base] = window
            renderer = create_renderer(window)
            original = renderer.close

            def close(target, renderer=renderer, original=original):
                if renderer.frame is not None:
                    self.styles[target.handle_base] = (
                        renderer.frame.GetWindowStyleFlag()
                    )
                return original(target)

            renderer.close = close
            return renderer

    source = """
    nomainwin
    WindowWidth = 200
    WindowHeight = 150
    button #main.ok, "Before", [done], UL, 10, 10, 100, 25
    open "shim" for window as #main
    hButton = hwnd(#main.ok)
    hWindow = hwnd(#main)
    calldll #user32, "SetWindowTextA", hButton as ulong, "After" as ptr, renamed as long
    calldll #user32, "GetSystemMenu", hWindow as ulong, 0 as ulong, sysmenu as ulong
    calldll #user32, "GetMenuItemID", sysmenu as ulong, 4 as ulong, item as ulong
    calldll #user32, "DeleteMenu", sysmenu as ulong, item as ulong, 0 as ulong, gone as long
    print renamed; " "; gone; " "; item
    close #main
    end
    [done]
    wait
    """
    io = ShimIO()
    Interpreter(parse(source), io).run()
    assert io.get_text() == "1 1 5\n"
    window = io.models["main"]
    assert window.controls["ok"].label == "After"
    assert not io.styles["main"] & wx.MAXIMIZE_BOX


@needs_display
def test_text_style_bits_from_the_extended_slots_apply(qapp):
    from liberty_basic.widgets import Control, Window
    from liberty_basic.wxwidgets import create_renderer

    window = Window("styles", "window", width=240, height=160)
    window.bind("main")
    memo = window.add_control(Control("textbox", "main", "memo"))
    memo.style_add = 0x00200000
    memo.style_add_ex = 0x0004
    renderer = create_renderer(window)
    try:
        renderer.refresh(window)
        style = renderer.widgets["memo"].GetWindowStyleFlag()
        assert style & wx.TE_MULTILINE
        assert style & wx.VSCROLL
    finally:
        renderer.close(window)


@needs_display
def test_a_widened_window_grows_its_panel_to_reveal_a_control_beyond_it(qapp):
    from liberty_basic import winui
    from liberty_basic.widgets import Control, Window
    from liberty_basic.wxwidgets import create_renderer, window_for_handle

    window = Window("resizes", "window", width=300, height=200)
    window.bind("main")
    aside = window.add_control(Control("listbox", "main", "aside"))
    aside.x, aside.y, aside.width, aside.height = 280, 10, 120, 80
    renderer = create_renderer(window)
    window.renderer = renderer
    try:
        renderer.refresh(window)
        panel = renderer.panel
        panel.SetSize(wx.Size(10, 10))
        renderer._fit_panel()
        assert panel.GetSize() == renderer.frame.GetClientSize()
        handle = renderer.frame_handle(window)
        assert window_for_handle(handle) is window
        winui.HANDLERS["setwindowpos"](
            [
                ("ulong", float(handle)),
                ("long", 0.0),
                ("long", 20.0),
                ("long", 30.0),
                ("long", 460.0),
                ("long", 300.0),
            ]
        )
        assert (window.width, window.height) == (460, 300)
        assert window.position == (20, 30)
        asked = renderer.frame.FromDIP(wx.Size(460, 300))
        assert panel.GetClientSize().width >= asked.width
        widget = renderer.widgets["aside"]
        position = widget.GetPosition()
        assert position.x + widget.GetSize().width <= panel.GetClientSize().width
    finally:
        renderer.close(window)


@needs_display
def test_a_graphics_window_builds_its_buttons_without_a_window_command(qapp):
    frame = ide.IdeFrame()
    try:
        frame.editor.SetText(
            '    nomainwin\n'
            '    button #calc.zero, " 0 ", [zero], LL, 5, -12\n'
            '    button #calc.plus, " + ", [plus], LL, 110, 100\n'
            '    WindowWidth = 150\n'
            '    WindowHeight = 280\n'
            '    open "Calculator" for graphics_nsb_nf as #calc\n'
            '    print #calc, "font helv 12"\n'
            '    wait\n'
            '[zero]\n    wait\n'
            '[plus]\n    wait\n'
        )
        frame.on_run(None)

        def drawn():
            if not frame.graphics:
                return False
            renderer = frame.graphics[0].renderer
            return renderer is not None and len(renderer.widgets) == 2

        assert wait_for(drawn)
        backend = frame.graphics[0]
        renderer = backend.renderer
        panel = renderer.panel
        assert backend.canvas is not None
        assert backend.canvas.GetParent() is panel
        client = panel.GetClientSize()
        for name in ("zero", "plus"):
            widget = renderer.widgets[name]
            assert widget.GetParent() is panel
            size = widget.GetSize()
            assert size.width > 0 and size.height > 0
            assert widget.IsShown()
            assert widget.GetPosition().y < client.height
            assert widget.GetPosition().y + size.height >= client.height - size.height
        frame.on_stop(None)
        assert wait_for(lambda: frame.worker is not None and not frame.worker.is_alive())
    finally:
        frame.Destroy()
