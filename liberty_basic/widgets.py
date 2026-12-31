"""Windows, controls and their command language.

The model here is backend independent: :class:`Window` keeps every piece of
state Liberty BASIC programs can observe (control captions, text editor
contents, listbox selections, ...) and parses the command strings sent with
``PRINT #handle``.  A :class:`WindowRenderer` mirrors that state on screen and
reports user actions back as events.  The headless renderer does nothing, so
programs run and can be tested without a display.
"""

from __future__ import annotations

from collections.abc import Callable

from .errors import LBRuntimeError
from .values import Value, to_str

CONTROL_KINDS = (
    "button",
    "bmpbutton",
    "checkbox",
    "radiobutton",
    "groupbox",
    "statictext",
    "textbox",
    "texteditor",
    "listbox",
    "combobox",
    "graphicbox",
)

TEXT_KINDS = ("textbox", "statictext", "button", "groupbox", "texteditor")

CORNERS = ("ul", "ur", "ll", "lr")


def message_parts(message: str, title: str) -> tuple[str, str]:
    """Split a NOTICE message into the dialog's title and its text.

    Liberty BASIC puts the first line of a multi-line message in the title bar,
    which is how a program writes "About Calc" + CHR$(13) + "Calc, an ...".
    """
    text = (message or "").replace("\r\n", "\n").replace("\r", "\n")
    first, _, rest = text.partition("\n")
    if not rest.strip():
        return title, text
    return first.strip(), rest.lstrip("\n")


def place_control(
    corner: str,
    x: int,
    y: int,
    width: int,
    height: int,
    client_width: int,
    client_height: int,
) -> tuple[int, int]:
    """Where a control's upper-left corner goes, in window units.

    A UR, LL or LR position is measured from the right or the bottom edge, so it
    needs the control's real size: a program may leave the size out, and then
    the platform picks one for the caption.  Sizes and the client area are both
    in the window's own units here, never in pixels.
    """
    marker = (corner or "ul").lower()
    if marker in ("ur", "lr"):
        x = client_width - x - width
    if marker in ("ll", "lr"):
        y = client_height - y - height
    return int(x), int(y)


class Control:
    """One control placed on a window."""

    __slots__ = (
        "kind",
        "window",
        "name",
        "label",
        "handlers",
        "corner",
        "x",
        "y",
        "width",
        "height",
        "visible",
        "enabled",
        "font",
        "foreground",
        "background",
        "text",
        "items",
        "selected",
        "modified",
        "array",
        "source",
        "caret",
        "selection",
        "origin",
        "group",
        "image",
        "checked",
        "graphics",
        "reload",
        "style_add",
        "style_remove",
        "style_add_ex",
        "style_remove_ex",
    )

    def __init__(self, kind: str, window: str, name: str, **fields: object):
        self.kind = kind
        self.window = window
        self.name = name
        self.label = ""
        self.handlers: tuple[str | None, ...] = (None, None)
        self.corner = "ul"
        self.x = 0
        self.y = 0
        self.width = 0
        self.height = 0
        self.visible = True
        self.enabled = True
        self.font = ""
        self.foreground = ""
        self.background = ""
        self.text = ""
        self.items: list[str] = []
        self.selected = 0
        self.modified = False
        self.array = ""
        self.source = ""
        self.caret = 0
        self.selection: tuple[int, int] | None = None
        self.origin = (1, 1)
        self.group = ""
        self.image = ""
        self.checked = False
        self.graphics = None
        self.reload: Callable[[], list[str]] | None = None
        self.style_add = 0
        self.style_remove = 0
        self.style_add_ex = 0
        self.style_remove_ex = 0
        for key, value in fields.items():
            setattr(self, key, value)

    def has_style(self, flag: int) -> bool:
        return bool(self.style_add & flag)

    def added_styles(self) -> int:
        """Every style bit the program added, plain and extended."""
        return self.style_add | self.style_add_ex

    def removed_styles(self) -> int:
        """Every style bit the program removed, plain and extended."""
        return self.style_remove | self.style_remove_ex

    @property
    def handle(self) -> str:
        if self.name:
            return f"#{self.window}.{self.name}"
        return f"#{self.window}"

    def lines(self) -> list[str]:
        return self.text.split("\n")

    def set_text(self, text: str) -> None:
        self.text = text
        self.caret = len(text)
        self.selection = None

    def insert(self, text: str) -> None:
        caret = max(0, min(len(self.text), self.caret))
        start, end = self.selection or (caret, caret)
        self.text = self.text[:start] + text + self.text[end:]
        self.caret = start + len(text)
        self.selection = None

    def delete_selection(self) -> None:
        if not self.selection:
            return
        start, end = self.selection
        self.text = self.text[:start] + self.text[end:]
        self.caret = start
        self.selection = None

    def selected_text(self) -> str:
        if not self.selection:
            return ""
        start, end = self.selection
        return self.text[start:end]

    def offset(self, column: int, row: int) -> int:
        lines = self.lines()
        row = max(1, min(len(lines), row))
        line_start = sum(len(line) + 1 for line in lines[: row - 1])
        return line_start + max(0, min(len(lines[row - 1]), column - 1))

    def line_at(self, number: int) -> str:
        lines = self.lines()
        if 1 <= number <= len(lines):
            return lines[number - 1]
        return ""

    def position(self) -> tuple[int, int]:
        lines = self.text.split("\n")
        offset = max(0, min(len(self.text), self.caret))
        consumed = 0
        for index, line in enumerate(lines, start=1):
            if offset <= consumed + len(line):
                return index, offset - consumed + 1
            consumed += len(line) + 1
        return len(lines), len(lines[-1]) + 1


class WindowRenderer:
    """Base class for anything that can display a :class:`Window`."""

    def sync_window(self, window: "Window") -> None:
        pass

    def sync_control(self, window: "Window", control: Control) -> None:
        pass

    def focus(self, window: "Window", control: Control) -> None:
        pass

    def refresh(self, window: "Window") -> None:
        pass

    def close(self, window: "Window") -> None:
        pass

    def clipboard(self, text: str | None = None) -> str:
        if text is not None:
            self._clipboard = text
            return text
        return getattr(self, "_clipboard", "")

    def control_handle(self, name: str) -> int:
        return 0

    def frame_handle(self, window: "Window") -> int:
        return int(getattr(window, "native_handle", 0) or 0)

    def create_graphicbox(self, window: "Window", control: Control) -> object:
        from .graphics import NullGraphics

        return NullGraphics(control.name, control.width, control.height)


class NullWindowRenderer(WindowRenderer):
    """Headless renderer: the model alone holds all the state."""


class Window:
    """A Liberty BASIC window or dialog with its controls."""

    def __init__(
        self,
        title: str,
        kind: str,
        renderer: WindowRenderer | None = None,
        width: int = 320,
        height: int = 240,
        position: tuple[int, int] | None = None,
        style: str = "",
        template: str = "",
    ):
        self._base = "window"
        self.file_reader: Callable[[str], str] | None = None
        self.title = title
        self.kind = kind
        self.template = template
        self.style = style
        self.width = width
        self.height = height
        self.position = position
        self.renderer = renderer if renderer is not None else NullWindowRenderer()
        self.controls: dict[str, Control] = {}
        self.events: list[tuple[str, str]] = []
        self.pending: list[Value] = []
        self.targets: list[str] = []
        self.menus: list[tuple[str, list[tuple[str, str | None]]]] = []
        self.bitmaps: dict[str, object] = {}
        self.trapclose: str | None = None
        self.resizehandler: str | None = None
        self.font = ""
        self.foreground = ""
        self.background = ""
        self.closed = False
        self.lookup: Callable[[str], Value | None] | None = None
        self.timer = None
        self.native_handle = 0
        self.style_add = 0
        self.style_remove = 0
        self.style_add_ex = 0
        self.style_remove_ex = 0
        if kind == "text":
            self.controls[""] = Control("texteditor", self.handle_base, "")

    @property
    def handle_base(self) -> str:
        return self._base

    def bind(self, base: str) -> "Window":
        self._base = base
        if "" in self.controls:
            self.controls[""].window = base
        for control in self.controls.values():
            control.window = base
        return self

    # ---------------------------------------------------------------- controls
    def add_control(self, control: Control) -> Control:
        self.controls[control.name] = control
        self.renderer.sync_control(self, control)
        return control

    def control(self, name: str) -> Control:
        key = name.lower()
        control = self.controls.get(key)
        if control is None:
            raise LBRuntimeError(f"#{self._base} has no control called .{name}")
        return control

    def has_control(self, name: str) -> bool:
        return name.lower() in self.controls

    def add_menu(self, title: str, items: list[tuple[str, str | None]]) -> None:
        self.menus.append((title, items))

    def create_graphicbox(self, control: Control) -> None:
        control.graphics = self.renderer.create_graphicbox(self, control)

    # ------------------------------------------------------------------ events
    def fire(self, handler: str | None, handle: str) -> None:
        if handler:
            self.events.append((handler, handle))

    def take_event(self) -> tuple[str, str] | None:
        if self.events:
            return self.events.pop(0)
        return None

    def click(self, name: str) -> None:
        control = self.controls.get(name.lower())
        if control is None:
            return
        if control.kind in ("checkbox", "radiobutton"):
            self.set_checked(control.name, not control.checked)
            handler = control.handlers[0] if control.checked else control.handlers[1]
            self.fire(handler, control.handle)
            return
        self.fire(control.handlers[0], control.handle)

    def set_checked(self, name: str, checked: bool) -> None:
        control = self.controls.get(name.lower())
        if control is None:
            return
        control.checked = bool(checked)
        if control.kind == "radiobutton" and control.checked:
            for other in self.controls.values():
                if other is control or other.kind != "radiobutton":
                    continue
                if other.group == control.group:
                    other.checked = False
                    self.renderer.sync_control(self, other)
            self.renderer.sync_control(self, control)

    def select_item(self, name: str, index: int, notify: bool = True) -> None:
        control = self.controls.get(name.lower())
        if control is None:
            return
        control.selected = index
        self.renderer.sync_control(self, control)
        if notify:
            self.fire(control.handlers[0], control.handle)

    def close_requested(self) -> None:
        if self.trapclose:
            self.fire(self.trapclose, f"#{self._base}")
            return
        self.renderer.close(self)
        self.closed = True

    def resized(self) -> None:
        if self.resizehandler:
            self.fire(self.resizehandler, f"#{self._base}")

    def text_change(self, name: str) -> None:
        control = self.controls.get(name.lower())
        if control is not None:
            control.modified = True

    # -------------------------------------------------------------- rendering
    def refresh(self) -> None:
        self.renderer.refresh(self)

    def set_focus(self, control: Control | None) -> None:
        self.renderer.focus(self, control if control is not None else Control("window", self._base, ""))

    def close(self) -> None:
        if self.closed:
            return
        self.closed = True
        self.renderer.close(self)

    # --------------------------------------------------------------- commands
    def command(self, ext: str, text: str, newline: bool = True) -> None:
        """Run a command sent to the window or to one of its controls."""
        self.pending = []
        self.targets = []
        stripped = text.strip()
        if ext:
            control = self.control(ext)
            self.control_command(control, stripped, newline)
            return
        if self.kind == "text":
            self.text_command(self.controls[""], stripped, newline)
            return
        self.window_command(stripped)

    def window_command(self, text: str) -> None:
        head, _, rest = text.partition(" ")
        command = head.lstrip("!").lower()
        args = rest.split()
        if command == "trapclose":
            self.trapclose = rest.strip() or None
            return
        if command == "resizehandler":
            self.resizehandler = rest.strip() or None
            return
        if command == "font":
            self.font = rest
            for control in self.controls.values():
                control.font = rest
                self.renderer.sync_control(self, control)
            return
        if command in ("refresh", "redraw"):
            self.refresh()
            return
        if command == "setfocus":
            self.set_focus(None)
            return
        if command in ("enable", "disable", "show", "hide"):
            state = command in ("enable", "show")
            for control in self.controls.values():
                if command in ("enable", "disable"):
                    control.enabled = state
                else:
                    control.visible = state
                self.renderer.sync_control(self, control)
            return
        if command == "menu":
            return
        raise LBRuntimeError(f"a {self.kind} window does not understand {text!r}")

    def control_command(self, control: Control, text: str, newline: bool = True) -> None:
        head, _, rest = text.partition(" ")
        command = head.lstrip("!").lower()
        args = rest.split()
        kind = control.kind
        if command == "locate":
            control.x, control.y, control.width, control.height = _geometry(args)
            self.renderer.sync_control(self, control)
            return
        if command == "font":
            control.font = rest
            self.renderer.sync_control(self, control)
            return
        if command == "enable":
            control.enabled = True
            self.renderer.sync_control(self, control)
            return
        if command == "disable":
            control.enabled = False
            self.renderer.sync_control(self, control)
            return
        if command == "show":
            control.visible = True
            self.renderer.sync_control(self, control)
            return
        if command == "hide":
            control.visible = False
            self.renderer.sync_control(self, control)
            return
        if command == "setfocus":
            self.renderer.focus(self, control)
            return
        if command in ("refresh", "redraw"):
            self.refresh()
            return
        if kind == "texteditor":
            self.text_command(control, text, newline)
            return
        if kind == "graphicbox":
            self.graphics_command(control, text)
            return
        if kind == "bmpbutton":
            if command == "bitmap":
                control.image = args[0] if args else ""
                self.renderer.sync_control(self, control)
                return
            raise _unknown(kind, text)
        if kind in ("checkbox", "radiobutton"):
            if command == "set":
                self.set_checked(control.name, True)
                return
            if command == "reset":
                self.set_checked(control.name, False)
                return
            if command == "value?":
                self.result("set" if control.checked else "reset", args[0] if args else None)
                return
            if command in ("contents", "!contents"):
                control.label = rest
                self.renderer.sync_control(self, control)
                return
            if command == "contents?":
                self.result(control.label, args[0] if args else None)
                return
            raise _unknown(kind, text)
        if kind in ("listbox", "combobox"):
            self.list_command(control, command, args, rest, text)
            return
        if kind == "textbox" and head.startswith("!"):
            self.text_command(control, text, newline)
            return
        if kind in ("textbox", "statictext", "button", "groupbox"):
            if command == "contents?":
                self.result(control.text if kind == "textbox" else control.label, args[0] if args else None)
                return
            if command == "contents":
                value = self.resolve_text(rest)
                if kind == "textbox":
                    control.text = value
                else:
                    control.label = value
                self.renderer.sync_control(self, control)
                return
            control.text = text
            control.label = text
            self.renderer.sync_control(self, control)
            return
        raise _unknown(kind, text)

    def list_command(
        self, control: Control, command: str, args: list[str], rest: str, text: str
    ) -> None:
        if text.startswith("!"):
            if control.kind != "combobox":
                raise _unknown(control.kind, text)
            control.text = text[1:]
            self.renderer.sync_control(self, control)
            return
        if command == "reload":
            if control.reload is not None:
                control.items = control.reload()
            control.selected = 0
            self.renderer.sync_control(self, control)
            return
        if command == "select":
            target = rest.strip()
            control.selected = 0
            for position, item in enumerate(control.items, start=1):
                if item == target:
                    control.selected = position
                    break
            self.renderer.sync_control(self, control)
            return
        if command == "selectindex":
            try:
                control.selected = int(float(args[0])) if args else 0
            except (ValueError, IndexError):
                control.selected = 0
            control.selected = max(0, min(len(control.items), control.selected))
            self.renderer.sync_control(self, control)
            return
        if command == "selection?":
            item = ""
            if 1 <= control.selected <= len(control.items):
                item = control.items[control.selected - 1]
            self.result(item, args[0] if args else None)
            return
        if command == "selectionindex?":
            self.result(float(control.selected), args[0] if args else None)
            return
        if command in ("singleclickselect", "doubleclickselect"):
            if rest.strip().strip("[]").lower():
                handler = rest.strip()
                control.handlers = (handler, control.handlers[1])
            return
        if command == "contents?":
            self.result(control.text, args[0] if args else None)
            return
        if command == "contents":
            control.text = rest
            self.renderer.sync_control(self, control)
            return
        if command == "add":
            control.items.append(rest.strip())
            self.renderer.sync_control(self, control)
            return
        if command == "delete":
            if args:
                position = int(float(args[0]))
                if 1 <= position <= len(control.items):
                    control.items.pop(position - 1)
            self.renderer.sync_control(self, control)
            return
        if command == "selectindex?":
            self.result(float(control.selected), args[0] if args else None)
            return
        raise _unknown(control.kind, text)

    def graphics_command(self, control: Control, text: str) -> None:
        backend = control.graphics
        if backend is None:
            return
        from .graphics import parse_commands

        backend.execute(parse_commands(text))
        backend.flush()

    def text_command(self, control: Control, text: str, newline: bool = True) -> None:
        head, _, rest = text.partition(" ")
        command = head.lower()
        args = rest.split()
        if not command.startswith("!"):
            control.text += text + ("\n" if newline else "")
            control.caret = len(control.text)
            control.modified = True
            self.renderer.sync_control(self, control)
            return
        name = command[1:]
        if name == "cls":
            control.set_text("")
            control.modified = False
        elif name == "contents":
            control.set_text(self.resolve_text(rest))
            control.modified = False
        elif name == "contents?":
            self.result(control.text, args[0] if args else None)
        elif name == "copy":
            self.renderer.clipboard(control.selected_text())
        elif name == "cut":
            self.renderer.clipboard(control.selected_text())
            control.delete_selection()
            control.modified = True
        elif name == "paste":
            control.insert(self.renderer.clipboard())
            control.modified = True
        elif name == "insert":
            control.insert(self.resolve_text(rest))
            control.modified = True
        elif name == "line":
            number = int(float(args[0])) if args else 0
            self.result(control.line_at(number), args[1] if len(args) > 1 else None)
        elif name in ("lines", "lines?"):
            self.result(float(len(control.lines())), args[0] if args else None)
        elif name == "modified?":
            self.result("true" if control.modified else "false", args[0] if args else None)
        elif name == "origin":
            if args:
                control.origin = (int(float(args[0])), int(float(args[1])) if len(args) > 1 else 1)
        elif name == "origin?":
            self.result(float(control.origin[0]), args[0] if args else None)
            self.result(float(control.origin[1]), args[1] if len(args) > 1 else None)
        elif name == "select":
            column = int(float(args[0])) if args else 1
            row = int(float(args[1])) if len(args) > 1 else 1
            control.caret = control.offset(column, row)
            control.selection = None
        elif name == "selectall":
            control.selection = (0, len(control.text))
            control.caret = 0
        elif name == "selection?":
            self.result(control.selected_text(), args[0] if args else None)
        elif name == "autoresize":
            pass
        elif name in ("setfocus", "font", "locate", "enable", "disable", "show", "hide", "refresh"):
            self.control_command(control, text)
            return
        elif name == "trapclose":
            self.trapclose = rest.strip() or None
            return
        elif control.kind == "textbox":
            control.set_text(text[1:])
            control.modified = False
        else:
            raise LBRuntimeError(f"unknown text command {text!r}")
        self.renderer.sync_control(self, control)

    # ----------------------------------------------------------------- helpers
    def result(self, value: Value, target: str | None) -> None:
        if target:
            self.targets.append(target.strip().lower())
        self.pending.append(value)

    def resolve_text(self, text: str) -> str:
        text = text.strip()
        if not text:
            return ""
        if text.startswith("#"):
            name = text[1:].strip()
            if self.file_reader is not None:
                return self.file_reader(name)
            return ""
        if self.lookup is not None:
            value = self.lookup(text)
            if value is not None:
                return to_str(value)
        return text


def _geometry(args: list[str]) -> tuple[int, int, int, int]:
    numbers: list[int] = []
    for word in args[:4]:
        try:
            numbers.append(int(float(word)))
        except ValueError:
            numbers.append(0)
    while len(numbers) < 4:
        numbers.append(0)
    return numbers[0], numbers[1], numbers[2], numbers[3]


def _unknown(kind: str, text: str) -> LBRuntimeError:
    return LBRuntimeError(f"a {kind} control does not understand {text!r}")


def make_control(kind: str, window: str, name: str, **fields: object) -> Control:
    return Control(kind, window, name, **fields)


__all__ = [
    "CONTROL_KINDS",
    "Control",
    "NullWindowRenderer",
    "Window",
    "WindowRenderer",
    "make_control",
]
