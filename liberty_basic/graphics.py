"""Liberty BASIC graphics: the string command language and the surface API.

A Liberty BASIC program draws with ``PRINT #handle, "command; command"``.  The
commands are kept as a tiny text language here so that the wx backend, the
bitmap backend and the headless backend all render the same program.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
import math
import os
from dataclasses import dataclass

from .errors import LBRuntimeError

RGB = tuple[int, int, int]

COLORS: dict[str, RGB] = {
    "black": (0, 0, 0),
    "blue": (0, 0, 255),
    "brown": (128, 64, 0),
    "cyan": (0, 255, 255),
    "darkblue": (0, 0, 128),
    "darkcyan": (0, 128, 128),
    "darkgray": (64, 64, 64),
    "darkgreen": (0, 128, 0),
    "darkpink": (128, 0, 128),
    "darkred": (128, 0, 0),
    "darkyellow": (128, 128, 0),
    "gray": (128, 128, 128),
    "green": (0, 255, 0),
    "ltblue": (128, 128, 255),
    "ltcyan": (128, 255, 255),
    "ltgray": (192, 192, 192),
    "ltgreen": (128, 255, 128),
    "ltpink": (255, 128, 255),
    "ltred": (255, 128, 128),
    "ltyellow": (255, 255, 128),
    "magenta": (255, 0, 255),
    "pink": (255, 192, 203),
    "red": (255, 0, 0),
    "white": (255, 255, 255),
    "yellow": (255, 255, 0),
    "grey": (128, 128, 128),
    "lightgray": (211, 211, 211),
    "lightgrey": (211, 211, 211),
    "navy": (0, 0, 128),
    "teal": (0, 128, 128),
    "olive": (128, 128, 0),
    "purple": (128, 0, 128),
    "maroon": (128, 0, 0),
    "silver": (192, 192, 192),
    "gold": (255, 215, 0),
    "orange": (255, 165, 0),
    "violet": (238, 130, 238),
    "turquoise": (64, 224, 208),
    "salmon": (250, 128, 114),
    "ivory": (255, 255, 240),
    "buttonface": (212, 208, 200),
    "buttontext": (0, 0, 0),
    "highlight": (10, 36, 106),
    "highlighttext": (255, 255, 255),
    "window": (255, 255, 255),
    "windowtext": (0, 0, 0),
    "scrollbar": (212, 208, 200),
    "infobackground": (255, 255, 225),
    "infotext": (0, 0, 0),
    "graytext": (128, 128, 128),
}

NUMBER_RE = re.compile(r"^[+-]?(\d+(\.\d*)?|\.\d+)$")


@dataclass(frozen=True)
class Command:
    verb: str
    args: tuple = ()

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"Command({self.verb}{self.args})"


def _split_words(text: str) -> list[tuple[str, str]]:
    """Split on spaces, keeping quoted segments as one word."""
    words: list[tuple[str, str]] = []
    index = 0
    length = len(text)
    while index < length:
        while index < length and text[index] in " \t":
            index += 1
        if index >= length:
            break
        if text[index] == '"':
            index += 1
            buffer = []
            while index < length and text[index] != '"':
                buffer.append(text[index])
                index += 1
            index += 1
            words.append(("quoted", "".join(buffer)))
        else:
            start = index
            while index < length and text[index] not in " \t":
                index += 1
            words.append(("plain", text[start:index]))
    return words


def _split_statements(text: str) -> list[str]:
    statements: list[str] = []
    buffer: list[str] = []
    quoted = False
    for char in text:
        if char == '"':
            quoted = not quoted
        if char in ";\n" and not quoted:
            statements.append("".join(buffer))
            buffer = []
            continue
        buffer.append(char)
    statements.append("".join(buffer))
    return [statement.strip() for statement in statements if statement.strip()]


def _color(words: Iterable[tuple[str, str]]) -> RGB:
    parts = list(words)
    if not parts:
        raise LBRuntimeError("a color is required")
    if len(parts) >= 3 and all(NUMBER_RE.match(w) for _, w in parts[:3]):
        red, green, blue = (int(float(w)) for _, w in parts[:3])
        return (red & 255, green & 255, blue & 255)
    name = parts[0][1].lower()
    if name in COLORS:
        return COLORS[name]
    if NUMBER_RE.match(name):
        shade = int(float(name)) & 255
        return (shade, shade, shade)
    raise LBRuntimeError(f"unknown color {parts[0][1]!r}")


def _number(word: str, what: str) -> float:
    if not NUMBER_RE.match(word):
        raise LBRuntimeError(f"expected a number for {what}, got {word!r}")
    return float(word)


def _coordinates(words: Iterable[tuple[str, str]], count: int, what: str) -> tuple[int, ...]:
    parts = list(words)
    if len(parts) < count:
        raise LBRuntimeError(f"{what} needs {count} coordinates")
    return tuple(int(round(_number(w, what))) for _, w in parts[:count])


def _coordinates_choice(
    words: Iterable[tuple[str, str]], full: int, what: str
) -> tuple[int, ...]:
    """A figure given either every coordinate or the short form from the pen."""
    parts = list(words)
    if len(parts) >= full:
        return tuple(int(round(_number(w, what))) for _, w in parts[:full])
    count = _SHORT_FORM[what]
    if len(parts) < count:
        raise LBRuntimeError(f"{what} needs {full} coordinates")
    return tuple(int(round(_number(w, what))) for _, w in parts[:count])


_SHORT_FORM = {"line": 2, "box": 2, "boxfilled": 2, "circle": 1, "circlefilled": 1}


def line_points(args: tuple[int, ...], place: tuple[float, float]) -> tuple[int, int, int, int]:
    """The endpoints of LINE, which may end at the pen position."""
    if len(args) == 2:
        return (int(place[0]), int(place[1]), args[0], args[1])
    return tuple(args)  # type: ignore[return-value]


def box_corners(args: tuple[int, ...], place: tuple[float, float]) -> tuple[int, int, int, int]:
    """The corners of BOX, which may run from the pen position."""
    if len(args) == 2:
        return (int(place[0]), int(place[1]), args[0], args[1])
    return tuple(args)  # type: ignore[return-value]


def circle_centre(args: tuple[int, ...], place: tuple[float, float]) -> tuple[int, int, int]:
    """The centre and radius of CIRCLE, which may centre on the pen position."""
    if len(args) == 1:
        return (int(place[0]), int(place[1]), args[0])
    return tuple(args)  # type: ignore[return-value]


def parse_commands(text: str) -> list[Command]:
    commands: list[Command] = []
    for statement in _split_statements(text):
        if statement.startswith("\\"):
            commands.append(Command("text", (statement[1:].strip(),)))
            continue
        words = _split_words(statement)
        if not words:
            continue
        verb = words[0][1].lower()
        args = words[1:]
        commands.append(_parse_command(verb, args, statement))
    return commands


def _parse_command(verb: str, args: list[tuple[str, str]], raw: str) -> Command:
    if verb in (
        "cls",
        "clear",
        "down",
        "up",
        "setfocus",
        "deltrap",
        "discard",
        "autoresize",
        "home",
        "north",
        "south",
        "east",
        "west",
        "up",
        "down",
        "print",
    ):
        return Command(verb)
    if verb in ("color", "forecolor"):
        return Command("color", _color(args))
    if verb == "backcolor":
        return Command("backcolor", _color(args))
    if verb == "size":
        if len(args) >= 2:
            return Command("size", (_number(args[0][1], "size"), _number(args[1][1], "size")))
        return Command("size", (_number(args[0][1], "size"),) if args else (1.0,))
    if verb == "line":
        return Command("line", _coordinates_choice(args, 4, "line"))
    if verb in ("box", "boxfilled", "roundrect", "roundrectfilled"):
        return Command(verb, _coordinates_choice(args, 4, verb))
    if verb == "boxfill":
        return Command(verb, _coordinates_choice(args, 4, "boxfilled"))
    if verb in ("circle", "circlefilled"):
        return Command(verb, _coordinates_choice(args, 3, verb))
    if verb == "disc":
        return Command(verb, _coordinates(args, 3, verb))
    if verb in ("pie", "piefilled"):
        return Command(verb, _coordinates(args, 4, verb))
    if verb in ("ellipse", "ellipsefilled"):
        return Command(verb, _coordinates(args, 2, verb))
    if verb == "go":
        return Command("go", (_number(args[0][1], "go"),) if args else (0.0,))
    if verb == "turn":
        return Command("turn", (_number(args[0][1], "turn"),) if args else (0.0,))
    if verb in ("flush", "redraw", "delsegment", "horizscrollbar", "vertscrollbar"):
        words = [word for _, word in args]
        return Command(verb, tuple(words))
    if verb == "print":
        return Command("print")
    if verb in ("place", "goto", "xy", "set", "unset"):
        return Command(verb, _coordinates(args, 2, verb))
    if verb == "fill":
        if len(args) == 1:
            return Command("fillcolor", _color(args))
        if len(args) == 2 and all(NUMBER_RE.match(word) for _, word in args):
            return Command("fill", _coordinates(args, 2, "fill"))
        return Command("fillcolor", _color(args))
    if verb == "font":
        if not args:
            raise LBRuntimeError("FONT needs a face name")
        face = args[0][1]
        size = 10.0
        bold = italic = False
        for _, word in args[1:]:
            lowered = word.lower()
            if lowered == "bold":
                bold = True
            elif lowered == "italic":
                italic = True
            elif lowered == "underline":
                continue
            elif NUMBER_RE.match(word):
                size = float(word)
        return Command("font", (face, size, bold, italic))
    if verb == "trapclose":
        label = args[0][1].strip() if args else ""
        return Command("trapclose", (label,))
    if verb == "when":
        words = [word for _, word in args]
        if len(words) >= 2:
            return Command("when", (words[0].lower(), words[1]))
        return Command("when", (" ".join(words).lower(),))
    if verb in ("posxy", "posxy?", "spritepos?"):
        return Command("posxy?", tuple(word for _, word in args))
    if verb == "stringwidth?":
        words = [word for _, word in args]
        if not words:
            return Command("stringwidth?", ("", ""))
        return Command("stringwidth?", (" ".join(words[:-1]), words[-1]))
    if verb == "segment":
        words = [word for _, word in args]
        return Command("segment", (words[0] if words else "",))
    if verb in ("delsegment", "redraw"):
        words = [word for _, word in args]
        return Command(verb, (words[0] if words else "",))
    if verb == "rule":
        return Command("rule", (args[0][1].lower(),) if args else ("noeor",))
    if verb == "drawbmp":
        words = [word for _, word in args]
        if len(words) >= 3:
            return Command("drawbmp", (words[0], float(words[1]), float(words[2])))
        return Command("drawbmp", tuple(words))
    if verb == "background":
        return Command("background", (args[0][1] if args else "",))
    if verb == "backgroundxy":
        return Command("backgroundxy", _coordinates(args, 2, "backgroundxy"))
    if verb in SPRITE_PROPERTY_VERBS:
        return Command(verb, tuple(word for _, word in args))
    if verb in ("getbmp", "getbmp32"):
        words = [word for _, word in args]
        return Command(verb, tuple(words))
    if verb in ("button", "open", "close", "statictext", "listbox", "textbox"):
        return Command("iface", (raw,))
    return Command("unsupported", (raw,))


@dataclass
class GraphicState:
    """Drawing state that both backends keep between commands."""

    width: int = 640
    height: int = 480
    color: RGB = (0, 0, 0)
    backcolor: RGB = (255, 255, 255)
    pen: float = 1.0
    pen_height: float | None = None
    x: float = 0.0
    y: float = 0.0
    font_face: str = "Arial"
    font_size: float = 10.0
    font_bold: bool = False
    font_italic: bool = False
    trapclose: str | None = None
    direction: float = 0.0
    pen_down: bool = True


class GraphicsBackend:
    """Base class for everything a program can open with ``FOR graphics``."""

    is_bitmap = False
    live = False

    def __init__(self, title: str = "", width: int = 640, height: int = 480):
        self.title = title
        self.state = GraphicState(width=width, height=height)
        self.open = True
        self.branches: list[str] = []
        self.sprites = SpriteTable(self)
        self.bitmaps: dict[str, object] = {}
        self.results: list[list[tuple[str, object]]] = []
        self.events: list[tuple[str, str]] = []
        self.handle_name = "#graphics"
        self.model = None
        self.result_sink = None
        self.whens: dict[str, str] = {}
        self.segments: dict[str, int] = {}
        self.segment_counter = 0
        self.segment_active = False
        self.rule = "noeor"
        self.bitmap = ""
        self.controls: list[object] = []
        self.mouse_x = 0.0
        self.mouse_y = 0.0
        self.inkey = ""

    # -- lifecycle ---------------------------------------------------------
    def execute(self, commands: Iterable[Command]) -> None:
        for command in commands:
            self.apply(command)

    def apply(self, command: Command) -> None:
        state = self.state
        verb = command.verb
        args = command.args
        if verb in SPRITE_VERBS or verb in ("background", "backgroundxy"):
            self.sprites.run(verb, args, self)
            return
        if verb == "when":
            if len(args) >= 2:
                self.whens[str(args[0])] = str(args[1])
            return
        if verb == "rule":
            self.rule = str(args[0])
            return
        if verb == "segment":
            self.segment_counter += 1
            ident = self.segment_counter
            name = str(args[0]) if args else ""
            if name:
                self.segments[name.lower()] = ident
            self.result([(name or "segment", float(ident))])
            return
        if verb == "delsegment":
            if not args:
                raise LBRuntimeError("delsegment needs a segment number or name")
            self.segments.pop(str(args[0]).lower(), None)
            return
        if verb == "redraw":
            return
        if verb == "discard":
            return
        if verb == "posxy?":
            names = [str(name) for name in args]
            if names:
                self.result([(names[0], float(state.x))])
            if len(names) > 1:
                self.result([(names[1], float(state.y))])
            return
        if verb == "stringwidth?":
            text, name = args if len(args) == 2 else ("", "")
            self.result([(str(name), float(len(str(text)) * state.font_size * 0.6))])
            return
        if verb == "color":
            state.color = args
        elif verb == "backcolor":
            state.backcolor = args
        elif verb == "size":
            state.pen = args[0]
            state.pen_height = args[1] if len(args) > 1 else None
        elif verb in ("place", "goto", "xy"):
            state.x, state.y = float(args[0]), float(args[1])
        elif verb == "up":
            state.pen_down = False
        elif verb == "down":
            state.pen_down = True
        elif verb == "home":
            state.x = state.width / 2.0
            state.y = state.height / 2.0
            state.direction = 0.0
        elif verb == "north":
            state.direction = 270.0
        elif verb == "south":
            state.direction = 90.0
        elif verb == "east":
            state.direction = 0.0
        elif verb == "west":
            state.direction = 180.0
        elif verb == "turn":
            state.direction = (state.direction + float(args[0])) % 360.0
        elif verb == "go":
            distance = float(args[0])
            angle = math.radians(state.direction)
            state.x += distance * math.cos(angle)
            state.y += distance * math.sin(angle)
        elif verb == "font":
            state.font_face, state.font_size, state.font_bold, state.font_italic = args
        elif verb == "trapclose":
            state.trapclose = args[0] or None
        elif verb == "cls":
            self.clear()
        else:
            self.draw(command)

    # -- drawing hooks -----------------------------------------------------
    def clear(self) -> None:
        raise NotImplementedError

    def draw(self, command: Command) -> None:
        raise NotImplementedError

    def flush(self) -> None:
        pass

    def close(self) -> None:
        self.open = False

    def take_branch(self) -> str | None:
        return None

    def request_branch(self, label: str) -> None:
        self.branches.append(label)
        self.events.append((label, self.handle_name))

    def has_events(self) -> bool:
        return bool(self.events)

    def accepts_events(self) -> bool:
        """True when this surface can ever hand the program an event."""
        if self.whens or self.events or self.controls:
            return True
        if self.model is not None and not getattr(self.model, "closed", False):
            return True
        return bool(self.live and getattr(self.state, "trapclose", None))

    def take_event(self) -> tuple[str, str] | None:
        if self.events:
            return self.events.pop(0)
        return None

    def result(self, values: list[tuple[str, object]]) -> None:
        if values:
            self.results.append(values)

    def take_results(self) -> list[list[tuple[str, object]]]:
        results = self.results
        self.results = []
        return results

    def note_mouse(self, x: float, y: float) -> None:
        """Record the pointer position the MouseX/MouseY variables report."""
        self.mouse_x = float(x)
        self.mouse_y = float(y)

    def note_key(self, text: str) -> None:
        """Record the character Inkey$ reports."""
        self.inkey = text

    def take_inkey(self) -> str:
        text = self.inkey
        self.inkey = ""
        return text

    def bitmap_handle(self, name: str) -> int:
        """HBMP(): the native handle of a loaded bitmap, when the backend has one."""
        return 0

    def set_focus(self) -> None:
        """SETFOCUS for a graphics surface; backends with a widget override it."""

    def attach_window(self, window: object) -> None:
        """Take the window model that holds the controls declared on this surface."""
        self.model = window

    def fire(self, handler: str) -> None:
        if handler:
            self.events.append((handler, self.handle_name))

    def bitmap_size(self, name: str) -> tuple[int, int]:
        return _bitmap_size(self.bitmaps.get(str(name).lower(), name))

    def snapshot(self) -> None:
        """Called by GETBMP; backends that can save an image override this."""


class NullGraphics(GraphicsBackend):
    """Headless surface: records everything so programs still run."""

    def __init__(
        self, title: str = "", width: int = 640, height: int = 480, verbose: bool = False
    ):
        super().__init__(title, width, height)
        self.log: list[Command] = []
        self.verbose = verbose

    def apply(self, command: Command) -> None:
        self.log.append(command)
        if self.verbose:
            print(f"[graphics {self.title!r}] {command}")
        super().apply(command)

    def clear(self) -> None:
        pass

    def draw(self, command: Command) -> None:
        pass


SPRITE_VERBS = {
    "addsprite",
    "removesprite",
    "spriteimage",
    "spritexy",
    "spritexy?",
    "spritevisible",
    "spritescale",
    "spriteorient",
    "spriteoffset",
    "spritemovexy",
    "spritetravelxy",
    "cyclesprite",
    "centersprite",
    "spritetoback",
    "spritetofront",
    "spriteround",
    "spritecollides",
    "drawsprites",
    "background",
    "backgroundxy",
}

SPRITE_PROPERTY_VERBS = SPRITE_VERBS


def _bitmap_size(source: object) -> tuple[int, int]:
    if source is None:
        return (0, 0)
    width = getattr(source, "GetWidth", None)
    height = getattr(source, "GetHeight", None)
    if callable(width) and callable(height):
        return (int(width()), int(height()))
    text = str(source)
    if text.lower().endswith(".bmp") and os.path.exists(text):
        try:
            with open(text, "rb") as handle:
                header = handle.read(26)
        except OSError:
            return (0, 0)
        if len(header) >= 26 and header[:2] == b"BM":
            width = int.from_bytes(header[18:22], "little", signed=True)
            height = int.from_bytes(header[22:26], "little", signed=True)
            return (abs(width), abs(height))
    return (0, 0)


class Sprite:
    """One Liberty BASIC sprite: an image list plus animation properties."""

    __slots__ = (
        "name",
        "images",
        "index",
        "x",
        "y",
        "visible",
        "scale",
        "orient",
        "cycle",
        "once",
        "move",
        "travel",
        "offset",
        "centered",
        "round",
    )

    def __init__(self, name: str, images: list[str]):
        self.name = name
        self.images = images
        self.index = 0
        self.x = 0.0
        self.y = 0.0
        self.visible = True
        self.scale = 100.0
        self.orient = "normal"
        self.cycle = 0
        self.once = False
        self.move = (0.0, 0.0)
        self.travel: tuple[float, float, float, str] | None = None
        self.offset = (0.0, 0.0)
        self.centered = False
        self.round = False

    @property
    def image(self) -> str:
        if not self.images:
            return ""
        return self.images[max(0, min(len(self.images) - 1, self.index))]

    def size(self, backend: "GraphicsBackend") -> tuple[int, int]:
        width, height = backend.bitmap_size(self.image)
        height = height // 2 if height > 1 else height
        scale = max(1.0, float(self.scale)) / 100.0
        return (int(width * scale), int(height * scale))

    def rect(self, backend: "GraphicsBackend") -> tuple[float, float, float, float]:
        width, height = self.size(backend)
        left = self.x - (width / 2 if self.centered else 0)
        top = self.y - (height / 2 if self.centered else 0)
        return (
            left + self.offset[0],
            top + self.offset[1],
            float(width),
            float(height),
        )


class SpriteTable:
    """The sprite collection of one graphics window or graphicbox."""

    def __init__(self, backend: "GraphicsBackend"):
        self.backend = backend
        self.items: dict[str, Sprite] = {}
        self.order: list[str] = []
        self.background = ""
        self.backgroundxy = (0.0, 0.0)

    def get(self, name: str) -> Sprite | None:
        return self.items.get(name.lower())

    def run(self, verb: str, args: tuple, backend: "GraphicsBackend") -> None:
        words = [str(word) for word in args]
        name = words[0].lower() if words else ""
        if verb == "background":
            self.background = words[0] if words else ""
            return
        if verb == "backgroundxy":
            numbers = _sprite_numbers(words, 2)
            self.backgroundxy = (numbers[0], numbers[1])
            return
        if verb == "addsprite":
            images = words[1:]
            if not images:
                images = [""]
            if name not in self.items:
                self.order.append(name)
            self.items[name] = Sprite(name, images)
            return
        if verb == "drawsprites":
            self.animate(backend)
            return
        sprite = self.get(name)
        if sprite is None:
            return
        if verb == "removesprite":
            self.items.pop(name, None)
            if name in self.order:
                self.order.remove(name)
            return
        if verb == "spriteimage":
            image = words[1] if len(words) > 1 else ""
            if image.lower() in [item.lower() for item in sprite.images]:
                sprite.index = [item.lower() for item in sprite.images].index(image.lower())
            else:
                try:
                    sprite.index = max(0, int(float(image)))
                except ValueError:
                    pass
            return
        if verb == "spritexy":
            numbers = _sprite_numbers(words[1:], 2)
            sprite.x, sprite.y = numbers[0], numbers[1]
            return
        if verb == "spritexy?":
            names = words[1:]
            if names:
                backend.result([(names[0], float(sprite.x))])
            if len(names) > 1:
                backend.result([(names[1], float(sprite.y))])
            return
        if verb == "spritevisible":
            sprite.visible = (words[1].lower() if len(words) > 1 else "on") in (
                "on",
                "1",
                "yes",
                "true",
            )
            return
        if verb == "spritescale":
            numbers = _sprite_numbers(words[1:], 1)
            sprite.scale = numbers[0] if numbers[0] else 100.0
            return
        if verb == "spriteorient":
            sprite.orient = words[1].lower() if len(words) > 1 else "normal"
            return
        if verb == "spriteoffset":
            numbers = _sprite_numbers(words[1:], 2)
            sprite.offset = (numbers[0], numbers[1])
            return
        if verb == "spritemovexy":
            numbers = _sprite_numbers(words[1:], 2)
            sprite.move = (numbers[0], numbers[1])
            return
        if verb == "spritetravelxy":
            numbers = _sprite_numbers(words[1:], 3)
            handler = words[4] if len(words) > 4 else ""
            sprite.travel = (
                numbers[0],
                numbers[1],
                numbers[2] or 1.0,
                handler,
            )
            return
        if verb == "cyclesprite":
            sprite.cycle = 1
            sprite.once = False
            if len(words) > 1:
                try:
                    sprite.cycle = int(float(words[1]))
                except ValueError:
                    sprite.cycle = 1
            if any(word.lower() == "once" for word in words[2:]):
                sprite.once = True
            return
        if verb == "centersprite":
            sprite.centered = True
            return
        if verb == "spritetoback":
            if name in self.order:
                self.order.remove(name)
                self.order.insert(0, name)
            return
        if verb == "spritetofront":
            if name in self.order:
                self.order.remove(name)
                self.order.append(name)
            return
        if verb == "spriteround":
            sprite.round = True
            return
        if verb in ("spritecollides", "spritespound"):
            names = words[1:]
            found = " ".join(self.collisions(name, backend))
            if names:
                backend.result([(names[0], found)])
            return

    def animate(self, backend: "GraphicsBackend") -> None:
        for name in self.order:
            sprite = self.items.get(name)
            if sprite is None:
                continue
            if sprite.cycle and len(sprite.images) > 1:
                position = sprite.index + (1 if sprite.cycle > 0 else -1)
                if position >= len(sprite.images):
                    position = len(sprite.images) - 1 if sprite.once else 0
                elif position < 0:
                    position = 0 if sprite.once else len(sprite.images) - 1
                sprite.index = position
            sprite.x += sprite.move[0]
            sprite.y += sprite.move[1]
            if sprite.travel is not None:
                target_x, target_y, speed, handler = sprite.travel
                delta_x = target_x - sprite.x
                delta_y = target_y - sprite.y
                distance = (delta_x * delta_x + delta_y * delta_y) ** 0.5
                if distance <= speed or distance == 0:
                    sprite.x, sprite.y = target_x, target_y
                    sprite.travel = None
                    if handler:
                        backend.fire(handler)
                else:
                    sprite.x += delta_x / distance * speed
                    sprite.y += delta_y / distance * speed

    def collisions(self, name: str, backend: "GraphicsBackend") -> list[str]:
        sprite = self.get(name)
        if sprite is None:
            return []
        left, top, width, height = sprite.rect(backend)
        found: list[str] = []
        for other_name, other in self.items.items():
            if other is sprite or not other.visible:
                continue
            other_left, other_top, other_width, other_height = other.rect(backend)
            if (
                left < other_left + other_width
                and other_left < left + width
                and top < other_top + other_height
                and other_top < top + height
            ):
                found.append(other_name)
        return found

    def visible(self) -> list[Sprite]:
        return [
            self.items[name]
            for name in self.order
            if name in self.items and self.items[name].visible
        ]


def _sprite_numbers(words: list[str], count: int) -> list[float]:
    numbers: list[float] = []
    for word in words[:count]:
        try:
            numbers.append(float(word))
        except ValueError:
            numbers.append(0.0)
    while len(numbers) < count:
        numbers.append(0.0)
    return numbers


__all__ = [
    "COLORS",
    "Command",
    "GraphicState",
    "GraphicsBackend",
    "NullGraphics",
    "Sprite",
    "SpriteTable",
    "parse_commands",
]
