"""wxPython renderer for Liberty BASIC windows, dialogs and controls.

The :class:`~liberty_basic.widgets.Window` model owns all state; this module
only mirrors it on screen and reports user actions back through the model, so a
program behaves the same with or without a display.
"""

from __future__ import annotations

import wx

from .graphics import COLORS, Command, GraphicState, GraphicsBackend, NullGraphics
from .widgets import Control, Window, WindowRenderer, place_control

TEXT_STYLE_BITS = (
    (0x0001, wx.TE_CENTRE),
    (0x0002, wx.TE_RIGHT),
    (0x0020, wx.TE_PASSWORD),
    (0x0800, wx.TE_READONLY),
    (0x0004, wx.TE_MULTILINE),
    (0x0008, 0),
    (0x0020_0000, wx.VSCROLL),
)

TEXT_BITS_KEPT = 0x0001 | 0x0002 | 0x0020 | 0x0800 | 0x0004 | 0x0020_0000

FRAME_STYLE_BITS = (
    (0x00C00000, wx.CAPTION),
    (0x00080000, wx.SYSTEM_MENU),
    (0x00040000, wx.RESIZE_BORDER),
    (0x00020000, wx.MINIMIZE_BOX),
    (0x00010000, wx.MAXIMIZE_BOX),
)

_WS_POPUP = 0x80000000

CURSORS = {
    "normal": wx.CURSOR_ARROW,
    "arrow": wx.CURSOR_ARROW,
    "crosshair": wx.CURSOR_CROSS,
    "hourglass": wx.CURSOR_WAIT,
    "text": wx.CURSOR_IBEAM,
}


_NATIVE_HANDLES: dict[int, wx.Window] = {}
_HANDLE_CONTROLS: dict[int, tuple[object, object]] = {}
_FIRST_SPARE_HANDLE = 0x7F00_0000


def register_handle(widget: wx.Window, window: object = None, control: object = None) -> int:
    """The number HWND() reports for a widget, and CALLDLL can hand back.

    The platform handle (an ``HWND`` on Windows, an X11 window id on GTK) is used
    where it exists and is unique.  Some ports report 0, or report one number for
    a whole window and its children, so a spare number is handed out instead: a
    Liberty BASIC program only needs the number it passed to CALLDLL to come back
    to the same widget.
    """
    if window is not None:
        widget._lb_window = window
    known = getattr(widget, "_lb_handle", 0)
    if known:
        _NATIVE_HANDLES[known] = widget
        return known
    try:
        value = int(widget.GetHandle() or 0)
    except Exception:  # pragma: no cover - platform specific
        value = 0
    if not value or (value in _NATIVE_HANDLES and _NATIVE_HANDLES[value] is not widget):
        value = _FIRST_SPARE_HANDLE
        while value in _NATIVE_HANDLES:
            value += 8
    widget._lb_handle = value
    _NATIVE_HANDLES[value] = widget
    if control is not None:
        _HANDLE_CONTROLS[value] = (window, control)
    return value


def control_for_handle(value: object) -> tuple[object, object] | None:
    """The window model and control a CALLDLL handle belongs to, if any."""
    try:
        return _HANDLE_CONTROLS.get(int(float(value)))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


def widget_for_handle(value: object) -> wx.Window | None:
    """The widget a CALLDLL was handed, as HWND() reported it."""
    try:
        return _NATIVE_HANDLES.get(int(float(value)))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


def window_for_handle(value: object) -> object | None:
    """The window model a CALLDLL handle belongs to, when it is the window itself."""
    widget = widget_for_handle(value)
    if widget is None:
        return None
    return getattr(widget, "_lb_window", None)


def forget_handle(value: object) -> None:
    try:
        key = int(float(value))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return
    _NATIVE_HANDLES.pop(key, None)
    _HANDLE_CONTROLS.pop(key, None)


def forget_widget(widget: wx.Window) -> None:
    """Drop a window and its children from the handle table."""
    try:
        for child in widget.GetChildren():
            forget_widget(child)
    except Exception:  # pragma: no cover - already destroyed
        pass
    known = getattr(widget, "_lb_handle", 0)
    if known:
        forget_handle(known)
        widget._lb_handle = 0


def wx_colour(name: str, default: wx.Colour | None = None) -> wx.Colour | None:
    text = (name or "").strip().lower()
    if not text:
        return default
    if text in ("buttonface", "default"):
        return wx.SystemSettings.GetColour(wx.SYS_COLOUR_BTNFACE)
    if text in COLORS:
        rgb = COLORS[text]
        return wx.Colour(rgb[0], rgb[1], rgb[2])
    parts = text.replace(",", " ").split()
    if len(parts) == 3:
        try:
            red, green, blue = (int(float(part)) for part in parts)
            return wx.Colour(red, green, blue)
        except ValueError:
            return default
    return default


def parse_font(spec: str) -> wx.Font | None:
    words = (spec or "").split()
    if not words:
        return None
    face = words[0].replace("_", " ")
    size = 10.0
    bold = italic = False
    pixels = None
    numbers: list[float] = []
    for word in words[1:]:
        lowered = word.lower()
        if lowered == "bold":
            bold = True
        elif lowered == "italic":
            italic = True
        else:
            try:
                numbers.append(float(word))
            except ValueError:
                continue
    if numbers:
        if len(numbers) >= 2:
            pixels = numbers[1]
        else:
            size = numbers[0]
    if pixels:
        info = wx.FontInfo(int(round(pixels))).FaceName(face).PixelSize()
    else:
        info = wx.FontInfo(max(1, int(round(size)))).FaceName(face)
    if bold:
        info = info.Bold()
    if italic:
        info = info.Italic()
    return wx.Font(info)


class WxPanelBackend(GraphicsBackend):
    """Graphics surface of a ``graphicbox`` control."""

    live = True

    def __init__(self, title: str, width: int, height: int):
        super().__init__(title, width, height)
        self.commands: list[Command] = []
        self.panel: "GraphicBoxPanel | None" = None

    def set_focus(self) -> None:
        panel = self.panel
        if panel is not None:
            try:
                panel.SetFocus()
            except RuntimeError:  # pragma: no cover - panel already gone
                pass

    def bitmap_handle(self, name: str) -> int:
        from .wxgfx import bitmap_handle

        return bitmap_handle(self.bitmaps.get(str(name).lower(), name))

    def apply(self, command: Command) -> None:
        self.commands.append(command)
        super().apply(command)

    def clear(self) -> None:
        pass

    def draw(self, command: Command) -> None:
        pass

    def flush(self) -> None:
        if self.panel is not None:
            wx.CallAfter(self.panel.Refresh, False)


class GraphicBoxPanel(wx.Panel):
    def __init__(self, parent: wx.Window, backend: WxPanelBackend, scale: float = 1.0):
        super().__init__(parent, style=wx.FULL_REPAINT_ON_RESIZE | wx.WANTS_CHARS)
        self.backend = backend
        backend.panel = self
        self.SetBackgroundStyle(wx.BG_STYLE_PAINT)
        self.Bind(wx.EVT_PAINT, self.on_paint)
        self.Bind(wx.EVT_LEFT_DOWN, lambda event: self.mouse_button("leftbuttondown", event))
        self.Bind(wx.EVT_LEFT_UP, lambda event: self.mouse_button("leftbuttonup", event))
        self.Bind(wx.EVT_RIGHT_DOWN, lambda event: self.mouse_button("rightbuttondown", event))
        self.Bind(wx.EVT_RIGHT_UP, lambda event: self.mouse_button("rightbuttonup", event))
        self.Bind(wx.EVT_MOTION, self.on_motion)
        self.Bind(wx.EVT_CHAR, self.on_key)
        self.Bind(wx.EVT_KEY_DOWN, self.on_key)

    def fire(self, name: str) -> None:
        handler = self.backend.whens.get(name)
        if handler:
            self.backend.fire(handler)

    def mouse_button(self, name: str, event: wx.MouseEvent) -> None:
        self.SetFocus()
        self.note_mouse(event)
        self.fire(name)

    def note_mouse(self, event: wx.MouseEvent) -> None:
        position = event.GetPosition()
        self.backend.note_mouse(position.x, position.y)

    def on_motion(self, event: wx.MouseEvent) -> None:
        self.note_mouse(event)
        self.fire("leftbuttonmove" if event.LeftIsDown() else "mousemove")

    def on_key(self, event: wx.KeyEvent) -> None:
        self.note_key(event)
        self.fire("characterinput")
        event.Skip()

    def note_key(self, event: wx.KeyEvent) -> None:
        from .wxgfx import key_text

        self.backend.note_key(key_text(event))

    def on_paint(self, event: wx.PaintEvent) -> None:
        from .wxgfx import render, render_sprites

        dc = wx.AutoBufferedPaintDC(self)
        size = self.GetClientSize()
        commands = list(self.backend.commands)
        scale = self.GetDPIScaleFactor()
        try:
            render(
                dc,
                commands,
                GraphicState(width=size.width, height=size.height),
                scale,
                size.width,
                size.height,
                self.backend.bitmaps,
            )
            render_sprites(dc, self.backend, scale)
        except Exception:  # pragma: no cover - never break the paint loop
            pass


class WxWindowRenderer(WindowRenderer):
    """Draws a :class:`Window` with native wx controls."""

    def __init__(self, window: Window):
        self.window = window
        self.frame: wx.Frame | None = None
        self.panel: wx.Panel | None = None
        self.widgets: dict[str, wx.Window] = {}
        self.drawing: dict[str, wx.Window] = {}
        self.text: wx.TextCtrl | None = None
        self.menus: list[wx.Menu] = []
        self.syncing = False
        self.clipboard = ""

    def control_handle(self, name: str) -> int:
        widget = self.widgets.get(name.lower())
        if widget is None:
            return 0
        return register_handle(widget, self.window)

    def frame_handle(self, window: Window) -> int:
        if self.frame is not None and not getattr(window, "native_handle", 0):
            window.native_handle = register_handle(self.frame, window)
        return int(getattr(window, "native_handle", 0) or 0)

    def create_graphicbox(self, window: Window, control: Control) -> GraphicsBackend:
        return WxPanelBackend(
            f"{window.title} {control.name}", control.width, control.height
        )

    # ------------------------------------------------------------------ build
    def ensure_built(self) -> None:
        from .wxgfx import call_in_main_thread

        call_in_main_thread(self._ensure)

    def _ensure(self) -> None:
        if self.frame is None:
            self._build()

    def _frame_style(self) -> int:
        style = wx.DEFAULT_FRAME_STYLE
        marker = (self.window.style or "").lower()
        parts = [part for part in marker.split("_") if part]
        if "popup" in parts:
            style = wx.BORDER_NONE
        if "nf" in parts:
            style &= ~wx.RESIZE_BORDER
            style &= ~wx.MAXIMIZE_BOX
        if self.window.kind == "dialog":
            style &= ~wx.MINIMIZE_BOX
            style &= ~wx.MAXIMIZE_BOX
        if self.window.style_add & _WS_POPUP:
            style &= ~wx.DEFAULT_FRAME_STYLE
        for bit, wxflag in FRAME_STYLE_BITS:
            if self.window.style_add & bit:
                style |= wxflag
            if self.window.style_remove & bit:
                style &= ~wxflag
        if self.window.position is None:
            self.window.position = None
        return style

    def _build(self) -> None:
        width = max(80, int(self.window.width))
        height = max(60, int(self.window.height))
        if "fs" in (self.window.style or "").lower().split("_"):
            width, height = wx.DisplaySize()
        self.frame = wx.Frame(None, title=self.window.title or "Liberty BASIC", style=self._frame_style())
        self.frame.SetClientSize(self.frame.FromDIP(wx.Size(width, height)))
        if self.window.position:
            self.frame.Move(self.frame.FromDIP(wx.Point(*self.window.position)))
        background = wx_colour(self.window.background, None)
        foreground = wx_colour(self.window.foreground, None)
        self.panel = wx.Panel(self.frame)
        self.panel.SetSize(self.frame.GetClientSize())
        if background is not None:
            self.panel.SetBackgroundColour(background)
        self.frame.Bind(wx.EVT_CLOSE, self._on_close)
        self.frame.Bind(wx.EVT_SIZE, self._on_size)
        self.frame.Bind(wx.EVT_CHAR_HOOK, self._on_char_hook)
        if self.window.kind == "text":
            self._build_text_window(foreground)
        else:
            self._build_menus()
        if self.window.font:
            font = parse_font(self.window.font)
            if font is not None:
                for widget in list(self.widgets.values()) + ([self.text] if self.text else []):
                    try:
                        widget.SetFont(font)
                    except Exception:
                        pass
        self.frame.Layout()
        self.frame.Show()
        self.window.native_handle = register_handle(self.frame, self.window)

    def _build_text_window(self, foreground: wx.Colour | None) -> None:
        control = self.window.controls.get("")
        style = wx.TE_MULTILINE | wx.TE_RICH2 | wx.TE_PROCESS_ENTER
        if control is not None:
            style = self._text_style(control, style)
        self.text = wx.TextCtrl(self.panel, style=style)
        if foreground is not None:
            self.text.SetForegroundColour(foreground)
        self.text.Bind(wx.EVT_TEXT, self._on_text_changed)
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(self.text, 1, wx.EXPAND)
        self.panel.SetSizer(sizer)
        self.widgets[""] = self.text
        register_handle(self.text, self.window, self.window.controls.get(""))

    def _build_menus(self) -> None:
        if not self.window.menus:
            return
        bar = wx.MenuBar()
        for title, items in self.window.menus:
            menu = wx.Menu()
            for text, handler in items:
                if text == "|":
                    menu.AppendSeparator()
                    continue
                item = menu.Append(wx.ID_ANY, text)
                if handler:
                    self.frame.Bind(
                        wx.EVT_MENU,
                        lambda event, name=handler: self.window.fire(
                            name, f"#{self.window.handle_base}"
                        ),
                        item,
                    )
            bar.Append(menu, title)
            self.menus.append(menu)
        if self.menus:
            self.frame.SetMenuBar(bar)

    def _build_control(self, control: Control, foreground: wx.Colour | None) -> None:
        parent = self.panel
        position = self._placement(control)
        if control.width or control.height:
            size = self.frame.FromDIP(
                wx.Size(max(1, control.width), max(1, control.height))
            )
        else:
            size = wx.DefaultSize
        widget: wx.Window | None = None
        kind = control.kind
        if kind == "button":
            widget = wx.Button(
                parent,
                label=control.label,
                pos=position,
                size=size,
                style=self._button_style(control),
            )
            widget.Bind(wx.EVT_BUTTON, lambda event, name=control.name: self.window.click(name))
        elif kind == "bmpbutton":
            widget = wx.Button(parent, label=control.label, pos=position, size=size)
            self._apply_bitmap(control)
            widget.Bind(wx.EVT_BUTTON, lambda event, name=control.name: self.window.click(name))
        elif kind == "checkbox":
            widget = wx.CheckBox(parent, label=control.label, pos=position, size=size)
            widget.SetValue(control.checked)
            widget.Bind(wx.EVT_CHECKBOX, lambda event, name=control.name: self.window.click(name))
        elif kind == "radiobutton":
            widget = wx.RadioButton(parent, label=control.label, pos=position, size=size)
            widget.SetValue(control.checked)
            widget.Bind(
                wx.EVT_RADIOBUTTON, lambda event, name=control.name: self.window.click(name)
            )
        elif kind == "groupbox":
            widget = wx.StaticBox(parent, label=control.label, pos=position, size=size)
        elif kind == "statictext":
            widget = wx.StaticText(
                parent,
                label=control.label,
                pos=position,
                size=size,
                style=self._label_style(control),
            )
        elif kind == "textbox":
            widget = wx.TextCtrl(
                parent,
                value=control.text,
                pos=position,
                size=size,
                style=self._text_style(control, 0),
            )
            widget.Bind(wx.EVT_TEXT, lambda event, name=control.name: self._on_text_changed_name(name))
        elif kind == "texteditor":
            widget = wx.TextCtrl(
                parent,
                value=control.text,
                pos=position,
                size=size,
                style=self._text_style(control, wx.TE_MULTILINE | wx.TE_RICH2),
            )
            widget.Bind(wx.EVT_TEXT, lambda event, name=control.name: self._on_text_changed_name(name))
        elif kind == "listbox":
            widget = wx.ListBox(
                parent,
                choices=control.items,
                pos=position,
                size=size,
                style=wx.LB_SORT if control.has_style(0x0002) else 0,
            )
            if 1 <= control.selected <= len(control.items):
                widget.SetSelection(control.selected - 1)
            widget.Bind(
                wx.EVT_LISTBOX,
                lambda event, name=control.name, box=widget: self._on_list(
                    name, box.GetSelection() + 1
                ),
            )
        elif kind == "combobox":
            widget = wx.ComboBox(
                parent,
                value=control.text,
                choices=control.items,
                pos=position,
                size=size,
                style=wx.CB_DROPDOWN,
            )
            widget.Bind(
                wx.EVT_COMBOBOX,
                lambda event, name=control.name, box=widget: self._on_list(
                    name, box.GetSelection() + 1
                ),
            )
        elif kind == "graphicbox":
            backend = control.graphics
            if backend is None:
                backend = WxPanelBackend(f"{self.window.title} {control.name}", control.width, control.height)
                control.graphics = backend
            widget = GraphicBoxPanel(parent, backend)  # type: ignore[arg-type]
            widget.SetPosition(position)
            widget.SetSize(size)
            self.drawing[control.name] = widget
        if widget is None:
            return
        if control.background:
            colour = wx_colour(control.background)
            if colour is not None and kind in ("textbox", "texteditor", "listbox", "combobox"):
                widget.SetBackgroundColour(colour)
        if foreground is not None and kind in ("groupbox", "statictext", "checkbox", "radiobutton"):
            widget.SetForegroundColour(foreground)
        if control.font:
            font = parse_font(control.font)
            if font is not None:
                widget.SetFont(font)
        widget.Show(control.visible)
        widget.Enable(control.enabled)
        self.widgets[control.name] = widget
        register_handle(widget, self.window, control)
        self._raise_over_canvas()
        anchored = (control.corner or "ul").lower() != "ul"
        if anchored and not (control.width or control.height):
            self._adopt_size(control, widget)

    def _adopt_size(self, control: Control, widget: wx.Window) -> None:
        """Take the platform's size for a control the program left unsized.

        A UR, LL or LR position is measured from an edge, so the control needs
        its real size to land where Liberty BASIC puts it.
        """
        size = widget.GetBestSize()
        if size.width <= 1 or size.height <= 1:
            size = widget.GetSize()
        factor = self.frame.GetDPIScaleFactor() if self.frame is not None else 1.0
        width = max(1, int(round(size.width / (factor or 1.0))))
        height = max(1, int(round(size.height / (factor or 1.0))))
        control.width, control.height = width, height
        widget.SetSize(self.frame.FromDIP(wx.Size(width, height)))
        widget.SetPosition(self._placement(control))

    def _client_units(self) -> tuple[int, int]:
        """The panel's client area in window units, which positions are in."""
        client = self.panel.GetClientSize() if self.panel is not None else wx.Size(320, 240)
        factor = self.frame.GetDPIScaleFactor() if self.frame is not None else 1.0
        return (
            int(round(client.width / (factor or 1.0))),
            int(round(client.height / (factor or 1.0))),
        )

    def _placement(self, control: Control) -> wx.Point:
        client_width, client_height = self._client_units()
        x, y = place_control(
            control.corner,
            control.x,
            control.y,
            control.width,
            control.height,
            client_width,
            client_height,
        )
        return self.frame.FromDIP(wx.Point(int(x), int(y)))

    def _apply_bitmap(self, control: Control) -> None:
        widget = self.widgets.get(control.name)
        if not isinstance(widget, wx.Button):
            return
        name = (control.image or control.source or "").lower()
        source = self.window.bitmaps.get(name, control.source)
        factor = self.frame.GetDPIScaleFactor() if self.frame is not None else 1.0
        bitmap = button_bitmap(source, factor)
        if bitmap is not None:
            widget.SetBitmap(bitmap)
            widget.SetLabel("")

    # ------------------------------------------------------------------- sync
    def sync_window(self, window: Window) -> None:
        self.sync_all()

    def sync_all(self) -> None:
        from .wxgfx import call_in_main_thread

        call_in_main_thread(self._sync_all)

    def _sync_all(self) -> None:
        self._ensure()
        if self.window.menus and not self.menus:
            self._build_menus()
        for control in self.window.controls.values():
            self._sync(control)
        if self.text is not None:
            control = self.window.controls.get("")
            if control is not None:
                self._sync_text(self.text, control)
        self._raise_over_canvas()
        self.frame.Refresh()

    def _raise_over_canvas(self) -> None:
        """Keep the controls above the canvas a graphics window draws on."""
        if self.window.kind != "graphics":
            return
        for widget in self.widgets.values():
            widget.Raise()

    def sync_control(self, window: Window, control: Control) -> None:
        from .wxgfx import call_in_main_thread

        call_in_main_thread(lambda: self._sync(control))

    def _sync(self, control: Control) -> None:
        self._ensure()
        widget = self.widgets.get(control.name)
        if widget is None:
            self._build_control(control, None)
            widget = self.widgets.get(control.name)
        if widget is None:
            return
        kind = control.kind
        self.syncing = True
        try:
            if kind in ("button", "groupbox", "statictext"):
                widget.SetLabel(control.label)
            elif kind == "bmpbutton":
                widget.SetLabel(control.label)
                self._apply_bitmap(control)
            elif kind in ("checkbox", "radiobutton"):
                widget.SetLabel(control.label)
                widget.SetValue(control.checked)
            elif kind in ("textbox", "texteditor"):
                self._sync_text(widget, control)
            elif kind == "listbox":
                box: wx.ListBox = widget  # type: ignore[assignment]
                if list(box.GetItems()) != control.items:
                    box.Set(control.items)
                if 1 <= control.selected <= len(control.items):
                    box.SetSelection(control.selected - 1)
                else:
                    box.SetSelection(wx.NOT_FOUND)
            elif kind == "combobox":
                box: wx.ComboBox = widget  # type: ignore[assignment]
                if list(box.GetItems()) != control.items:
                    box.Set(control.items)
                box.SetValue(control.text)
                if 1 <= control.selected <= len(control.items):
                    box.SetSelection(control.selected - 1)
            elif kind == "graphicbox":
                widget.Refresh(False)
        finally:
            self.syncing = False
        widget.Enable(control.enabled)
        widget.Show(control.visible)
        if control.font:
            font = parse_font(control.font)
            if font is not None:
                widget.SetFont(font)
        if kind in ("textbox", "texteditor", "listbox", "combobox") and control.background:
            colour = wx_colour(control.background)
            if colour is not None:
                widget.SetBackgroundColour(colour)
        if control.x or control.y or control.width or control.height:
            position = self._placement(control)
            if widget.GetPosition() != position:
                widget.SetPosition(position)
            if control.width or control.height:
                size = self.frame.FromDIP(
                    wx.Size(max(1, control.width), max(1, control.height))
                )
                if widget.GetSize() != size:
                    widget.SetSize(size)

    @staticmethod
    def _label_style(control: Control) -> int:
        style = 0
        if control.has_style(0x0001):
            style |= wx.ALIGN_CENTRE_HORIZONTAL
        elif control.has_style(0x0002):
            style |= wx.ALIGN_RIGHT
        return style

    @staticmethod
    def _button_style(control: Control) -> int:
        style = 0
        if control.has_style(0x0100):
            style |= wx.BU_LEFT
        elif control.has_style(0x0200):
            style |= wx.BU_RIGHT
        return style

    def _text_style(self, control: Control, base: int) -> int:
        style = base
        added = control.added_styles()
        removed = control.removed_styles()
        for bit, wxflag in TEXT_STYLE_BITS:
            if bit & TEXT_BITS_KEPT:
                if bit & added:
                    style |= wxflag
                elif bit & removed:
                    style &= ~wxflag
        return style

    def _sync_text(self, widget: wx.TextCtrl, control: Control) -> None:
        if widget.GetValue() != control.text:
            position = control.caret
            widget.ChangeValue(control.text)
            try:
                widget.SetInsertionPoint(min(position, len(control.text)))
            except Exception:
                pass
        if control.selection:
            start, end = control.selection
            try:
                widget.SetSelection(start, end)
            except Exception:
                pass

    def focus(self, window: Window, control: Control) -> None:
        from .wxgfx import call_in_main_thread

        def apply() -> None:
            self._ensure()
            widget = self.widgets.get(control.name)
            if widget is None and self.frame is not None:
                widget = self.frame
            if widget is not None:
                widget.SetFocus()

        call_in_main_thread(apply)

    def refresh(self, window: Window) -> None:
        from .wxgfx import call_in_main_thread

        def apply() -> None:
            self._sync_all()
            if self.frame is not None:
                self._fit_panel()
                self.frame.Layout()

        call_in_main_thread(apply)

    def close(self, window: Window) -> None:
        from .wxgfx import call_in_main_thread

        def apply() -> None:
            if self.frame is not None:
                frame, self.frame = self.frame, None
                forget_widget(frame)
                try:
                    frame.Destroy()
                except RuntimeError:
                    pass

        call_in_main_thread(apply)

    def clipboard(self, text: str | None = None) -> str:
        if text is not None:
            self.clipboard = text
            do = wx.TheClipboard.Open()
            if do:
                try:
                    wx.TheClipboard.SetData(wx.TextDataObject(text))
                finally:
                    wx.TheClipboard.Close()
            return text
        if wx.TheClipboard.Open():
            try:
                data = wx.TextDataObject()
                if wx.TheClipboard.GetData(data):
                    return data.GetText()
            finally:
                wx.TheClipboard.Close()
        return self.clipboard

    # ----------------------------------------------------------------- events
    def _on_close(self, event: wx.CloseEvent) -> None:
        event.Veto()
        self.window.close_requested()

    def _on_size(self, event: wx.SizeEvent) -> None:
        event.Skip()
        self._fit_panel()
        if self.frame is not None and self.frame.IsShown():
            self.window.resized()

    def _fit_panel(self) -> None:
        """Size the panel with the frame, so a control placed beyond the width
        the window was opened at is not left clipped out of sight."""
        if self.frame is None or self.panel is None:
            return
        size = self.frame.GetClientSize()
        if self.panel.GetSize() != size:
            self.panel.SetSize(size)
        for control in self.window.controls.values():
            if (control.corner or "ul").lower() in ("", "ul"):
                continue
            widget = self.widgets.get(control.name)
            if widget is not None:
                widget.SetPosition(self._placement(control))
        if self.panel.GetSizer() is not None:
            self.panel.Layout()

    def sync_size(self, window: Window) -> None:
        """Apply a size the program gave the window through a CALLDLL call."""
        from .wxgfx import call_in_main_thread

        def apply() -> None:
            self._ensure()
            if self.frame is None:
                return
            size = self.frame.FromDIP(
                wx.Size(max(80, int(window.width)), max(60, int(window.height)))
            )
            if self.frame.GetClientSize() != size:
                self.frame.SetClientSize(size)
            if window.position:
                self.frame.Move(
                    self.frame.FromDIP(
                        wx.Point(int(window.position[0]), int(window.position[1]))
                    )
                )
            self._fit_panel()
            self.frame.Layout()
            self.frame.Refresh()

        call_in_main_thread(apply)

    def _on_char_hook(self, event: wx.KeyEvent) -> None:
        if event.GetKeyCode() == wx.WXK_RETURN:
            for control in self.window.controls.values():
                if control.name == "default" and control.handlers[0]:
                    self.window.click(control.name)
                    return
        event.Skip()

    def _on_text_changed(self, event: wx.CommandEvent) -> None:
        if self.text is not None:
            control = self.window.controls.get("")
            if control is not None and not self.syncing:
                control.text = self.text.GetValue()
                control.caret = self.text.GetInsertionPoint()
                control.modified = True
        event.Skip()

    def _on_text_changed_name(self, name: str) -> None:
        if self.syncing:
            return
        widget = self.widgets.get(name)
        control = self.window.controls.get(name)
        if isinstance(widget, wx.TextCtrl) and control is not None:
            control.text = widget.GetValue()
            control.caret = widget.GetInsertionPoint()
            control.modified = True

    def _on_list(self, name: str, index: int) -> None:
        if self.syncing:
            return
        self.window.select_item(name, index)


_button_bitmaps: dict[tuple[str, float], wx.Bitmap] = {}


def button_bitmap(source: object, factor: float = 1.0) -> wx.Bitmap | None:
    """The picture of a bitmap button, sized for the device showing it."""
    bitmap = _load_bitmap(source)
    if bitmap is None or abs(factor - 1.0) <= 1e-6:
        return bitmap
    key = (str(source), round(factor, 3))
    cached = _button_bitmaps.get(key)
    if cached is not None:
        return cached
    image = bitmap.ConvertToImage()
    if not image.IsOk():
        return bitmap
    image = image.Scale(
        max(1, int(round(image.GetWidth() * factor))),
        max(1, int(round(image.GetHeight() * factor))),
        wx.IMAGE_QUALITY_HIGH,
    )
    grown = wx.Bitmap(image)
    if not grown.IsOk():
        return bitmap
    if len(_button_bitmaps) > 64:
        _button_bitmaps.clear()
    _button_bitmaps[key] = grown
    return grown


def _load_bitmap(source: object) -> wx.Bitmap | None:
    if source is None:
        return None
    if isinstance(source, wx.Bitmap):
        return source
    if isinstance(source, wx.Image):
        return wx.Bitmap(source)
    text = str(source)
    if text and text.lower().endswith((".bmp", ".png", ".jpg", ".gif")):
        try:
            return wx.Bitmap(text)
        except Exception:
            return None
    return None


def create_renderer(window: Window) -> WindowRenderer:
    try:
        return WxWindowRenderer(window)
    except Exception:
        return NullRenderer()


class NullRenderer(WindowRenderer):
    """Fallback used when wxPython cannot create the window."""

    def create_graphicbox(self, window: Window, control: Control) -> GraphicsBackend:
        return NullGraphics(control.name, control.width, control.height)


__all__ = [
    "CURSORS",
    "button_bitmap",
    "control_for_handle",
    "forget_handle",
    "forget_widget",
    "widget_for_handle",
    "GraphicBoxPanel",
    "NullRenderer",
    "WxPanelBackend",
    "WxWindowRenderer",
    "create_renderer",
    "parse_font",
    "wx_colour",
]
