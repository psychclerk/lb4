"""Error types shared by the lexer, parser and runtime."""

from __future__ import annotations


class LBError(Exception):
    """Base class for every error raised by the Liberty BASIC runtime."""

    default_kind = "Error"

    def __init__(
        self,
        message: str,
        line: int | None = None,
        kind: str | None = None,
        code: int = 0,
    ):
        super().__init__(message)
        self.message = message
        self.line = line
        self.kind = kind or self.default_kind
        self.code = code

    def with_line(self, line: int | None) -> "LBError":
        if self.line is None and line is not None:
            self.line = line
        return self

    def __str__(self) -> str:
        if self.line:
            return f"{self.kind} at line {self.line}: {self.message}"
        return f"{self.kind}: {self.message}"


class LBCompileError(LBError):
    default_kind = "Syntax error"


class LBRuntimeError(LBError):
    default_kind = "Runtime error"


class LBStopped(LBError):
    default_kind = "Stopped"


__all__ = ["LBError", "LBCompileError", "LBRuntimeError", "LBStopped"]
