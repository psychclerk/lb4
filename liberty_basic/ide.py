"""A DPI aware wxPython IDE for the Liberty BASIC interpreter.

The IDE runs programs on a worker thread so the Stop button stays responsive,
marshals console output back to the GUI thread, and opens a real graphics window
for ``OPEN "title" FOR graphics``.
"""

from __future__ import annotations

import os
import sys
import threading
import time
import traceback

import wx
import wx.stc

from . import __version__
from .errors import LBError, LBStopped
from .graphics import GraphicsBackend
from .parser import parse
from .runtime import Interpreter, ProgramIO
from .graphics import COLORS as _COLORS
from .wxgfx import WxBitmapBackend, WxGraphicsBackend, bitmap_handle, call_in_main_thread

KEYWORDS = (
    "and call case close confirm dim do else elseif end exit for function global gosub goto if input "
    "let line loop mod next nomainwin not notice on open or print prompt randomize return select step "
    "stop sub then to until wait wend while"
)
FUNCTIONS = (
    "abs acs asn atn chr$ cos date$ eof exp fix hex$ input$ instr int left$ len log lower$ lcase$ mid$ "
    "pi rnd right$ sgn sin space$ sqr str$ string$ tan time$ timer trim$ ucase$ upper$ val word$ "
    "wordcount using"
)
GRAPHICS_WORDS = (
    "cls line box boxfilled circle circlefilled color backcolor size place flush down up trapclose "
    "fill set font getbmp"
)

EXAMPLE_TEXT = '''\
' Liberty BASIC 4 - graphics demo.  Press F5 to run.
nomainwin
WindowWidth = 520
WindowHeight = 400

open "Liberty BASIC demo" for graphics_nsb as #g
print #g, "trapclose [quit]"
print #g, "down"
print #g, "fill white"
print #g, "color darkblue"
print #g, "backcolor white"
print #g, "size 3"

for x = 20 to 480 step 40
    print #g, "line "; x; " 20 "; x; " 120"
next x

print #g, "color red"
print #g, "boxfilled 40 180 200 300"
print #g, "color darkgreen"
print #g, "circlefilled 330 240 60"
print #g, "color black"
print #g, "font "; chr$(34); "DejaVu Sans"; chr$(34); " 18 bold"
print #g, "place 40 350"
print #g, "\\Hello from Liberty BASIC"
print #g, "flush"

print "Drawing finished."
wait

[quit]
close #g
end
'''


def enable_dpi_awareness() -> None:
    """Opt into per monitor DPI awareness where the platform needs it."""
    if sys.platform.startswith("win"):
        import ctypes

        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
            return
        except Exception:
            pass
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass
    elif sys.platform == "darwin":
        try:
            from AppKit import NSApplication  # type: ignore

            NSApplication.sharedApplication()
        except Exception:
            pass


def style_id(name: str) -> int:
    """Scintilla merged PowerBasic into the Visual Basic lexer (STC_B_* names)."""
    for prefix in ("STC_B_", "STC_P_"):
        value = getattr(wx.stc, prefix + name, None)
        if value is not None:
            return int(value)
    return 0


class IdeIO(ProgramIO):
    """Marshals a running program's console and dialogs onto the GUI thread."""

    def __init__(self, frame: "IdeFrame"):
        super().__init__()
        self.frame = frame
        self.lock = threading.Lock()
        self.pending: list[str] = []
        self.scheduled = False

    def write(self, text: str) -> None:
        with self.lock:
            self.pending.append(text)
            if self.scheduled:
                return
            self.scheduled = True
        wx.CallAfter(self._flush)

    def _flush(self) -> None:
        with self.lock:
            text = "".join(self.pending)
            self.pending.clear()
            self.scheduled = False
        if text:
            self.frame.append_output(text)

    def read_line(self, prompt: str = "") -> str:
        self._flush()
        return self.frame.ask_string(prompt or "Input")

    def read_chars(self, count: int) -> str:
        return self.read_line("")[:count]

    def notice(self, message: str) -> None:
        self._flush()
        call_in_main_thread(lambda: self.frame.show_notice(message))

    def confirm(self, message: str) -> bool:
        self._flush()
        return self.frame.ask_confirm(message)

    def prompt(self, message: str) -> str:
        self._flush()
        return self.frame.ask_string(message)

    def create_graphics(
        self,
        title: str,
        width: int,
        height: int,
        bitmap_path: str | None,
        window: object | None = None,
    ) -> GraphicsBackend:
        if bitmap_path:
            return call_in_main_thread(lambda: WxBitmapBackend(bitmap_path, width, height))
        backend = WxGraphicsBackend(title, width, height, window)
        self.frame.register_graphics(backend)
        return backend

    def take_branch(self) -> str | None:
        return self.frame.take_branch()

    def pending_branch(self) -> bool:
        return any(backend.branches for backend in list(self.frame.graphics))

    def has_windows(self) -> bool:
        return any(backend.open for backend in list(self.frame.graphics))

    def get_text(self) -> str:
        return ""

    def clear_text(self) -> None:
        self._flush()
        wx.CallAfter(self.frame.output.SetValue, "")

    # ------------------------------------------------------------------ windows
    def create_window(self, window):  # noqa: ANN001 - Window model
        from .wxwidgets import create_renderer

        return call_in_main_thread(lambda: create_renderer(window))

    # ------------------------------------------------------------------ dialogs
    def file_dialog(self, title: str, template: str) -> str:
        def ask() -> str:
            wildcard = template or "*.*"
            with wx.FileDialog(
                self.frame,
                title or "Open",
                wildcard=wildcard,
                style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST,
            ) as dialog:
                if dialog.ShowModal() == wx.ID_OK:
                    return dialog.GetPath()
                return ""

        return call_in_main_thread(ask) or ""

    def color_dialog(self, start: str) -> str:
        def ask() -> str:
            from .widgets import Window as _Window  # noqa: F401 - keeps the import graph simple
            from .wxwidgets import wx_colour

            colour = wx_colour(start)
            data = wx.ColourData()
            if colour is not None:
                data.SetColour(colour)
            with wx.ColourDialog(self.frame, data) as dialog:
                if dialog.ShowModal() != wx.ID_OK:
                    return start
                chosen = dialog.GetColourData().GetColour()
                text = f"{chosen.Red()} {chosen.Green()} {chosen.Blue()}"
                for name, rgb in _COLOR_NAMES.items():
                    if rgb == (chosen.Red(), chosen.Green(), chosen.Blue()):
                        return f"{text} {name}"
                return text

        return call_in_main_thread(ask) or start

    def font_dialog(self, start: str) -> str:
        def ask() -> str:
            from .wxwidgets import parse_font

            data = wx.FontData()
            font = parse_font(start)
            if font is not None:
                data.SetInitialFont(font)
            with wx.FontDialog(self.frame, data) as dialog:
                if dialog.ShowModal() != wx.ID_OK:
                    return start
                chosen = dialog.GetFontData().GetChosenFont()
                parts = [chosen.GetFaceName().replace(" ", "_"), str(chosen.GetPointSize())]
                if chosen.GetStyle() == wx.FONTSTYLE_ITALIC:
                    parts.append("italic")
                if chosen.GetWeight() == wx.FONTWEIGHT_BOLD:
                    parts.append("bold")
                return " ".join(parts)

        return call_in_main_thread(ask) or start

    def printer_dialog(self) -> str:
        def ask() -> str:
            data = wx.PrintDialogData()
            with wx.PrintDialog(self.frame, data) as dialog:
                if dialog.ShowModal() != wx.ID_OK:
                    return ""
                self.print_copies = float(dialog.GetPrintDialogData().GetNoCopies() or 1)
                self.print_collate = 1.0 if dialog.GetPrintDialogData().GetCollate() else 0.0
                return "Default printer"

        return call_in_main_thread(ask) or ""

    def printer_write(self, text: str) -> None:
        def send() -> None:
            printer = _TextPrinter(text)
            printer.Print(self.frame)

        try:
            call_in_main_thread(send, timeout=30.0)
        except Exception:  # pragma: no cover - printing is best effort
            self.frame.show_notice(text)

    # ------------------------------------------------------------------ devices
    def display_size(self) -> tuple[int, int]:
        try:
            return wx.DisplaySize()
        except Exception:  # pragma: no cover - no display
            return (1024, 768)

    def beep(self) -> None:
        try:
            wx.Bell()
        except Exception:  # pragma: no cover
            pass

    def play_wave(self, path: str, mode: str = "") -> None:
        """PLAYWAVE, honouring the documented SYNC, ASYNC and LOOP modes."""
        if not path:
            self._stop_sound()
            return
        if mode == "loop":
            flags = wx.SOUND_ASYNC | getattr(wx, "SOUND_LOOP", 0)
        elif mode in ("async", "asynch"):
            flags = wx.SOUND_ASYNC
        else:
            flags = wx.SOUND_SYNC
        sync = flags == wx.SOUND_SYNC
        try:
            self._play_sound(path, flags, sync)
        except Exception:  # pragma: no cover - no audio device
            self.buffer.append(f"[cannot play {path}]\n")

    def _play_sound(self, path: str, flags: int, sync: bool) -> None:
        def play() -> None:
            self._stop_sound()
            if not hasattr(wx, "Sound"):
                return
            sound = wx.Sound(path)
            if not sound.IsOk():
                return
            self._sound = sound
            sound.Play(flags)

        call_in_main_thread(play, timeout=None if sync else 15.0)

    def _stop_sound(self) -> None:
        sound = getattr(self, "_sound", None)
        self._sound = None
        if sound is None:
            return
        try:
            sound.Stop()
        except Exception:  # pragma: no cover - already finished
            pass

    def play_midi(self, path: str) -> float:
        self._stop_sound()
        self.midi_started = None
        self.midi_length = 0.0
        if not path:
            return 0.0
        try:
            self._play_sound(path, wx.SOUND_ASYNC, False)
        except Exception:  # pragma: no cover - no audio device
            self.buffer.append(f"[cannot play {path}]\n")
            return 0.0
        self.midi_started = time.monotonic()
        self.midi_length = self._sound_length()
        return self.midi_length

    def _sound_length(self) -> float:
        sound = getattr(self, "_sound", None)
        length = getattr(sound, "GetLength", None)
        if length is None:
            return 0.0
        try:
            return float(length())
        except Exception:  # pragma: no cover - platform specific
            return 0.0

    def stop_midi(self) -> None:
        self._stop_sound()
        self.midi_started = None
        self.midi_length = 0.0

    def midi_position(self) -> float:
        """MIDIPOS(): how far playback has reached, in the same units as its length."""
        started = getattr(self, "midi_started", None)
        if started is None:
            return 0.0
        position = (time.monotonic() - started) * 1000.0
        length = getattr(self, "midi_length", 0.0)
        if length:
            return min(float(length), position)
        return position

    def bitmap_handle(self, source: object) -> int:
        return bitmap_handle(source)

    def set_cursor(self, shape: str) -> None:
        from .wxwidgets import CURSORS

        cursor = CURSORS.get(shape.lower(), wx.CURSOR_ARROW)
        try:
            self.frame.SetCursor(wx.Cursor(cursor))
        except Exception:  # pragma: no cover
            pass

    def set_title(self, title: str) -> None:
        wx.CallAfter(self.frame.SetTitle, title or "Liberty BASIC 4")

    def popup_menu(self, items: list[tuple[str, str]]) -> str | None:
        def ask() -> str | None:
            menu = wx.Menu()
            chosen: list[str] = []
            for text, handler in items:
                item = menu.Append(wx.ID_ANY, text)
                menu.Bind(
                    wx.EVT_MENU,
                    lambda event, name=handler: chosen.append(name),
                    item,
                )
            try:
                self.frame.PopupMenu(menu)
            finally:
                menu.Destroy()
            return chosen[0] if chosen else None

        return call_in_main_thread(ask)


class IdeFrame(wx.Frame):
    def __init__(self, parent: wx.Window | None = None):
        super().__init__(
            parent,
            title="Liberty BASIC 4 - Python/wxPython interpreter",
            size=wx.Size(1100, 760),
        )
        self.ID_RUN = wx.NewIdRef()
        self.ID_STOP = wx.NewIdRef()
        self.ID_CLEAR = wx.NewIdRef()
        self.ID_NEW = wx.NewIdRef()
        self.ID_OPEN = wx.NewIdRef()
        self.ID_SAVE = wx.NewIdRef()
        self.ID_SAVE_AS = wx.NewIdRef()
        self.ID_EXIT = wx.NewIdRef()
        self.ID_ABOUT = wx.NewIdRef()
        self.ID_HELP = wx.NewIdRef()
        self.ID_EXAMPLE = wx.NewIdRef()
        self.SetMinSize(self.FromDIP(wx.Size(720, 480)))
        self.path: str | None = None
        self.worker: threading.Thread | None = None
        self.interpreter: Interpreter | None = None
        self.stop_event: threading.Event | None = None
        self.graphics: list[WxGraphicsBackend] = []
        self.io = IdeIO(self)
        self._build_menu()
        self._build_toolbar()
        self._build_body()
        self._build_status()
        self.Bind(wx.EVT_CLOSE, self.on_close)
        if hasattr(wx, "EVT_DPI_CHANGED"):
            self.Bind(wx.EVT_DPI_CHANGED, self.on_dpi_changed)
        self.editor.SetText(EXAMPLE_TEXT)
        self.editor.EmptyUndoBuffer()
        self.editor.SetSavePoint()
        self._update_title()
        self.CentreOnScreen()

    # ---------------------------------------------------------------- widgets
    def _build_menu(self) -> None:
        menu_bar = wx.MenuBar()
        file_menu = wx.Menu()
        file_menu.Append(self.ID_NEW, "&New\tCtrl+N", "Start a new program")
        file_menu.Append(self.ID_OPEN, "&Open...\tCtrl+O", "Open a .bas file")
        file_menu.Append(self.ID_SAVE, "&Save\tCtrl+S", "Save the program")
        file_menu.Append(self.ID_SAVE_AS, "Save &as...", "Save under a new name")
        file_menu.AppendSeparator()
        file_menu.Append(self.ID_EXIT, "E&xit", "Quit the IDE")
        menu_bar.Append(file_menu, "&File")

        run_menu = wx.Menu()
        run_menu.Append(self.ID_RUN, "&Run\tF5", "Run the program")
        run_menu.Append(self.ID_STOP, "&Stop\tShift+F5", "Stop the running program")
        run_menu.Append(self.ID_CLEAR, "&Clear output\tCtrl+L", "Clear the output pane")
        menu_bar.Append(run_menu, "&Run")

        sample_menu = wx.Menu()
        sample_menu.Append(
            self.ID_EXAMPLE, "&Restore the demo program", "Load the built in demo"
        )
        menu_bar.Append(sample_menu, "&Samples")

        help_menu = wx.Menu()
        help_menu.Append(self.ID_HELP, "&Language help\tF1", "Show the supported language")
        help_menu.Append(self.ID_ABOUT, "&About", "About this interpreter")
        menu_bar.Append(help_menu, "&Help")
        self.SetMenuBar(menu_bar)

        self.Bind(wx.EVT_MENU, self.on_new, id=self.ID_NEW)
        self.Bind(wx.EVT_MENU, self.on_open, id=self.ID_OPEN)
        self.Bind(wx.EVT_MENU, self.on_save, id=self.ID_SAVE)
        self.Bind(wx.EVT_MENU, self.on_save_as, id=self.ID_SAVE_AS)
        self.Bind(wx.EVT_MENU, self.on_close, id=self.ID_EXIT)
        self.Bind(wx.EVT_MENU, self.on_run, id=self.ID_RUN)
        self.Bind(wx.EVT_MENU, self.on_stop, id=self.ID_STOP)
        self.Bind(wx.EVT_MENU, self.on_clear, id=self.ID_CLEAR)
        self.Bind(wx.EVT_MENU, self.on_example, id=self.ID_EXAMPLE)
        self.Bind(wx.EVT_MENU, self.on_help, id=self.ID_HELP)
        self.Bind(wx.EVT_MENU, self.on_about, id=self.ID_ABOUT)

    def _art(self, art_id, fallback=None):
        try:
            return wx.ArtProvider.GetBitmapBundle(
                art_id, wx.ART_TOOLBAR, self.FromDIP(wx.Size(16, 16))
            )
        except Exception:
            return wx.ArtProvider.GetBitmapBundle(
                fallback or wx.ART_EXECUTABLE_FILE,
                wx.ART_TOOLBAR,
                self.FromDIP(wx.Size(16, 16)),
            )

    def _build_toolbar(self) -> None:
        bar = self.CreateToolBar(wx.TB_HORIZONTAL | wx.TB_FLAT | wx.TB_TEXT)
        bar.SetToolBitmapSize(self.FromDIP(wx.Size(16, 16)))
        bar.AddTool(self.ID_NEW, "New", self._art(wx.ART_NEW), "New program")
        bar.AddTool(self.ID_OPEN, "Open", self._art(wx.ART_FILE_OPEN), "Open a program")
        bar.AddTool(self.ID_SAVE, "Save", self._art(wx.ART_FILE_SAVE), "Save the program")
        bar.AddSeparator()
        bar.AddTool(self.ID_RUN, "Run", self._art(wx.ART_EXECUTABLE_FILE), "Run (F5)")
        bar.AddTool(self.ID_STOP, "Stop", self._art(wx.ART_CROSS_MARK), "Stop (Shift+F5)")
        bar.AddSeparator()
        bar.AddTool(
            self.ID_CLEAR, "Clear", self._art(wx.ART_DELETE), "Clear the output pane"
        )
        bar.Realize()

    def _build_body(self) -> None:
        panel = wx.Panel(self)
        sizer = wx.BoxSizer(wx.VERTICAL)
        splitter = wx.SplitterWindow(panel, style=wx.SP_LIVE_UPDATE | wx.SP_3DSASH)
        splitter.SetMinimumPaneSize(self.FromDIP(80))

        self.editor = wx.stc.StyledTextCtrl(splitter, style=wx.BORDER_NONE)
        self.editor.SetLexer(wx.stc.STC_LEX_POWERBASIC)
        self.editor.SetKeyWords(0, KEYWORDS)
        self.editor.SetKeyWords(1, FUNCTIONS)
        self.editor.SetKeyWords(2, GRAPHICS_WORDS)
        self.editor.SetMarginType(0, wx.stc.STC_MARGIN_NUMBER)
        self.editor.SetScrollWidthTracking(True)
        self.editor.SetTabWidth(4)
        self.editor.SetUseTabs(False)
        self.editor.SetIndent(4)
        self.editor.Bind(wx.stc.EVT_STC_UPDATEUI, self.on_editor_update)
        self.editor.Bind(wx.stc.EVT_STC_CHARADDED, self.on_editor_char)

        self.notebook = wx.Notebook(splitter, style=wx.NB_BOTTOM)
        output_page = wx.Panel(self.notebook)
        output_sizer = wx.BoxSizer(wx.VERTICAL)
        self.output = wx.TextCtrl(
            output_page, style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_RICH2 | wx.TE_DONTWRAP
        )
        output_sizer.Add(self.output, 1, wx.EXPAND)
        output_page.SetSizer(output_sizer)
        self.notebook.AddPage(output_page, "Output")

        splitter.SplitHorizontally(self.editor, self.notebook, self.FromDIP(430))
        sizer.Add(splitter, 1, wx.EXPAND)
        panel.SetSizer(sizer)
        self._apply_metrics()

    def _build_status(self) -> None:
        self.CreateStatusBar(3)
        self.SetStatusWidths([-1, self.FromDIP(120), self.FromDIP(160)])
        self.SetStatusText("Ready", 0)

    def _apply_metrics(self) -> None:
        font = wx.Font(wx.FontInfo(11).Family(wx.FONTFAMILY_TELETYPE))
        self.editor.StyleSetFont(wx.stc.STC_STYLE_DEFAULT, font)
        self.editor.StyleClearAll()
        self.editor.SetMarginWidth(0, self.FromDIP(44))
        self.editor.StyleSetSize(wx.stc.STC_STYLE_LINENUMBER, 10)
        self.editor.StyleSetFont(wx.stc.STC_STYLE_LINENUMBER, font)
        self.editor.StyleSetForeground(style_id("DEFAULT"), wx.Colour(30, 30, 30))
        self.editor.StyleSetForeground(style_id("COMMENT"), wx.Colour(0, 128, 0))
        self.editor.StyleSetForeground(style_id("COMMENTLINE"), wx.Colour(0, 128, 0))
        self.editor.StyleSetForeground(style_id("NUMBER"), wx.Colour(150, 60, 0))
        self.editor.StyleSetForeground(style_id("STRING"), wx.Colour(160, 0, 0))
        self.editor.StyleSetForeground(style_id("KEYWORD"), wx.Colour(0, 0, 190))
        self.editor.StyleSetBold(style_id("KEYWORD"), True)
        self.editor.StyleSetForeground(style_id("KEYWORD2"), wx.Colour(120, 0, 120))
        self.editor.StyleSetForeground(style_id("KEYWORD3"), wx.Colour(0, 110, 110))
        self.editor.StyleSetForeground(style_id("OPERATOR"), wx.Colour(90, 90, 90))
        self.editor.Colourise(0, -1)

    def on_dpi_changed(self, event: wx.DPIChangedEvent) -> None:
        self.SetMinSize(self.FromDIP(wx.Size(720, 480)))
        self._apply_metrics()
        self.SetStatusWidths([-1, self.FromDIP(120), self.FromDIP(160)])
        event.Skip()

    # ------------------------------------------------------------------ editor
    def on_editor_update(self, event: wx.stc.StyledTextEvent) -> None:
        position = self.editor.GetCurrentPos()
        line = self.editor.LineFromPosition(position) + 1
        column = position - self.editor.PositionFromLine(line - 1) + 1
        self.SetStatusText(f"Ln {line}, Col {column}", 1)
        self.SetStatusText("Modified" if self.editor.GetModify() else "Saved", 2)
        event.Skip()

    def on_editor_char(self, event: wx.stc.StyledTextEvent) -> None:
        if event.GetKey() == 10 and self.editor.AutoCompActive():
            self.editor.AutoCompCancel()
        event.Skip()

    def _update_title(self) -> None:
        name = os.path.basename(self.path) if self.path else "untitled.bas"
        self.SetTitle(f"{name} - Liberty BASIC 4 IDE")

    # ---------------------------------------------------------------- file ops
    def on_new(self, event) -> None:
        self.editor.SetText("")
        self.path = None
        self._update_title()

    def on_open(self, event) -> None:
        with wx.FileDialog(
            self,
            "Open a Liberty BASIC program",
            wildcard="Liberty BASIC (*.bas)|*.bas|All files (*.*)|*.*",
            style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST,
        ) as dialog:
            if dialog.ShowModal() != wx.ID_OK:
                return
            self.load_path(dialog.GetPath())

    def load_path(self, path: str) -> None:
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as handle:
                self.editor.SetText(handle.read())
        except OSError as error:
            self.show_error(f"Cannot read {path}: {error}")
            return
        self.path = path
        self.editor.EmptyUndoBuffer()
        self.editor.SetSavePoint()
        self._update_title()

    def on_save(self, event) -> None:
        if not self.path:
            self.on_save_as(event)
            return
        self._write_file(self.path)

    def on_save_as(self, event) -> None:
        with wx.FileDialog(
            self,
            "Save the program",
            wildcard="Liberty BASIC (*.bas)|*.bas",
            style=wx.FD_SAVE | wx.FD_OVERWRITE_PROMPT,
        ) as dialog:
            if dialog.ShowModal() != wx.ID_OK:
                return
            self._write_file(dialog.GetPath())

    def _write_file(self, path: str) -> None:
        try:
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(self.editor.GetText())
        except OSError as error:
            self.show_error(f"Cannot write {path}: {error}")
            return
        self.path = path
        self.editor.SetSavePoint()
        self._update_title()
        self.SetStatusText(f"Saved {os.path.basename(path)}", 0)

    # -------------------------------------------------------------- run / stop
    def on_run(self, event) -> None:
        if self.worker is not None and self.worker.is_alive():
            return
        source = self.editor.GetText()
        self.output.SetValue("")
        self.notebook.SetSelection(0)
        self.SetStatusText("Running...", 0)
        self.stop_event = threading.Event()
        self.worker = threading.Thread(
            target=self._run_program, args=(source,), name="lb-program", daemon=True
        )
        self.worker.start()

    def on_stop(self, event) -> None:
        if self.stop_event is not None:
            self.stop_event.set()
            self.SetStatusText("Stopping...", 0)

    def _run_program(self, source: str) -> None:
        try:
            program = parse(source)
        except LBError as error:
            self.report_error(str(error), error.line)
            return
        interpreter = Interpreter(
            program,
            self.io,
            self.stop_event,
            program_dir=os.path.dirname(os.path.abspath(self.path)) if self.path else None,
        )
        self.interpreter = interpreter
        try:
            interpreter.run()
        except LBStopped:
            wx.CallAfter(self.append_output, "\nStopped.\n")
            self.report_status("Stopped")
        except LBError as error:
            self.report_error(str(error), error.line)
        except Exception:  # noqa: BLE001 - show unexpected failures in the pane
            self.report_error("internal error:\n" + traceback.format_exc(), None)
        else:
            self.report_status("Finished")
        finally:
            self.interpreter = None
            self.report_finished()

    def report_error(self, message: str, line: int | None) -> None:
        wx.CallAfter(self._show_error_in_ui, message, line)

    def _show_error_in_ui(self, message: str, line: int | None) -> None:
        text = self.output.GetValue()
        self.append_output(("" if text.endswith("\n") or not text else "\n") + message + "\n")
        self.notebook.SetSelection(0)
        self.SetStatusText(message.splitlines()[0][:80], 0)
        if line:
            index = max(0, line - 1)
            self.editor.GotoLine(index)
            self.editor.MarkerDeleteAll(0)
            self.editor.MarkerAdd(index, 0)
            self.editor.SetFocus()

    def report_status(self, text: str) -> None:
        wx.CallAfter(self.SetStatusText, text, 0)

    def report_finished(self) -> None:
        wx.CallAfter(self._after_run)

    def _after_run(self) -> None:
        self.graphics.clear()
        self.SetStatusText("Ready", 0)
        self.SetStatusText("Modified" if self.editor.GetModify() else "Saved", 2)

    # ------------------------------------------------------------------- output
    def append_output(self, text: str) -> None:
        self.output.AppendText(text)
        self.output.ShowPosition(self.output.GetLastPosition())

    def on_clear(self, event) -> None:
        self.output.SetValue("")

    def show_error(self, message: str) -> None:
        with wx.MessageDialog(self, message, "Liberty BASIC", wx.OK | wx.ICON_ERROR) as box:
            box.ShowModal()

    def show_notice(self, message: str) -> None:
        from .widgets import message_parts

        title, text = message_parts(message, "Notice")
        with wx.MessageDialog(self, text, title, wx.OK | wx.ICON_INFORMATION) as box:
            box.ShowModal()

    def ask_string(self, prompt: str) -> str:
        def ask() -> str:
            with wx.TextEntryDialog(self, prompt, "Input") as dialog:
                if dialog.ShowModal() == wx.ID_OK:
                    return dialog.GetValue()
                return ""

        return call_in_main_thread(ask) or ""

    def ask_confirm(self, prompt: str) -> bool:
        def ask() -> bool:
            with wx.MessageDialog(
                self, prompt, "Confirm", wx.YES_NO | wx.ICON_QUESTION
            ) as box:
                return box.ShowModal() == wx.ID_YES

        return bool(call_in_main_thread(ask))

    # ---------------------------------------------------------------- graphics
    def register_graphics(self, backend: WxGraphicsBackend) -> None:
        self.graphics.append(backend)

    def take_branch(self) -> str | None:
        for backend in list(self.graphics):
            label = backend.take_branch()
            if label:
                return label
        return None

    # ----------------------------------------------------------------- samples
    def on_example(self, event) -> None:
        self.editor.SetText(EXAMPLE_TEXT)
        self.path = None
        self._update_title()

    def on_help(self, event) -> None:
        from .help_text import LANGUAGE_HELP

        with wx.Dialog(
            self,
            title="Liberty BASIC 4 - supported language",
            size=self.FromDIP(wx.Size(760, 620)),
        ) as dialog:
            text = wx.TextCtrl(dialog, style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_RICH2)
            text.SetFont(wx.Font(wx.FontInfo(10).Family(wx.FONTFAMILY_TELETYPE)))
            text.SetValue(LANGUAGE_HELP)
            sizer = wx.BoxSizer(wx.VERTICAL)
            sizer.Add(text, 1, wx.EXPAND | wx.ALL, self.FromDIP(6))
            dialog.SetSizer(sizer)
            dialog.CentreOnParent()
            dialog.ShowModal()

    def on_about(self, event) -> None:
        message = (
            f"Liberty BASIC 4 interpreter {__version__}\n"
            f"wxPython {wx.version()}\n"
            "A Python implementation of the Liberty BASIC 4 language, its graphics\n"
            "command language and its file handling."
        )
        with wx.MessageDialog(self, message, "About", wx.OK | wx.ICON_INFORMATION) as box:
            box.ShowModal()

    # -------------------------------------------------------------------- close
    def on_close(self, event) -> None:
        if self.stop_event is not None:
            self.stop_event.set()
        if self.worker is not None and self.worker.is_alive():
            self.worker.join(1.0)
        for backend in list(self.graphics):
            try:
                backend.close()
            except Exception:
                pass
        self.graphics.clear()
        event.Skip()


_COLOR_NAMES = {name: rgb for name, rgb in _COLORS.items()}


class _TextPrinter(wx.Printout):
    """Prints the LPRINT buffer, one line of text per line on the page."""

    def __init__(self, text: str):
        super().__init__()
        self.lines = text.split("\n")
        self.lines_per_page = 60

    def page_count(self) -> int:
        return max(1, (len(self.lines) + self.lines_per_page - 1) // self.lines_per_page)

    def OnPrintPage(self, page: int) -> bool:  # noqa: N802 - wx API
        dc = self.GetDC()
        if dc is None:
            return False
        dc.SetFont(wx.Font(wx.FontInfo(10).Family(wx.FONTFAMILY_TELETYPE)))
        start = (page - 1) * self.lines_per_page
        lines = self.lines[start : start + self.lines_per_page]
        for offset, line in enumerate(lines):
            dc.DrawText(line, self.FromDIP(20), self.FromDIP(20 + offset * 14))
        return True

    def HasPage(self, page: int) -> bool:  # noqa: N802 - wx API
        return page <= self.page_count()

    def GetPageInfo(self):  # noqa: N802 - wx API
        return (1, self.page_count(), 1, self.page_count())


class LbIdeApp(wx.App):
    def __init__(self) -> None:
        super().__init__(False)


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    enable_dpi_awareness()
    app = LbIdeApp()
    frame = IdeFrame()
    for argument in argv:
        if os.path.isfile(argument):
            frame.load_path(argument)
    frame.Show()
    app.SetTopWindow(frame)
    app.MainLoop()
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
