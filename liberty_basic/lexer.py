"""Tokenizer for Liberty BASIC 4 source text."""

from __future__ import annotations

from dataclasses import dataclass

from .errors import LBCompileError

NEWLINE = "newline"
EOF = "eof"
NUMBER = "num"
STRING = "str"
IDENT = "ident"
OP = "op"
LABEL = "label"

OPERATORS = set("+-*/^=<>(),;:#\\|.")

TWO_CHAR = {"<=": "<=", ">=": ">=", "<>": "<>", "=<": "<=", "=>": ">="}


@dataclass
class Token:
    kind: str
    value: object
    line: int
    col: int

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"Token({self.kind}, {self.value!r}, line={self.line})"

    def is_op(self, op: str) -> bool:
        return self.kind == OP and self.value == op

    def is_word(self, word: str) -> bool:
        return self.kind == IDENT and str(self.value).lower() == word


def _ends_line(source: str, index: int) -> bool:
    """True when only spaces remain between position ``index`` and the newline."""
    probe = index + 1
    while probe < len(source) and source[probe] in " \t\r":
        probe += 1
    return probe < len(source) and source[probe] == "\n"


def _starts_statement(previous: list[Token]) -> bool:
    """True when the next token begins a statement rather than continuing one."""
    if not previous:
        return True
    last = previous[-1]
    if last.kind == NEWLINE:
        return True
    if last.kind == OP and last.value == ":":
        return True
    return last.kind == IDENT and str(last.value).lower() in ("then", "else")


def tokenize(source: str) -> list[Token]:
    tokens: list[Token] = []
    index = 0
    length = len(source)
    line = 1
    line_start = 0

    def column(position: int) -> int:
        return position - line_start + 1

    while index < length:
        ch = source[index]

        if ch == "_":
            probe = index + 1
            while probe < length and source[probe] in " \t\r":
                probe += 1
            if probe < length and source[probe] == "\n":
                index = probe + 1
                line += 1
                line_start = index
                continue

        if ch == "\n":
            tokens.append(Token(NEWLINE, None, line, column(index)))
            index += 1
            line += 1
            line_start = index
            continue

        if ch in " \t\r\f\v":
            index += 1
            continue

        if ch == "'":
            while index < length and source[index] != "\n":
                index += 1
            continue

        if ch == '"':
            start_line = line
            start_col = column(index)
            index += 1
            buffer: list[str] = []
            while True:
                if index >= length:
                    raise LBCompileError("string is not closed with a quote", start_line)
                current = source[index]
                if current == '"':
                    if index + 1 < length and source[index + 1] == '"':
                        buffer.append('"')
                        index += 2
                        continue
                    index += 1
                    break
                if current == "\n":
                    raise LBCompileError("string runs past the end of the line", start_line)
                buffer.append(current)
                index += 1
            tokens.append(Token(STRING, "".join(buffer), start_line, start_col))
            continue

        after_handle = bool(tokens) and tokens[-1].kind == OP and tokens[-1].value == "#"
        if after_handle and (ch.isalnum() or ch == "_"):
            start = index
            while index < length and (source[index].isalnum() or source[index] in "_."):
                index += 1
            if index < length and source[index] == "$":
                index += 1
            tokens.append(Token(IDENT, source[start:index].lower(), line, column(start)))
            continue

        if ch.isdigit() or (ch == "." and index + 1 < length and source[index + 1].isdigit()):
            start = index
            while index < length and source[index].isdigit():
                index += 1
            if index < length and source[index] == ".":
                index += 1
                while index < length and source[index].isdigit():
                    index += 1
            if index < length and source[index] in "eE":
                save = index
                index += 1
                if index < length and source[index] in "+-":
                    index += 1
                digit_start = index
                while index < length and source[index].isdigit():
                    index += 1
                if index == digit_start:
                    index = save
            text = source[start:index]
            try:
                number = float(text)
            except ValueError:  # pragma: no cover - defensive
                raise LBCompileError(f"bad number {text!r}", line) from None
            tokens.append(Token(NUMBER, number, line, column(start)))
            continue

        if ch == "&" and index + 1 < length and (
            source[index + 1].isalpha() or source[index + 1] == "_"
        ):
            start = index
            index += 1
            while index < length and (source[index].isalnum() or source[index] == "_"):
                index += 1
            tokens.append(Token(STRING, source[start:index], line, column(start)))
            continue

        if ch.isalpha() or ch == "_":
            start = index
            while index < length:
                inner = source[index]
                if inner.isalnum():
                    index += 1
                    continue
                if inner == "_" and not _ends_line(source, index):
                    index += 1
                    continue
                break
            if index < length and source[index] == "$":
                index += 1
            # Liberty BASIC is case insensitive: fold names once, here.
            word = source[start:index].lower()
            tokens.append(Token(IDENT, word, line, column(start)))
            if word == "rem" and _starts_statement(tokens[:-1]):
                while index < length and source[index] != "\n":
                    index += 1
            continue

        if ch == "[":
            closing = source.find("]", index)
            if closing < 0:
                raise LBCompileError("label is not closed with ]", line)
            name = source[index + 1 : closing].strip()
            if not name:
                raise LBCompileError("empty label", line)
            tokens.append(Token(LABEL, name, line, column(index)))
            index = closing + 1
            continue

        pair = source[index : index + 2]
        if pair in TWO_CHAR:
            tokens.append(Token(OP, TWO_CHAR[pair], line, column(index)))
            index += 2
            continue

        if ch in OPERATORS:
            tokens.append(Token(OP, ch, line, column(index)))
            index += 1
            continue

        raise LBCompileError(f"unexpected character {ch!r}", line)

    tokens.append(Token(EOF, None, line, column(index)))
    return tokens
