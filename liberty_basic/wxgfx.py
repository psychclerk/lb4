"""wxWidgets drawing backends for Liberty BASIC graphics commands.

The same command list is rendered to a window (repainted on demand) or to an
in-memory bitmap that can be saved as a PNG/BMP file, which is what Liberty
BASIC's ``OPEN "image.bmp" FOR graphics`` does.
"""

from __future__ import annotations

import threading

import wx

from .errors import LBRuntimeError
from .graphics import Command, GraphicState, GraphicsBackend


def call_in_main_thread(function, timeout: float = 15.0):
    """Run *function* on the GUI thread and wait for its result."""
    if wx.IsMainThread():
        return function()
    box: dict[str, object] = {}
    done = threading.Event()

    def wrapper() -> None:
        try:
            box["value"] = function()
        except Exception as error:  # noqa: BLE001 - re-raised in the caller
            box["error"] = error
        finally:
            done.set()

    wx.CallAfter(wrapper)
    if not done.wait(timeout):
        raise LBRuntimeError("the graphics window did not respond")
    if "error" in box:
        raise box["error"]  # type: ignore[misc]
    return box.get("value")


def _colour(rgb: tuple[int, int, int]) -> wx.Colour:
    return wx.Colour(int(rgb[0]), int(rgb[1]), int(rgb[2]))


def make_font(state: GraphicState, scale: float) -> wx.Font:
    info = wx.FontInfo(max(1, int(round(state.font_size * scale)))).FaceName(
        state.font_face or "Arial"
    )
    if state.font_bold:
        info = info.Bold()
    if state.font_italic:
        info = info.Italic()
    return wx.Font(info)


def render(
    dc: wx.DC,
    commands: list[Command],
    initial: GraphicState,
    scale: float,
    width: int,
    height: int,
) -> None:
    """Replay Liberty BASIC graphics commands onto a device context."""
    colour = initial.color
    background = initial.backcolor
    pen_width = initial.pen
    place = (0.0, 0.0)
    font_state = GraphicState(
        font_face=initial.font_face,
        font_size=initial.font_size,
        font_bold=initial.font_bold,
        font_italic=initial.font_italic,
    )

    def apply_pen() -> None:
        dc.SetPen(wx.Pen(_colour(colour), max(1, int(round(pen_width * scale)))))

    def clear_brush() -> None:
        dc.SetBrush(wx.Brush(_colour(colour), wx.BRUSHSTYLE_TRANSPARENT))

    dc.SetBackground(wx.Brush(_colour(background)))
    dc.Clear()
    apply_pen()
    clear_brush()

    def sx(value: float) -> int:
        return int(round(value * scale))

    for command in commands:
        verb = command.verb
        args = command.args
        if verb == "color":
            colour = args
            apply_pen()
            clear_brush()
        elif verb == "backcolor":
            background = args
        elif verb == "size":
            pen_width = args[0]
            apply_pen()
        elif verb == "font":
            face, size, bold, italic = args
            font_state.font_face = face
            font_state.font_size = size
            font_state.font_bold = bold
            font_state.font_italic = italic
        elif verb == "cls":
            dc.SetBackground(wx.Brush(_colour(background)))
            dc.Clear()
        elif verb == "fillcolor":
            dc.SetBrush(wx.Brush(_colour(args)))
            dc.SetPen(wx.Pen(_colour(args)))
            dc.DrawRectangle(0, 0, width, height)
            apply_pen()
            clear_brush()
        elif verb in ("place", "goto", "xy"):
            place = (args[0], args[1])
        elif verb == "line":
            x1, y1, x2, y2 = args
            dc.DrawLine(sx(x1), sx(y1), sx(x2), sx(y2))
        elif verb in ("box", "roundrect"):
            x1, y1, x2, y2 = args
            left, top = min(x1, x2), min(y1, y2)
            dc.DrawRectangle(sx(left), sx(top), sx(abs(x2 - x1)), sx(abs(y2 - y1)))
        elif verb in ("boxfilled", "boxfill", "roundrectfilled"):
            x1, y1, x2, y2 = args
            left, top = min(x1, x2), min(y1, y2)
            dc.SetBrush(wx.Brush(_colour(colour)))
            dc.DrawRectangle(sx(left), sx(top), sx(abs(x2 - x1)), sx(abs(y2 - y1)))
            clear_brush()
        elif verb in ("circle", "disc"):
            x, y, radius = args
            dc.SetBrush(wx.Brush(_colour(colour), wx.BRUSHSTYLE_TRANSPARENT))
            dc.DrawCircle(sx(x), sx(y), sx(radius))
        elif verb in ("circlefilled", "piefilled", "pie"):
            x, y, radius = args
            dc.SetBrush(wx.Brush(_colour(colour)))
            dc.DrawCircle(sx(x), sx(y), sx(radius))
            clear_brush()
        elif verb == "set":
            dc.SetPen(wx.Pen(_colour(colour), 1))
            dc.DrawPoint(sx(args[0]), sx(args[1]))
            apply_pen()
        elif verb == "text":
            dc.SetTextForeground(_colour(colour))
            dc.SetFont(make_font(font_state, scale))
            dc.DrawText(args[0], sx(place[0]), sx(place[1]))


def render_to_png(
    commands: list[Command], width: int, height: int, path: str, scale: float = 1.0
) -> None:
    """Render a command list into a PNG file (used by GETBMP and by tests)."""
    bitmap = wx.Bitmap(max(1, int(width * scale)), max(1, int(height * scale)))
    memory = wx.MemoryDC(bitmap)
    try:
        render(
            memory,
            commands,
            GraphicState(width=width, height=height),
            scale,
            int(width * scale),
            int(height * scale),
        )
    finally:
        memory.SelectObject(wx.NullBitmap)
    image = bitmap.ConvertToImage()
    if not image.SaveFile(path, wx.BITMAP_TYPE_PNG):
        raise LBRuntimeError(f"cannot save {path!r}")


class WxBitmapBackend(GraphicsBackend):
    """``OPEN "picture.png" FOR graphics``: draws into a bitmap and saves it."""

    is_bitmap = True

    def __init__(self, path: str, width: int, height: int):
        super().__init__(path, width, height)
        self.path = path
        self.commands: list[Command] = []

    def apply(self, command: Command) -> None:
        self.commands.append(command)
        super().apply(command)

    def clear(self) -> None:
        pass

    def draw(self, command: Command) -> None:
        pass

    def render_bitmap(self) -> wx.Bitmap:
        bitmap = wx.Bitmap(max(1, self.state.width), max(1, self.state.height))
        memory = wx.MemoryDC(bitmap)
        try:
            render(
                memory,
                self.commands,
                GraphicState(width=self.state.width, height=self.state.height),
                1.0,
                self.state.width,
                self.state.height,
            )
        finally:
            memory.SelectObject(wx.NullBitmap)
        return bitmap

    def save(self, path: str | None = None) -> None:
        target = path or self.path
        image = self.render_bitmap().ConvertToImage()
        kind = wx.BITMAP_TYPE_PNG if target.lower().endswith(".png") else wx.BITMAP_TYPE_BMP
        if not image.SaveFile(target, kind):
            raise LBRuntimeError(f"cannot save the bitmap {target!r}")

    def close(self) -> None:
        if self.open and self.path:
            try:
                self.save()
            finally:
                self.open = False
        else:
            self.open = False

    def snapshot(self) -> None:
        self.save()

    def flush(self) -> None:
        pass


class GraphicsCanvas(wx.Panel):
    """Paints the command list of a :class:`WxGraphicsBackend`."""

    def __init__(self, parent: wx.Window, backend: "WxGraphicsBackend"):
        super().__init__(parent, style=wx.FULL_REPAINT_ON_RESIZE)
        self.backend = backend
        self.SetBackgroundStyle(wx.BG_STYLE_PAINT)
        self.Bind(wx.EVT_PAINT, self.on_paint)
        self.SetMinSize(self.FromDIP(wx.Size(80, 60)))

    def on_paint(self, event: wx.PaintEvent) -> None:
        dc = wx.AutoBufferedPaintDC(self)
        size = self.GetClientSize()
        with self.backend.lock:
            commands = list(self.backend.commands)
        try:
            render(
                dc,
                commands,
                GraphicState(width=size.width, height=size.height),
                self.GetDPIScaleFactor(),
                size.width,
                size.height,
            )
        except Exception:  # pragma: no cover - never break the paint loop
            pass


class GraphicsWindow(wx.Frame):
    def __init__(self, backend: "WxGraphicsBackend"):
        super().__init__(None, title=backend.title or "Graphics")
        self.backend = backend
        self.canvas = GraphicsCanvas(self, backend)
        self.SetClientSize(self.FromDIP(wx.Size(backend.state.width, backend.state.height)))
        self.Bind(wx.EVT_CLOSE, self.on_close)
        self.CentreOnScreen()
        self.Show()

    def on_close(self, event: wx.CloseEvent) -> None:
        label = self.backend.state.trapclose
        if label:
            self.backend.request_branch(label)
            event.Veto()
            return
        self.backend.open = False
        event.Skip()

    def refresh_canvas(self) -> None:
        if self.canvas:
            self.canvas.Refresh(False)

    def destroy_now(self) -> None:
        self.backend.open = False
        self.Destroy()


class WxGraphicsBackend(GraphicsBackend):
    """A real graphics window, created on the GUI thread."""

    def __init__(self, title: str, width: int, height: int):
        super().__init__(title, width, height)
        self.commands: list[Command] = []
        self.lock = threading.Lock()
        self.window: GraphicsWindow | None = None
        self.snapshot_path: str | None = None
        call_in_main_thread(self._build)

    def _build(self) -> None:
        self.window = GraphicsWindow(self)

    def apply(self, command: Command) -> None:
        with self.lock:
            self.commands.append(command)
        super().apply(command)

    def clear(self) -> None:
        pass

    def draw(self, command: Command) -> None:
        if command.verb in ("getbmp", "getbmp32") and command.args:
            self.snapshot_path = command.args[0]
            self.snapshot()

    def flush(self) -> None:
        wx.CallAfter(self._refresh)

    def _refresh(self) -> None:
        if self.window and self.open:
            try:
                self.window.refresh_canvas()
            except RuntimeError:
                pass

    def close(self) -> None:
        self.open = False
        wx.CallAfter(self._destroy)

    def _destroy(self) -> None:
        if self.window is not None:
            try:
                self.window.destroy_now()
            except RuntimeError:
                pass
            self.window = None

    def snapshot(self) -> None:
        path = self.snapshot_path
        if path:
            with self.lock:
                commands = list(self.commands)
            render_to_png(commands, self.state.width, self.state.height, path)


def ensure_wx_app() -> wx.App:
    app = wx.GetApp()
    if app is not None:
        return app
    return wx.App(False)


def create_bitmap_backend(path: str, width: int, height: int) -> WxBitmapBackend | None:
    """Used by the command line runner when a program draws to an image file."""
    try:
        ensure_wx_app()
        return WxBitmapBackend(path, width, height)
    except Exception:  # pragma: no cover - no display available
        return None


__all__ = [
    "GraphicsCanvas",
    "GraphicsWindow",
    "WxBitmapBackend",
    "WxGraphicsBackend",
    "call_in_main_thread",
    "create_bitmap_backend",
    "ensure_wx_app",
    "render",
    "render_to_png",
]
