"""wxWidgets drawing backends for Liberty BASIC graphics commands.

The same command list is rendered to a window (repainted on demand) or to an
in-memory bitmap that can be saved as a PNG/BMP file, which is what Liberty
BASIC's ``OPEN "image.bmp" FOR graphics`` does.
"""

from __future__ import annotations

import math
import os
import threading

import wx

from .errors import LBRuntimeError
from .graphics import (
    Command,
    GraphicState,
    GraphicsBackend,
    box_corners,
    circle_centre,
    line_points,
)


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
    face = (state.font_face or "Arial").replace("_", " ")
    info = wx.FontInfo(max(1, int(round(state.font_size * scale)))).FaceName(face)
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
    bitmaps: dict[str, object] | None = None,
) -> None:
    """Replay Liberty BASIC graphics commands onto a device context."""
    colour = initial.color
    background = initial.backcolor
    pen_width = initial.pen
    place = (0.0, 0.0)
    direction = initial.direction
    pen_down = initial.pen_down
    logical_width = initial.width or width
    logical_height = initial.height or height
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
        elif verb in ("place", "xy"):
            place = (args[0], args[1])
        elif verb == "goto":
            if pen_down:
                dc.DrawLine(sx(place[0]), sx(place[1]), sx(args[0]), sx(args[1]))
            place = (args[0], args[1])
        elif verb == "up":
            pen_down = False
        elif verb == "down":
            pen_down = True
        elif verb == "home":
            place = (logical_width / 2.0, logical_height / 2.0)
            direction = 0.0
        elif verb == "north":
            direction = 270.0
        elif verb == "south":
            direction = 90.0
        elif verb == "east":
            direction = 0.0
        elif verb == "west":
            direction = 180.0
        elif verb == "turn":
            direction = (direction + args[0]) % 360.0
        elif verb == "go":
            distance = args[0]
            angle = math.radians(direction)
            target = (
                place[0] + distance * math.cos(angle),
                place[1] + distance * math.sin(angle),
            )
            if pen_down:
                dc.DrawLine(sx(place[0]), sx(place[1]), sx(target[0]), sx(target[1]))
            place = target
        elif verb == "line":
            x1, y1, x2, y2 = line_points(args, place)
            if pen_down:
                dc.DrawLine(sx(x1), sx(y1), sx(x2), sx(y2))
            place = (x2, y2)
        elif verb in ("ellipse", "ellipsefilled"):
            width_arg, height_arg = args
            left = place[0] - width_arg / 2
            top = place[1] - height_arg / 2
            if verb == "ellipse":
                dc.SetBrush(wx.Brush(_colour(colour), wx.BRUSHSTYLE_TRANSPARENT))
            else:
                dc.SetBrush(wx.Brush(_colour(background)))
            dc.DrawEllipse(sx(left), sx(top), sx(width_arg), sx(height_arg))
            clear_brush()
        elif verb in ("pie", "piefilled"):
            width_arg, height_arg, first, sweep = args
            left = place[0] - width_arg / 2
            top = place[1] - height_arg / 2
            if verb == "pie":
                dc.SetBrush(wx.Brush(_colour(colour), wx.BRUSHSTYLE_TRANSPARENT))
            else:
                dc.SetBrush(wx.Brush(_colour(background)))
            dc.DrawEllipticArc(
                sx(left), sx(top), sx(width_arg), sx(height_arg), first, first + sweep
            )
            clear_brush()
        elif verb == "drawbmp":
            name = str(args[0]).lower()
            source = (bitmaps or {}).get(name)
            bitmap = drawable_bitmap(source, scale)
            if bitmap is None:
                bitmap = drawable_bitmap(name, scale)
            if bitmap is not None and len(args) >= 3:
                dc.DrawBitmap(bitmap, sx(args[1]), sx(args[2]), True)
        elif verb in ("box", "roundrect"):
            x1, y1, x2, y2 = box_corners(args, place)
            left, top = min(x1, x2), min(y1, y2)
            dc.DrawRectangle(sx(left), sx(top), sx(abs(x2 - x1)), sx(abs(y2 - y1)))
        elif verb in ("boxfilled", "boxfill", "roundrectfilled"):
            x1, y1, x2, y2 = box_corners(args, place)
            left, top = min(x1, x2), min(y1, y2)
            dc.SetBrush(wx.Brush(_colour(colour)))
            dc.DrawRectangle(sx(left), sx(top), sx(abs(x2 - x1)), sx(abs(y2 - y1)))
            clear_brush()
        elif verb in ("circle", "disc"):
            x, y, radius = circle_centre(args, place)
            dc.SetBrush(wx.Brush(_colour(colour), wx.BRUSHSTYLE_TRANSPARENT))
            dc.DrawCircle(sx(x), sx(y), sx(radius))
        elif verb in ("circlefilled", "piefilled", "pie"):
            x, y, radius = circle_centre(args, place)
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
        super().__init__(parent, style=wx.FULL_REPAINT_ON_RESIZE | wx.WANTS_CHARS)
        self.backend = backend
        self.SetBackgroundStyle(wx.BG_STYLE_PAINT)
        self.Bind(wx.EVT_PAINT, self.on_paint)
        self.Bind(wx.EVT_LEFT_DOWN, lambda event: self.mouse_button("leftbuttondown", event))
        self.Bind(wx.EVT_LEFT_UP, lambda event: self.mouse_button("leftbuttonup", event))
        self.Bind(wx.EVT_RIGHT_DOWN, lambda event: self.mouse_button("rightbuttondown", event))
        self.Bind(wx.EVT_RIGHT_UP, lambda event: self.mouse_button("rightbuttonup", event))
        self.Bind(wx.EVT_MOTION, self.on_motion)
        self.Bind(wx.EVT_CHAR, self.on_key)
        self.Bind(wx.EVT_KEY_DOWN, self.on_key)
        self.SetMinSize(self.FromDIP(wx.Size(80, 60)))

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
        self.backend.note_key(key_text(event))
        self.fire("characterinput")
        event.Skip()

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
                self.backend.bitmaps,
            )
            render_sprites(dc, self.backend, self.GetDPIScaleFactor())
        except Exception:  # pragma: no cover - never break the paint loop
            pass


class GraphicsWindow(wx.Frame):
    def __init__(self, backend: "WxGraphicsBackend"):
        super().__init__(None, title=backend.title or "Graphics")
        self.backend = backend
        self.SetClientSize(self.FromDIP(wx.Size(backend.state.width, backend.state.height)))
        self.canvas = GraphicsCanvas(self, backend)
        self.canvas.SetSize(self.GetClientSize())
        self.Bind(wx.EVT_CLOSE, self.on_close)
        self.Bind(wx.EVT_SIZE, self.on_size)
        self.CentreOnScreen()
        self.Show()

    def on_size(self, event: wx.SizeEvent) -> None:
        if self.canvas is not None:
            self.canvas.SetSize(self.GetClientSize())
        event.Skip()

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

    live = True

    def __init__(
        self, title: str, width: int, height: int, model: object | None = None
    ):
        super().__init__(title, width, height)
        self.commands: list[Command] = []
        self.lock = threading.Lock()
        self.window: GraphicsWindow | None = None
        self.canvas: GraphicsCanvas | None = None
        self.renderer: object | None = None
        self.snapshot_path: str | None = None
        self.built = False
        self.model = model
        call_in_main_thread(self._build)

    def _build(self) -> None:
        if self.built:
            return
        self.built = True
        if self.model is not None:
            self._build_with_model()
        else:
            self.window = GraphicsWindow(self)

    def attach_window(self, window: object) -> None:
        if self.model is window and self.built:
            return
        self.built = False
        super().attach_window(window)
        call_in_main_thread(self._build)

    def _build_with_model(self) -> None:
        """Draw the window model's controls on top of the graphics canvas."""
        from .wxwidgets import create_renderer

        model = self.model
        renderer = create_renderer(model)
        model.renderer = renderer
        renderer.ensure_built()
        renderer.sync_all()
        panel = renderer.panel
        self.renderer = renderer
        canvas = GraphicsCanvas(panel, self)
        canvas.SetSize(panel.GetClientSize())
        canvas.Bind(wx.EVT_SIZE, self._on_canvas_size)
        canvas.Lower()
        panel.Bind(wx.EVT_SIZE, self._on_panel_size)
        for widget in renderer.widgets.values():
            widget.Raise()
        self.canvas = canvas
        frame = renderer.frame
        frame.Unbind(wx.EVT_CLOSE)
        frame.Bind(wx.EVT_CLOSE, self._on_frame_close)

    def _on_canvas_size(self, event: wx.SizeEvent) -> None:
        if self.canvas is not None:
            self.canvas.SetSize(event.GetSize())
        event.Skip()

    def _on_panel_size(self, event: wx.SizeEvent) -> None:
        if self.canvas is not None:
            self.canvas.SetSize(event.GetSize())
        event.Skip()

    def _on_frame_close(self, event: wx.CloseEvent) -> None:
        label = self.state.trapclose
        if label:
            self.request_branch(label)
            event.Veto()
            return
        self.open = False
        if self.model is not None:
            self.model.closed = True
        event.Skip()

    def accepts_events(self) -> bool:
        return self.open and super().accepts_events()

    def set_focus(self) -> None:
        widget = self.canvas
        if widget is not None:
            try:
                widget.SetFocus()
            except RuntimeError:  # pragma: no cover - window already gone
                pass

    def bitmap_handle(self, name: str) -> int:
        return bitmap_handle(self.bitmaps.get(str(name).lower(), name))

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
        if not self.open:
            return
        target = self.canvas
        if target is not None:
            try:
                target.Refresh(False)
            except RuntimeError:
                pass
            return
        if self.window is not None:
            try:
                self.window.refresh_canvas()
            except RuntimeError:
                pass

    def close(self) -> None:
        self.open = False
        wx.CallAfter(self._destroy)

    def _destroy(self) -> None:
        if self.model is not None:
            self.model.closed = True
        renderer = self.renderer
        self.renderer = None
        self.canvas = None
        if renderer is not None:
            frame = getattr(renderer, "frame", None)
            if frame is not None:
                try:
                    frame.Destroy()
                except RuntimeError:
                    pass
            renderer.frame = None
            return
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


_EXTENDED_KEYS = {
    wx.WXK_UP: "H",
    wx.WXK_DOWN: "P",
    wx.WXK_LEFT: "K",
    wx.WXK_RIGHT: "M",
    wx.WXK_HOME: "G",
    wx.WXK_END: "O",
    wx.WXK_INSERT: "R",
    wx.WXK_DELETE: "S",
    wx.WXK_PAGEUP: "I",
    wx.WXK_PAGEDOWN: "Q",
    wx.WXK_F1: ";",
    wx.WXK_F2: "<",
    wx.WXK_F3: "=",
    wx.WXK_F4: ">",
    wx.WXK_F5: "?",
    wx.WXK_F6: "@",
    wx.WXK_F7: "A",
    wx.WXK_F8: "B",
    wx.WXK_F9: "C",
    wx.WXK_F10: "D",
}


def key_text(event: wx.KeyEvent) -> str:
    """The characters Inkey$ reports for a key event.

    A printing key gives its own character.  The extended keys have none, so
    they come back the way Liberty BASIC reports them: chr$(0) followed by the
    scan code letter (chr$(0)+"H" for the up arrow, chr$(0)+"S" for Delete),
    which is what a program tests with ASC(RIGHT$(Inkey$, 1)).
    """
    code = event.GetUnicodeKey()
    if code and code != wx.WXK_NONE and 32 <= code < 127:
        return chr(code)
    letter = _EXTENDED_KEYS.get(event.GetKeyCode())
    if letter:
        return "\x00" + letter
    if code and code != wx.WXK_NONE:
        return chr(code)
    return ""


_bitmap_handles: dict[str, tuple[wx.Bitmap, int]] = {}


def bitmap_handle(source: object) -> int:
    """HBMP(): the native handle of a bitmap, or 0 when the platform has none."""
    key = str(source)
    cached = _bitmap_handles.get(key)
    if cached is not None:
        return cached[1]
    bitmap = load_bitmap(source)
    if bitmap is None:
        return 0
    try:
        handle = int(bitmap.GetHandle())
    except Exception:  # pragma: no cover - platform specific
        handle = 0
    _bitmap_handles[key] = (bitmap, handle)
    return handle


def load_bitmap(source: object) -> wx.Bitmap | None:
    """Load a bitmap from a file path, wx.Bitmap or wx.Image."""
    if source is None:
        return None
    if isinstance(source, wx.Bitmap):
        return source
    if isinstance(source, wx.Image):
        return wx.Bitmap(source) if source.IsOk() else None
    text = str(source)
    if not text or not os.path.exists(text):
        return None
    try:
        bitmap = wx.Bitmap(text, wx.BITMAP_TYPE_ANY)
    except Exception:  # pragma: no cover - unreadable image
        return None
    return bitmap if bitmap.IsOk() else None


_bitmap_cache: dict[tuple, wx.Bitmap] = {}


def drawable_bitmap(source: object, scale: float) -> wx.Bitmap | None:
    """The bitmap *source* names, scaled for the device the canvas draws on.

    A graphics command list is drawn in window units and scaled up by the DPI
    factor of the device, so a bitmap has to grow with it or it covers only the
    fraction of the drawing its own pixel size happens to suit.
    """
    bitmap = load_bitmap(source)
    if bitmap is None or abs(scale - 1.0) <= 1e-6:
        return bitmap
    key = (str(source), round(scale, 3))
    cached = _bitmap_cache.get(key)
    if cached is not None:
        return cached
    image = bitmap.ConvertToImage()
    if not image.IsOk():
        return bitmap
    image = image.Scale(
        max(1, int(round(image.GetWidth() * scale))),
        max(1, int(round(image.GetHeight() * scale))),
        wx.IMAGE_QUALITY_HIGH,
    )
    scaled = wx.Bitmap(image)
    if not scaled.IsOk():
        return bitmap
    if len(_bitmap_cache) > 128:
        _bitmap_cache.clear()
    _bitmap_cache[key] = scaled
    return scaled


_sprite_cache: dict[tuple, wx.Bitmap] = {}


def sprite_bitmap(source: object, scale: float, orient: str) -> wx.Bitmap | None:
    """Build the drawable image of a sprite, applying its mask and orientation."""
    key = (str(source), round(scale, 3), orient)
    cached = _sprite_cache.get(key)
    if cached is not None:
        return cached
    if isinstance(source, wx.Image):
        image = source
    elif isinstance(source, wx.Bitmap):
        image = source.ConvertToImage()
    else:
        text = str(source)
        if not text or not os.path.exists(text):
            return None
        image = wx.Image(text, wx.BITMAP_TYPE_ANY)
    if not image.IsOk():
        return None
    width, height = image.GetWidth(), image.GetHeight()
    if height >= 4 and height % 2 == 0:
        half = height // 2
        body = image.GetSubImage(wx.Rect(0, half, width, half))
        mask = image.GetSubImage(wx.Rect(0, 0, width, half))
        mask_data = mask.GetData()
        alpha = bytearray(width * half)
        for index in range(width * half):
            base = index * 3
            luminance = mask_data[base] + mask_data[base + 1] + mask_data[base + 2]
            if luminance >= 384:
                alpha[index] = 255
            elif luminance <= 200:
                alpha[index] = 0
            else:
                alpha[index] = int((luminance - 200) * 255 / 184)
        body.SetAlpha(bytes(alpha))
        image = body
    elif image.HasAlpha():
        image = image
    if orient == "mirror":
        image = image.Mirror(True)
    elif orient == "flip":
        image = image.Mirror(False)
    elif orient in ("rotate180", "flipmirror"):
        image = image.Rotate180()
    elif orient == "rotate90":
        image = image.Rotate90(True)
    if abs(scale - 1.0) > 1e-6:
        new_width = max(1, int(image.GetWidth() * scale))
        new_height = max(1, int(image.GetHeight() * scale))
        image = image.Scale(new_width, new_height, wx.IMAGE_QUALITY_NEAREST)
    bitmap = wx.Bitmap(image)
    if len(_sprite_cache) > 256:
        _sprite_cache.clear()
    _sprite_cache[key] = bitmap
    return bitmap


def render_sprites(dc: wx.DC, backend: object, scale: float) -> None:
    """Draw the sprite table of *backend* on top of the replayed commands."""
    table = getattr(backend, "sprites", None)
    if table is None:
        return
    bitmaps = getattr(backend, "bitmaps", {})
    if table.background:
        background = load_bitmap(bitmaps.get(str(table.background).lower(), table.background))
        if background is not None:
            offset_x, offset_y = table.backgroundxy
            dc.DrawBitmap(
                background, int(-offset_x * scale), int(-offset_y * scale), True
            )
    for sprite in table.visible():
        source = bitmaps.get(sprite.image.lower(), sprite.image)
        bitmap = sprite_bitmap(
            source, max(1.0, float(sprite.scale)) / 100.0 * scale, sprite.orient
        )
        if bitmap is None:
            continue
        left, top, _, _ = sprite.rect(backend)  # type: ignore[arg-type]
        dc.DrawBitmap(bitmap, int(round(left * scale)), int(round(top * scale)), True)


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
    "drawable_bitmap",
    "ensure_wx_app",
    "load_bitmap",
    "render",
    "render_sprites",
    "render_to_png",
    "sprite_bitmap",
]
