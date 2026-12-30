"""Liberty BASIC graphics: the string command language and the surface API.

A Liberty BASIC program draws with ``PRINT #handle, "command; command"``.  The
commands are kept as a tiny text language here so that the wx backend, the
bitmap backend and the headless backend all render the same program.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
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
    if verb in ("cls", "clear", "flush", "down", "up", "redraw", "setfocus", "deltrap"):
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
        return Command("line", _coordinates(args, 4, "line"))
    if verb in ("box", "boxfilled", "boxfill", "roundrect", "roundrectfilled"):
        return Command(verb, _coordinates(args, 4, verb))
    if verb in ("circle", "circlefilled", "disc", "pie", "piefilled"):
        return Command(verb, _coordinates(args, 3, verb))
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
        return Command("when", (" ".join(word for _, word in args),))
    if verb in ("getbmp", "getbmp32"):
        path = args[-1][1] if args else ""
        return Command(verb, (path,))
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


class GraphicsBackend:
    """Base class for everything a program can open with ``FOR graphics``."""

    is_bitmap = False

    def __init__(self, title: str = "", width: int = 640, height: int = 480):
        self.title = title
        self.state = GraphicState(width=width, height=height)
        self.open = True
        self.branches: list[str] = []

    # -- lifecycle ---------------------------------------------------------
    def execute(self, commands: Iterable[Command]) -> None:
        for command in commands:
            self.apply(command)

    def apply(self, command: Command) -> None:
        state = self.state
        verb = command.verb
        args = command.args
        if verb == "color":
            state.color = args
        elif verb == "backcolor":
            state.backcolor = args
        elif verb == "size":
            state.pen = args[0]
            state.pen_height = args[1] if len(args) > 1 else None
        elif verb in ("place", "goto", "xy"):
            state.x, state.y = float(args[0]), float(args[1])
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


__all__ = [
    "COLORS",
    "Command",
    "GraphicState",
    "GraphicsBackend",
    "NullGraphics",
    "parse_commands",
]
