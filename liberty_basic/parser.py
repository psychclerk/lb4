"""Parse Liberty BASIC 4 source into a flat instruction list.

Liberty BASIC is a line oriented language: ``GOTO``/``GOSUB`` need a flat
statement stream while structured statements (``IF``/``FOR``/``WHILE``/``DO``/
``SELECT CASE``/``SUB``) need block scoping.  The parser therefore emits a flat
list of instructions and patches jumps as blocks close, which gives both
features in one model.  Statements are split on ``:`` so one line can hold
several of them, and ``[labels]``/line numbers become jump targets.
"""

from __future__ import annotations

import re

from .errors import LBCompileError
from .expr import (
    Binary,
    CallExpr,
    Expr,
    HandleRef,
    Literal,
    StructField,
    StructPointer,
    Unary,
    VarRef,
)
from .lexer import EOF, IDENT, LABEL, NEWLINE, NUMBER, OP, STRING, Token, tokenize
from .program import Instr, Program, Routine

BINOPS: dict[str, tuple[int, bool]] = {
    "or": (1, False),
    "and": (2, False),
    "xor": (2, False),
    "=": (3, False),
    "<>": (3, False),
    "<": (3, False),
    ">": (3, False),
    "<=": (3, False),
    ">=": (3, False),
    "+": (4, False),
    "-": (4, False),
    "*": (5, False),
    "/": (5, False),
    "mod": (5, False),
    "^": (6, True),
}

UNARY_PRECEDENCE = 7
NOT_PRECEDENCE = 3

BLOCK_TERMINATORS = {
    "else",
    "elseif",
    "else if",
    "end if",
    "next",
    "wend",
    "loop",
    "case",
    "end select",
    "end sub",
    "end function",
}

ROUTINE_PATTERN = re.compile(
    r"^[ \t]*(sub|function)[ \t]+([A-Za-z_][A-Za-z0-9_]*\$?)(?=[ \t]*\(|([ \t]+)|$)",
    re.IGNORECASE | re.MULTILINE,
)


class Cursor:
    """Small helper around a list of tokens for one statement."""

    __slots__ = ("tokens", "pos")

    def __init__(self, tokens: list[Token]):
        self.tokens = tokens
        self.pos = 0

    def peek(self, offset: int = 0) -> Token | None:
        index = self.pos + offset
        return self.tokens[index] if index < len(self.tokens) else None

    def next(self) -> Token:
        token = self.tokens[self.pos]
        self.pos += 1
        return token

    def at_end(self) -> bool:
        return self.pos >= len(self.tokens)

    def at_op(self, op: str) -> bool:
        token = self.peek()
        return token is not None and token.is_op(op)

    def at_word(self, word: str) -> bool:
        token = self.peek()
        return token is not None and token.is_word(word)

    def accept_op(self, op: str) -> bool:
        if self.at_op(op):
            self.pos += 1
            return True
        return False

    def accept_word(self, word: str) -> bool:
        if self.at_word(word):
            self.pos += 1
            return True
        return False

    def expect_op(self, op: str) -> Token:
        if not self.at_op(op):
            token = self.peek()
            found = "end of statement" if token is None else repr(token.value)
            raise LBCompileError(f"expected {op!r} but found {found}", self.line())
        return self.next()

    def expect_word(self, word: str) -> Token:
        if not self.at_word(word):
            token = self.peek()
            found = "end of statement" if token is None else repr(token.value)
            raise LBCompileError(f"expected {word.upper()} but found {found}", self.line())
        return self.next()

    def expect_ident(self, what: str = "variable name") -> Token:
        token = self.peek()
        if token is None or token.kind != IDENT:
            found = "end of statement" if token is None else repr(token.value)
            raise LBCompileError(f"expected a {what} but found {found}", self.line())
        return self.next()

    def line(self) -> int | None:
        token = self.peek()
        if token is None and self.tokens:
            token = self.tokens[-1]
        return token.line if token else None


class Segment:
    """One statement: a source line, or a colon separated part of a line."""

    __slots__ = ("tokens", "number")

    def __init__(self, tokens: list[Token], number: int):
        self.tokens = tokens
        self.number = number

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"Segment(line={self.number}, {[t.value for t in self.tokens]})"


class Parser:
    def __init__(self, source: str):
        self.source = source
        self.segments = self._split_segments(tokenize(source))
        self.index = 0
        self.code: list[Instr] = []
        self.labels: dict[str, int] = {}
        self.routines: dict[str, Routine] = {}
        self.global_names: set[str] = set()
        self.declared_arrays: set[str] = set()
        self.structs: set[str] = set()
        self.loop_stack: list[dict[str, object]] = []
        self.routine_stack: list[dict[str, object]] = []
        self.counter = 0
        self.current_line: int | None = None
        self.data: dict[str, list[object]] = {}
        self.data_labels: dict[str, int] = {}
        self.data_key = ""

    # ------------------------------------------------------------------ setup
    @staticmethod
    def _split_segments(tokens: list[Token]) -> list[Segment]:
        """Split the token stream into statements, honouring ':' separators."""
        segments: list[Segment] = []
        buffer: list[Token] = []
        for token in tokens:
            if token.kind == OP and token.value == ":":
                if buffer:
                    segments.append(Segment(buffer, buffer[0].line))
                buffer = []
                continue
            if token.kind in (NEWLINE, EOF):
                if buffer:
                    segments.append(Segment(buffer, buffer[0].line))
                buffer = []
                continue
            buffer.append(token)
        if buffer:
            segments.append(Segment(buffer, buffer[0].line))
        return segments

    def _prescan_routines(self) -> None:
        for match in ROUTINE_PATTERN.finditer(self.source):
            kind = match.group(1).lower()
            name = match.group(2).lower()
            self.routines.setdefault(name, Routine(name, [], kind, -1))

    # ----------------------------------------------------------------- public
    def parse(self) -> Program:
        self.data_labels["*:0"] = 0
        self._prescan_routines()
        self._block(set())
        self._emit("end")
        program = Program(
            self.code,
            self.labels,
            self.routines,
            self.global_names,
            self.declared_arrays,
            self.source,
            self.data,
            self.data_labels,
        )
        return program.resolve()

    # ---------------------------------------------------------------- helpers
    def _emit(self, op: str, **fields: object) -> int:
        instruction = Instr(op, self.current_line, **fields)
        self.code.append(instruction)
        return len(self.code) - 1

    def _unique(self, prefix: str) -> str:
        self.counter += 1
        return f"__{prefix}{self.counter}"

    def _patch(self, positions: list[int], target: int) -> None:
        for position in positions:
            self.code[position].target = target

    def _stop_key(self, line: Segment) -> str | None:
        first = line.tokens[0]
        if first.kind != IDENT:
            return None
        word = str(first.value).lower()
        second = line.tokens[1] if len(line.tokens) > 1 else None
        if word == "end" and second is not None and second.kind == IDENT:
            combined = f"end {str(second.value).lower()}"
            return combined if combined in BLOCK_TERMINATORS else None
        if word == "else" and second is not None and second.kind == IDENT:
            if str(second.value).lower() == "if":
                return "else if"
        return word if word in BLOCK_TERMINATORS else None

    def _block(self, stop: set[str]) -> str | None:
        while self.index < len(self.segments):
            line = self.segments[self.index]
            key = self._stop_key(line)
            if key and key in stop:
                return key
            if key:
                raise LBCompileError(f"unexpected {key.upper()}", line.number)
            self.index += 1
            self.current_line = line.number
            self._segment(line)
        return None

    def _segment(self, line: Segment) -> None:
        cursor = Cursor(line.tokens)
        self._labels(cursor)
        if cursor.at_end():
            return
        self.current_line = line.number
        self._statement(cursor)

    def _labels(self, cursor: Cursor) -> None:
        while not cursor.at_end():
            token = cursor.peek()
            if token.kind == LABEL:
                cursor.next()
                name = str(token.value).strip().lower()
                self.labels[name] = len(self.code)
                self.data_labels[f"{self.data_key}:{name}"] = len(
                    self.data.get(self.data_key, [])
                )
                continue
            if token.kind == NUMBER and float(token.value) == int(token.value):
                self.labels[str(int(float(token.value)))] = len(self.code)
                cursor.next()
                continue
            break

    # -------------------------------------------------------------- statements
    def _statement(self, cursor: Cursor) -> None:
        token = cursor.peek()
        assert token is not None
        if token.kind == OP and token.value == "#":
            self._handle_statement(cursor)
            return
        if token.kind == IDENT:
            if self._dotted_chain(cursor) is not None:
                self._assignment(cursor)
                return
            word = str(token.value).lower()
            handler = self.STATEMENTS.get(word)
            if handler is not None:
                handler(self, cursor)
                return
            if word in self.routines and not self._looks_like_assignment(cursor):
                self._routine_call(cursor)
                return
        self._assignment(cursor)

    @staticmethod
    def _looks_like_assignment(cursor: Cursor) -> bool:
        """``name = ...`` or ``name(...) = ...`` wins over a routine call."""
        position = cursor.pos + 1
        tokens = cursor.tokens
        if position < len(tokens) and tokens[position].is_op("("):
            depth = 0
            while position < len(tokens):
                token = tokens[position]
                if token.kind == OP and token.value == "(":
                    depth += 1
                elif token.kind == OP and token.value == ")":
                    depth -= 1
                    if depth == 0:
                        position += 1
                        break
                position += 1
        return position < len(tokens) and tokens[position].is_op("=")

    def _consume_rest(self, cursor: Cursor) -> None:
        if not cursor.at_end():
            token = cursor.peek()
            raise LBCompileError(f"unexpected {token.value!r} after statement", cursor.line())

    # ------------------------------------------------------------- assignment
    def _dotted_chain(self, cursor: Cursor) -> list[str] | None:
        """The parts of a name that carries periods, such as ``menu.offset``.

        A trailing ``struct`` belongs to STRUCT syntax, not to a variable name.
        """
        base = cursor.peek()
        if base is None or base.kind != IDENT:
            return None
        if str(base.value).lower() in self.structs:
            return None
        parts = [str(base.value).lower()]
        offset = 1
        while True:
            dot = cursor.peek(offset)
            part = cursor.peek(offset + 1)
            if dot is None or not dot.is_op(".") or part is None or part.kind != IDENT:
                break
            text = str(part.value).lower()
            if text == "struct":
                return None
            parts.append(text)
            offset += 2
        return parts if len(parts) > 1 else None

    def _dotted_name(self, cursor: Cursor) -> str | None:
        parts = self._dotted_chain(cursor)
        if parts is None:
            return None
        cursor.next()
        for _ in parts[1:]:
            cursor.next()
            cursor.next()
        return ".".join(parts)

    def _joined_expression(self, cursor: Cursor) -> Expr:
        """An expression a program also joins with ``;``, as Freeform does."""
        value = self._expression(cursor)
        while cursor.accept_op(";"):
            value = Binary("+", value, self._expression(cursor))
        return value

    def _assignment(self, cursor: Cursor) -> None:
        dotted = self._dotted_name(cursor)
        if dotted is not None:
            cursor.expect_op("=")
            value = self._joined_expression(cursor)
            self._consume_rest(cursor)
            self._emit("assign", name=dotted, indices=None, expr=value)
            return
        token = cursor.expect_ident()
        name = str(token.value)
        if cursor.at_op("."):
            target = self._struct_expression(cursor, name)
            if not isinstance(target, StructField):
                raise LBCompileError("only a STRUCT field can be assigned", cursor.line())
            cursor.expect_op("=")
            value = self._joined_expression(cursor)
            self._consume_rest(cursor)
            self._emit(
                "struct_assign",
                struct=target.struct,
                field=target.field,
                expr=value,
            )
            return
        indices: list[Expr] | None = None
        if cursor.at_op("("):
            indices = self._argument_list(cursor)
            self.declared_arrays.add(name.lower())
        cursor.expect_op("=")
        value = self._joined_expression(cursor)
        self._consume_rest(cursor)
        self._emit("assign", name=name, indices=indices, expr=value)

    def _struct_expression(self, cursor: Cursor, name: str) -> Expr:
        """``name.field.struct`` or ``name.struct`` after the struct name."""
        cursor.expect_op(".")
        token = cursor.peek()
        if token is None or token.kind != IDENT:
            raise LBCompileError("expected a STRUCT field after '.'", cursor.line())
        cursor.next()
        part = str(token.value)
        if part.lower() == "struct":
            return StructPointer(name)
        if not cursor.at_op("."):
            raise LBCompileError(
                f"STRUCT fields are spelled {name}.{part}.struct", cursor.line()
            )
        cursor.expect_op(".")
        tail = cursor.peek()
        if tail is None or tail.kind != IDENT or str(tail.value).lower() != "struct":
            raise LBCompileError(
                f"STRUCT fields are spelled {name}.{part}.struct", cursor.line()
            )
        cursor.next()
        return StructField(name, part)

    def _var_target(self, cursor: Cursor) -> tuple[str, list[Expr] | None]:
        token = cursor.expect_ident()
        name = str(token.value)
        indices = None
        if cursor.at_op("("):
            indices = self._argument_list(cursor)
            self.declared_arrays.add(name.lower())
        return name, indices

    # ------------------------------------------------------------------ print
    def _print(self, cursor: Cursor) -> None:
        cursor.accept_word("print")
        items, handle = self._print_items(cursor)
        self._emit("print", items=items, handle=handle)

    def _print_statement(self, cursor: Cursor, op: str) -> None:
        cursor.next()
        items, handle = self._print_items(cursor)
        self._emit(op, items=items, handle=handle)

    def _handle_statement(self, cursor: Cursor) -> None:
        """A statement that starts with a handle, such as ``#1 "!cls"``."""
        name = self._handle_ref(cursor)
        if cursor.at_op(",") or cursor.at_op(";"):
            cursor.next()
        items, _ = self._print_items(cursor)
        self._emit("print", items=items, handle=HandleRef(name))

    def _print_items(self, cursor: Cursor) -> tuple[list[tuple[Expr | None, str | None]], Expr | None]:
        handle: Expr | None = None
        if cursor.at_op("#"):
            name = self._handle_ref(cursor)
            handle = HandleRef(name)
            if cursor.at_op(",") or cursor.at_op(";"):
                cursor.next()
        items: list[tuple[Expr | None, str | None]] = []
        while not cursor.at_end() and not cursor.at_word("else"):
            token = cursor.peek()
            if token.kind == OP and token.value in (",", ";"):
                items.append((None, str(token.value)))
                cursor.next()
                continue
            expression = self._expression(cursor)
            separator = None
            token = cursor.peek()
            if token is not None and token.kind == OP and token.value in (",", ";"):
                separator = str(token.value)
                cursor.next()
            items.append((expression, separator))
        return items, handle

    def _lprint(self, cursor: Cursor) -> None:
        cursor.next()
        items, handle = self._print_items(cursor)
        self._emit("lprint", items=items, handle=handle)

    def _input(self, cursor: Cursor) -> None:
        cursor.next()
        handle: Expr | None = None
        if cursor.at_op("#"):
            cursor.next()
            handle_token = cursor.expect_ident("file handle")
            handle = HandleRef(str(handle_token.value))
            cursor.expect_op(",")
        prompt: Expr | None = None
        token = cursor.peek()
        if token is not None and token.kind == STRING:
            prompt = self._expression(cursor)
            if not (cursor.accept_op(";") or cursor.accept_op(",")):
                if not cursor.at_end():
                    raise LBCompileError("expected ; or , after the prompt", cursor.line())
        targets = []
        while True:
            name, indices = self._var_target(cursor)
            targets.append((name, indices))
            if cursor.at_op(",") or cursor.at_op(";"):
                cursor.next()
                if cursor.at_end():
                    break
                continue
            break
        if not targets:
            raise LBCompileError("INPUT needs at least one variable", cursor.line())
        self._consume_rest(cursor)
        self._emit("input", prompt=prompt, targets=targets, handle=handle)

    def _line_input(self, cursor: Cursor) -> None:
        cursor.next()
        cursor.expect_word("input")
        handle: Expr | None = None
        if cursor.at_op("#"):
            cursor.next()
            handle_token = cursor.expect_ident("file handle")
            handle = HandleRef(str(handle_token.value))
            cursor.expect_op(",")
        prompt: Expr | None = None
        token = cursor.peek()
        if token is not None and token.kind == STRING:
            prompt = self._expression(cursor)
            if not (cursor.accept_op(";") or cursor.accept_op(",")):
                if not cursor.at_end():
                    raise LBCompileError("expected ; after the prompt", cursor.line())
        name, indices = self._var_target(cursor)
        self._consume_rest(cursor)
        self._emit("line_input", prompt=prompt, name=name, indices=indices, handle=handle)

    # -------------------------------------------------------------------- dim
    def _dim(self, cursor: Cursor) -> None:
        cursor.next()
        entries: list[tuple[str, list[Expr]]] = []
        while True:
            token = cursor.expect_ident()
            name = str(token.value)
            cursor.expect_op("(")
            sizes: list[Expr] = []
            while True:
                sizes.append(self._expression(cursor))
                if cursor.accept_op(","):
                    continue
                break
            cursor.expect_op(")")
            self.declared_arrays.add(name.lower())
            entries.append((name, sizes))
            if cursor.accept_op(","):
                continue
            break
        self._consume_rest(cursor)
        self._emit("dim", entries=entries)

    def _global(self, cursor: Cursor) -> None:
        cursor.next()
        while True:
            token = cursor.expect_ident()
            name = str(token.value).lower()
            self.global_names.add(name)
            if cursor.at_op("("):
                self._argument_list(cursor)
                self.declared_arrays.add(name)
            if cursor.accept_op(","):
                continue
            break
        self._consume_rest(cursor)
        self._emit("nop")

    # -------------------------------------------------------------- if / else
    def _if(self, cursor: Cursor) -> None:
        cursor.next()
        condition = self._expression(cursor)
        cursor.expect_word("then")
        if not cursor.at_end():
            self._inline_if(cursor, condition)
            return
        self._block_if(condition)

    def _inline_if(self, cursor: Cursor, condition: Expr) -> None:
        then_tokens: list[Token] = []
        else_tokens: list[Token] = []
        depth = 0
        target = then_tokens
        while not cursor.at_end():
            token = cursor.next()
            if token.kind == OP and token.value == "(":
                depth += 1
            elif token.kind == OP and token.value == ")":
                depth -= 1
            if depth == 0 and token.is_word("else") and target is then_tokens:
                target = else_tokens
                continue
            target.append(token)
        if not then_tokens:
            raise LBCompileError("THEN needs a statement", cursor.line())
        test = self._emit("if_false", cond=condition, target=None)
        self._branch_body(then_tokens)
        if else_tokens:
            jump = self._emit("jump", target=None)
            self.code[test].target = len(self.code)
            self._branch_body(else_tokens)
            self.code[jump].target = len(self.code)
        else:
            self.code[test].target = len(self.code)

    def _branch_body(self, tokens: list[Token]) -> None:
        """``IF a THEN 100`` jumps to a line number, everything else is a statement."""
        if len(tokens) == 1 and tokens[0].kind == NUMBER:
            self._emit("jump", label=str(int(float(tokens[0].value))))
            return
        if len(tokens) == 1 and tokens[0].kind == LABEL:
            self._emit("jump", label=str(tokens[0].value).strip().lower())
            return
        self._statement(Cursor(tokens))

    def _block_if(self, condition: Expr) -> None:
        exits: list[int] = []
        while True:
            test = self._emit("if_false", cond=condition, target=None)
            key = self._block({"else", "else if", "elseif", "end if"})
            if key in ("else if", "elseif"):
                line = self.segments[self.index]
                self.index += 1
                self.current_line = line.number
                cursor = Cursor(line.tokens)
                cursor.next()
                if key == "else if":
                    cursor.next()
                condition = self._expression(cursor)
                cursor.expect_word("then")
                if not cursor.at_end():
                    raise LBCompileError("ELSE IF cannot take a statement", line.number)
                exits.append(self._emit("jump", target=None))
                self.code[test].target = len(self.code)
                continue
            if key == "else":
                line = self.segments[self.index]
                self.index += 1
                self.current_line = line.number
                cursor = Cursor(line.tokens)
                cursor.next()
                self._consume_rest(cursor)
                exits.append(self._emit("jump", target=None))
                self.code[test].target = len(self.code)
                self._block({"end if"})
                self._expect_terminator("end if")
            else:
                self._expect_terminator("end if")
                self.code[test].target = len(self.code)
            self._patch(exits, len(self.code))
            return

    def _expect_terminator(self, key: str) -> None:
        if self.index >= len(self.segments):
            raise LBCompileError(f"missing {key.upper()}", self.current_line)
        line = self.segments[self.index]
        actual = self._stop_key(line)
        if actual != key:
            raise LBCompileError(
                f"expected {key.upper()} but found {actual or 'statement'}", line.number
            )
        self.index += 1

    # -------------------------------------------------------------------- for
    def _for(self, cursor: Cursor) -> None:
        cursor.next()
        token = cursor.expect_ident()
        variable = str(token.value)
        cursor.expect_op("=")
        start = self._expression(cursor)
        cursor.expect_word("to")
        end = self._expression(cursor)
        step = None
        if cursor.accept_word("step"):
            step = self._expression(cursor)
        self._consume_rest(cursor)
        loop_id = self.counter
        self.counter += 1
        init = self._emit(
            "for_init", var=variable, start=start, end=end, step=step, loop_id=loop_id
        )
        self.loop_stack.append({"kind": "for", "exits": [], "id": loop_id})
        self._block({"next"})
        self._expect_terminator("next")
        line = self.segments[self.index - 1]
        closing = Cursor(line.tokens)
        closing.next()
        if not closing.at_end():
            name_token = closing.expect_ident()
            if str(name_token.value).lower() != variable.lower():
                raise LBCompileError(
                    f"NEXT {name_token.value} does not match FOR {variable}", line.number
                )
        self._emit("for_next", loop_id=loop_id, body=init + 1)
        exit_target = self._emit("for_pop", loop_id=loop_id)
        context = self.loop_stack.pop()
        self._patch(context["exits"], exit_target)  # type: ignore[arg-type]
        self.code[init].exit_target = exit_target

    # ------------------------------------------------------------------ while
    def _while(self, cursor: Cursor) -> None:
        cursor.next()
        condition = self._expression(cursor)
        self._consume_rest(cursor)
        test = self._emit("if_false", cond=condition, target=None)
        self.loop_stack.append({"kind": "while", "exits": []})
        self._block({"wend"})
        self._expect_terminator("wend")
        self._emit("jump", target=test)
        after = len(self.code)
        self.code[test].target = after
        context = self.loop_stack.pop()
        self._patch(context["exits"], after)  # type: ignore[arg-type]

    def _do(self, cursor: Cursor) -> None:
        cursor.next()
        pretest: tuple[str, Expr] | None = None
        if cursor.at_word("while"):
            cursor.next()
            pretest = ("while", self._expression(cursor))
            self._consume_rest(cursor)
        elif cursor.at_word("until"):
            cursor.next()
            pretest = ("until", self._expression(cursor))
            self._consume_rest(cursor)
        start = len(self.code)
        test = None
        if pretest is not None:
            mode, condition = pretest
            test = self._emit(
                "if_false" if mode == "while" else "if_true", cond=condition, target=None
            )
        self.loop_stack.append({"kind": "do", "exits": []})
        self._block({"loop"})
        self._expect_terminator("loop")
        line = self.segments[self.index - 1]
        closing = Cursor(line.tokens)
        closing.next()
        if closing.accept_word("until"):
            condition = self._expression(closing)
            self._emit("if_false", cond=condition, target=start)
        elif closing.accept_word("while"):
            condition = self._expression(closing)
            self._emit("if_true", cond=condition, target=start)
        else:
            self._emit("jump", target=start)
        after = len(self.code)
        if test is not None:
            self.code[test].target = after
        context = self.loop_stack.pop()
        self._patch(context["exits"], after)  # type: ignore[arg-type]

    # ----------------------------------------------------------------- select
    def _select(self, cursor: Cursor) -> None:
        cursor.next()
        cursor.accept_word("case")
        value = self._expression(cursor)
        self._consume_rest(cursor)
        slot = self._unique("sel")
        self._emit("select_store", slot=slot, expr=value)
        self.loop_stack.append({"kind": "select", "exits": []})
        pending: list[int] = []
        end_jumps: list[int] = []
        first_case = True
        while True:
            key = self._block({"case", "end select"})
            if key is None:
                raise LBCompileError("missing END SELECT", self.current_line)
            if not first_case:
                end_jumps.append(self._emit("jump", target=None))
            self._patch(pending, len(self.code))
            pending = []
            if key == "end select":
                self._expect_terminator("end select")
                break
            first_case = False
            line = self.segments[self.index]
            self.index += 1
            self.current_line = line.number
            case_cursor = Cursor(line.tokens)
            case_cursor.next()
            specs, default = self._case_specs(case_cursor)
            pending = [
                self._emit("case_test", slot=slot, specs=specs, default=default, target=None)
            ]
        after = len(self.code)
        self._patch(end_jumps, after)
        context = self.loop_stack.pop()
        self._patch(context["exits"], after)  # type: ignore[arg-type]

    def _case_specs(self, cursor: Cursor) -> tuple[list[tuple[str, object, object]], bool]:
        if cursor.accept_word("else"):
            self._consume_rest(cursor)
            return [], True
        if cursor.accept_word("is"):
            token = cursor.peek()
            if token is None or token.kind != OP or token.value not in (
                "=",
                "<>",
                "<",
                ">",
                "<=",
                ">=",
            ):
                raise LBCompileError("CASE IS needs a comparison", cursor.line())
            cursor.next()
            return [("cmp", str(token.value), self._expression(cursor))], False
        specs: list[tuple[str, object, object]] = []
        while True:
            first = self._expression(cursor)
            if cursor.accept_word("to"):
                last = self._expression(cursor)
                specs.append(("range", first, last))
            else:
                specs.append(("eq", first, None))
            if cursor.accept_op(","):
                continue
            break
        self._consume_rest(cursor)
        return specs, False

    # ------------------------------------------------------- sub / function
    def _sub(self, cursor: Cursor) -> None:
        self._routine_definition(cursor, "sub")

    def _function(self, cursor: Cursor) -> None:
        self._routine_definition(cursor, "function")

    def _parameter_name(self, cursor: Cursor) -> str:
        """A parameter name, which may carry periods, as Freeform's do."""
        dotted = self._dotted_name(cursor)
        if dotted is not None:
            return dotted
        return str(cursor.expect_ident("parameter name").value)

    def _routine_definition(self, cursor: Cursor, kind: str) -> None:
        cursor.next()
        token = cursor.expect_ident("routine name")
        name = str(token.value)
        params: list[str] = []
        byref: set[int] = set()
        if cursor.accept_op("("):
            while not cursor.at_op(")"):
                reference = cursor.accept_word("byref")
                parameter = self._parameter_name(cursor)
                if reference:
                    byref.add(len(params))
                params.append(parameter)
                if not cursor.accept_op(","):
                    break
            cursor.expect_op(")")
        else:
            while not cursor.at_end():
                reference = cursor.accept_word("byref")
                parameter = self._parameter_name(cursor)
                if reference:
                    byref.add(len(params))
                params.append(parameter)
                if not cursor.accept_op(","):
                    break
        self._consume_rest(cursor)
        skip = self._emit("jump", target=None)
        routine = self.routines.get(name.lower())
        if routine is None:
            routine = Routine(name.lower(), params, kind, len(self.code))
            self.routines[name.lower()] = routine
        else:
            routine.params = params
            routine.kind = kind
            routine.is_function = kind == "function"
            routine.start = len(self.code)
        routine.byref = byref
        self._emit("enter", routine=routine)
        self.routine_stack.append({"kind": kind, "exits": [], "routine": routine})
        previous_key = self.data_key
        self.data_key = name.lower()
        self._block({f"end {kind}"})
        self.data_key = previous_key
        self._expect_terminator(f"end {kind}")
        return_index = self._emit("routine_end", routine=routine)
        context = self.routine_stack.pop()
        self._patch(context["exits"], return_index)  # type: ignore[arg-type]
        self.code[skip].target = len(self.code)

    def _routine_call(self, cursor: Cursor) -> None:
        token = cursor.next()
        name = str(token.value)
        routine = self.routines.get(name.lower())
        if routine is None:
            raise LBCompileError(
                f"{name} is not a SUB or FUNCTION in this program", cursor.line()
            )
        args: list[Expr] = []
        if cursor.at_op("("):
            args = self._argument_list(cursor)
        elif not cursor.at_end():
            while True:
                args.append(self._expression(cursor))
                if cursor.accept_op(","):
                    continue
                break
        self._consume_rest(cursor)
        self._emit("call", routine=routine, args=args)

    def _call(self, cursor: Cursor) -> None:
        cursor.next()
        self._routine_call(cursor)

    # ------------------------------------------------------------- jumps etc.
    def _goto(self, cursor: Cursor) -> None:
        cursor.next()
        label = self._label_operand(cursor)
        self._emit("jump", label=label)

    def _gosub(self, cursor: Cursor) -> None:
        cursor.next()
        label = self._label_operand(cursor)
        self._emit("gosub", label=label)

    def _return(self, cursor: Cursor) -> None:
        cursor.next()
        label = None
        if not cursor.at_end():
            label = self._label_operand(cursor)
        self._emit("return", label=label)

    def _label_operand(self, cursor: Cursor) -> str:
        token = cursor.peek()
        if token is None:
            raise LBCompileError("missing label", cursor.line())
        if token.kind == IDENT:
            cursor.next()
            return str(token.value).lower()
        if token.kind == NUMBER:
            cursor.next()
            return str(int(float(token.value)))
        if token.kind == LABEL:
            cursor.next()
            return str(token.value).strip().lower()
        if token.kind == STRING:
            cursor.next()
            return str(token.value).strip().lower()
        raise LBCompileError("missing label", token.line)

    def _exit(self, cursor: Cursor) -> None:
        cursor.next()
        token = cursor.expect_ident()
        what = str(token.value).lower()
        if what in ("for", "while", "do", "select"):
            for context in reversed(self.loop_stack):
                if context["kind"] == what:
                    context["exits"].append(self._emit("jump", target=None))  # type: ignore[union-attr]
                    return
        if what in ("sub", "function"):
            for context in reversed(self.routine_stack):
                if context["kind"] == what:
                    context["exits"].append(self._emit("jump", target=None))  # type: ignore[union-attr]
                    return
        raise LBCompileError(f"EXIT {what.upper()} outside its block", cursor.line())

    # --------------------------------------------------------- files & drawing
    def _open(self, cursor: Cursor) -> None:
        cursor.next()
        spec = self._expression(cursor)
        while cursor.accept_op(";"):
            spec = Binary("+", spec, self._expression(cursor))
        cursor.accept_op(",")
        cursor.expect_word("for")
        mode_token = cursor.expect_ident("open mode")
        mode = str(mode_token.value).lower()
        style = ""
        if "_" in mode:
            mode, _, style = mode.partition("_")
            style = "_" + style
        handle = None
        if cursor.accept_word("as"):
            cursor.expect_op("#")
            handle = str(cursor.expect_ident("file handle").value)
        length = None
        if cursor.accept_word("len"):
            cursor.accept_op("=")
            length = self._expression(cursor)
        self._consume_rest(cursor)
        self._emit("open", spec=spec, mode=mode, handle=handle, length=length, style=style)

    def _close(self, cursor: Cursor) -> None:
        cursor.next()
        handles: list[str] = []
        while cursor.accept_op("#"):
            handles.append(str(cursor.expect_ident("file handle").value))
            if not cursor.accept_op(","):
                break
        self._consume_rest(cursor)
        self._emit("close", handles=handles)

    # -------------------------------------------------------------------- misc
    def _nop(self, cursor: Cursor) -> None:
        while not cursor.at_end():
            cursor.next()
        self._emit("nop")

    def _notice(self, cursor: Cursor) -> None:
        cursor.next()
        items: list[Expr] = []
        while not cursor.at_end():
            items.append(self._expression(cursor))
            if not (cursor.accept_op(";") or cursor.accept_op(",")):
                break
        self._consume_rest(cursor)
        self._emit("notice", items=items)

    def _confirm(self, cursor: Cursor) -> None:
        cursor.next()
        message = self._expression(cursor)
        target = None
        if cursor.accept_op(";") or cursor.accept_op(","):
            target = self._var_target(cursor)
        self._consume_rest(cursor)
        self._emit("confirm", expr=message, confirm_target=target)

    def _prompt(self, cursor: Cursor) -> None:
        cursor.next()
        message = self._expression(cursor)
        cursor.expect_op(";")
        name, indices = self._var_target(cursor)
        self._consume_rest(cursor)
        self._emit("prompt", expr=message, name=name, indices=indices)

    def _end(self, cursor: Cursor) -> None:
        cursor.next()
        if not cursor.at_end():
            token = cursor.peek()
            raise LBCompileError(f"unexpected {token.value!r} after END", cursor.line())
        self._emit("end")

    def _stop(self, cursor: Cursor) -> None:
        cursor.next()
        self._consume_rest(cursor)
        self._emit("end")

    def _randomize(self, cursor: Cursor) -> None:
        cursor.next()
        seed = None
        if not cursor.at_end():
            seed = self._expression(cursor)
        self._consume_rest(cursor)
        self._emit("randomize", expr=seed)

    def _wait(self, cursor: Cursor) -> None:
        cursor.next()
        milliseconds = None
        if not cursor.at_end():
            milliseconds = self._expression(cursor)
        self._consume_rest(cursor)
        self._emit("wait", expr=milliseconds)

    # ------------------------------------------------------------ handle paths
    def _handle_ref(self, cursor: Cursor) -> str:
        cursor.expect_op("#")
        token = cursor.peek()
        if token is None or token.kind != IDENT:
            found = "end of statement" if token is None else repr(token.value)
            raise LBCompileError(f"expected a handle after # but found {found}", cursor.line())
        cursor.next()
        return str(token.value)

    @staticmethod
    def _split_handle(name: str) -> tuple[str, str]:
        base, _, ext = name.partition(".")
        return base, ext

    def _handler(self, cursor: Cursor) -> str:
        token = cursor.peek()
        if token is None:
            raise LBCompileError("expected an event handler", cursor.line())
        if token.kind == LABEL:
            cursor.next()
            return f"[{str(token.value).strip()}]"
        if token.kind == IDENT:
            cursor.next()
            return str(token.value)
        if token.kind == STRING:
            cursor.next()
            text = str(token.value).strip()
            return text if text.startswith("[") else f"[{text}]"
        raise LBCompileError("expected an event handler", token.line)

    def _at_corner(self, cursor: Cursor) -> bool:
        token = cursor.peek()
        return token is not None and token.kind == IDENT and str(token.value).lower() in (
            "ul",
            "ur",
            "ll",
            "lr",
        )

    def _corner(self, cursor: Cursor) -> str:
        token = cursor.expect_ident("corner")
        corner = str(token.value).lower()
        if corner not in ("ul", "ur", "ll", "lr"):
            raise LBCompileError(f"{corner.upper()} is not a corner (UL, UR, LL, LR)", token.line)
        return corner

    def _numbers(self, cursor: Cursor, minimum: int, maximum: int) -> list[Expr]:
        values: list[Expr] = []
        while len(values) < maximum and cursor.at_op(","):
            cursor.next()
            values.append(self._expression(cursor))
        if len(values) < minimum:
            raise LBCompileError(
                f"expected {minimum} more value(s) after the comma", cursor.line()
            )
        return values

    def _array_ref(self, cursor: Cursor) -> str:
        token = cursor.expect_ident("array name")
        name = str(token.value)
        cursor.expect_op("(")
        cursor.accept_op(")")
        self.declared_arrays.add(name.lower())
        return name

    def _at_array_ref(self, cursor: Cursor) -> bool:
        token = cursor.peek()
        after = cursor.peek(1)
        return (
            token is not None
            and token.kind == IDENT
            and after is not None
            and after.is_op("(")
        )

    # ---------------------------------------------------------------- controls
    def _control(self, cursor: Cursor, kind: str) -> None:
        cursor.next()
        window, ext = self._split_handle(self._handle_ref(cursor))
        spec: dict[str, object] = {"kind": kind, "window": window, "name": ext}
        if kind == "button":
            self._separator(cursor)
            spec["label"] = self._expression(cursor)
            self._separator(cursor)
            if self._at_corner(cursor):
                spec["handler"] = Literal("")
            else:
                spec["handler"] = Literal(self._handler(cursor))
                self._separator(cursor)
            spec["corner"] = Literal(self._corner(cursor))
            spec["geometry"] = self._numbers(cursor, 2, 4)
        elif kind == "bmpbutton":
            self._separator(cursor)
            spec["source"] = self._expression(cursor)
            self._separator(cursor)
            if self._at_corner(cursor):
                spec["handler"] = Literal("")
            else:
                spec["handler"] = Literal(self._handler(cursor))
                self._separator(cursor)
            spec["corner"] = Literal(self._corner(cursor))
            spec["geometry"] = self._numbers(cursor, 2, 2)
        elif kind in ("checkbox", "radiobutton"):
            self._separator(cursor)
            spec["label"] = self._expression(cursor)
            self._separator(cursor)
            if self._at_corner(cursor):
                spec["handler"] = Literal("")
                spec["handler2"] = Literal("")
            else:
                spec["handler"] = Literal(self._handler(cursor))
                self._separator(cursor)
                spec["handler2"] = Literal(
                    "" if self._at_corner(cursor) else self._handler(cursor)
                )
            spec["geometry"] = self._numbers(cursor, 4, 4)
        elif kind in ("groupbox", "statictext"):
            self._separator(cursor)
            spec["label"] = self._expression(cursor)
            spec["geometry"] = self._numbers(cursor, 4, 4)
        elif kind in ("textbox", "texteditor", "graphicbox"):
            spec["geometry"] = self._numbers(cursor, 4, 4)
        elif kind in ("listbox", "combobox"):
            self._separator(cursor)
            spec["array"] = Literal(self._array_ref(cursor))
            self._separator(cursor)
            spec["handler"] = Literal(self._handler(cursor))
            spec["geometry"] = self._numbers(cursor, 4, 4)
        else:  # pragma: no cover - defensive
            raise LBCompileError(f"unknown control type {kind}", cursor.line())
        self._consume_rest(cursor)
        self._emit("control", spec=spec)

    def _separator(self, cursor: Cursor) -> None:
        """Separate the parts of a control declaration.

        Liberty BASIC documents commas here but also accepts declarations that
        leave one out, as Freeform3's preview buttons do.
        """
        cursor.accept_op(",")

    # ---------------------------------------------------------------- controls
    def _button(self, cursor: Cursor) -> None:
        self._control(cursor, "button")

    def _bmpbutton(self, cursor: Cursor) -> None:
        self._control(cursor, "bmpbutton")

    def _checkbox(self, cursor: Cursor) -> None:
        self._control(cursor, "checkbox")

    def _radiobutton(self, cursor: Cursor) -> None:
        self._control(cursor, "radiobutton")

    def _groupbox(self, cursor: Cursor) -> None:
        self._control(cursor, "groupbox")

    def _statictext(self, cursor: Cursor) -> None:
        self._control(cursor, "statictext")

    def _textbox(self, cursor: Cursor) -> None:
        self._control(cursor, "textbox")

    def _texteditor(self, cursor: Cursor) -> None:
        self._control(cursor, "texteditor")

    def _graphicbox(self, cursor: Cursor) -> None:
        self._control(cursor, "graphicbox")

    def _listbox(self, cursor: Cursor) -> None:
        self._control(cursor, "listbox")

    def _combobox(self, cursor: Cursor) -> None:
        self._control(cursor, "combobox")

    # ------------------------------------------------------------------- menus
    def _menu_items(self, cursor: Cursor) -> list[tuple[Expr | None, Expr | None]]:
        items: list[tuple[Expr | None, Expr | None]] = []
        while True:
            if not cursor.accept_op(","):
                break
            if cursor.at_op("|"):
                cursor.next()
                items.append((None, None))
                continue
            text = self._expression(cursor)
            if cursor.at_op(","):
                save = cursor.pos
                cursor.next()
                token = cursor.peek()
                if token is not None and token.kind in (LABEL, IDENT):
                    items.append((text, Literal(self._handler(cursor))))
                    continue
                cursor.pos = save
            items.append((text, None))
        return items

    def _menu(self, cursor: Cursor) -> None:
        cursor.next()
        window, ext = self._split_handle(self._handle_ref(cursor))
        cursor.expect_op(",")
        title = self._expression(cursor)
        items = self._menu_items(cursor)
        self._consume_rest(cursor)
        self._emit("menu", window=window, ext=ext, title=title, items=items)

    def _popupmenu(self, cursor: Cursor) -> None:
        cursor.next()
        items: list[tuple[Expr | None, Expr | None]] = []
        while not cursor.at_end():
            if cursor.at_op("|"):
                cursor.next()
                items.append((None, None))
            else:
                text = self._expression(cursor)
                handler: Expr | None = None
                if cursor.accept_op(","):
                    token = cursor.peek()
                    if token is not None and token.kind in (LABEL, IDENT):
                        handler = Literal(self._handler(cursor))
                items.append((text, handler))
            if not cursor.accept_op(","):
                break
        if not items:
            raise LBCompileError("POPUPMENU needs at least one item", cursor.line())
        self._consume_rest(cursor)
        self._emit("popupmenu", items=items)

    # ------------------------------------------------------- data & statements
    def _data(self, cursor: Cursor) -> None:
        cursor.next()
        values: list[object] = []
        while not cursor.at_end():
            expression = self._unary(cursor)
            if isinstance(expression, Literal):
                values.append(expression.value)
            elif isinstance(expression, Unary) and isinstance(expression.operand, Literal):
                if expression.op == "-":
                    values.append(-float(expression.operand.value))  # type: ignore[arg-type]
                else:
                    values.append(float(expression.operand.value))  # type: ignore[arg-type]
            else:
                raise LBCompileError("DATA needs literal values", cursor.line())
            if not cursor.accept_op(","):
                break
        self._consume_rest(cursor)
        self.data.setdefault(self.data_key, []).extend(values)
        self._emit("nop")

    def _read(self, cursor: Cursor) -> None:
        cursor.next()
        targets: list[tuple[str, list[Expr] | None]] = []
        while True:
            targets.append(self._var_target(cursor))
            if cursor.accept_op(","):
                continue
            break
        self._consume_rest(cursor)
        self._emit("read", targets=targets)

    def _restore(self, cursor: Cursor) -> None:
        cursor.next()
        label = None
        if not cursor.at_end():
            label = self._label_operand(cursor)
        self._consume_rest(cursor)
        self._emit("restore", key=self.data_key, data_label=label)

    def _sort(self, cursor: Cursor) -> None:
        cursor.next()
        name = self._array_ref(cursor)
        values = self._numbers(cursor, 2, 3)
        self._consume_rest(cursor)
        self._emit("sort", name=name, values=values)

    def _field(self, cursor: Cursor) -> None:
        cursor.next()
        handle = self._handle_ref(cursor)
        fields: list[tuple[Expr, str]] = []
        while cursor.accept_op(","):
            length = self._expression(cursor)
            cursor.expect_word("as")
            name = str(cursor.expect_ident("field variable").value)
            fields.append((length, name))
        self._consume_rest(cursor)
        self._emit("field", handle=handle, fields=fields)

    def _record_statement(self, cursor: Cursor, op: str) -> None:
        cursor.next()
        handle = self._handle_ref(cursor)
        cursor.expect_op(",")
        record = self._expression(cursor)
        self._consume_rest(cursor)
        self._emit(op, handle=handle, record=record)

    def _get(self, cursor: Cursor) -> None:
        self._record_statement(cursor, "get")

    def _gettrim(self, cursor: Cursor) -> None:
        self._record_statement(cursor, "gettrim")

    def _put(self, cursor: Cursor) -> None:
        self._record_statement(cursor, "put")

    def _seek(self, cursor: Cursor) -> None:
        self._record_statement(cursor, "seek")

    # ------------------------------------------------------- files and the rest
    def _kill(self, cursor: Cursor) -> None:
        cursor.next()
        spec = self._expression(cursor)
        self._consume_rest(cursor)
        self._emit("kill", spec=spec)

    def _files(self, cursor: Cursor) -> None:
        cursor.next()
        spec = self._expression(cursor)
        pattern: Expr | None = None
        if cursor.accept_op(","):
            if not self._at_array_ref(cursor):
                pattern = self._expression(cursor)
                cursor.expect_op(",")
            name = self._array_ref(cursor)
        else:
            raise LBCompileError("FILES needs an array such as info$()", cursor.line())
        self._consume_rest(cursor)
        self._emit("files", spec=spec, pattern=pattern, name=name)

    def _mkdir(self, cursor: Cursor) -> None:
        cursor.next()
        spec = self._expression(cursor)
        self._consume_rest(cursor)
        self._emit("mkdir", spec=spec)

    def _rmdir(self, cursor: Cursor) -> None:
        cursor.next()
        spec = self._expression(cursor)
        self._consume_rest(cursor)
        self._emit("rmdir", spec=spec)

    def _name(self, cursor: Cursor) -> None:
        cursor.next()
        old = self._expression(cursor)
        cursor.expect_word("as")
        new = self._expression(cursor)
        self._consume_rest(cursor)
        self._emit("name", old=old, new=new)

    def _run(self, cursor: Cursor) -> None:
        cursor.next()
        spec = self._joined_expression(cursor)
        mode: Expr | None = None
        if cursor.accept_op(","):
            mode = self._expression(cursor)
        self._consume_rest(cursor)
        self._emit("run", spec=spec, mode=mode)

    def _on(self, cursor: Cursor) -> None:
        cursor.next()
        first = cursor.expect_ident()
        what = str(first.value).lower()
        if what == "error":
            cursor.expect_word("goto")
            label = self._label_operand(cursor)
            self._consume_rest(cursor)
            self._emit("on_error", error_label=label)
            return
        raise LBCompileError(f"ON {what.upper()} is not supported", first.line)

    def _oncomerror(self, cursor: Cursor) -> None:
        cursor.next()
        label = None
        if not cursor.at_end():
            label = self._label_operand(cursor)
        self._consume_rest(cursor)
        self._emit("oncomerror", error_label=label)

    def _resume(self, cursor: Cursor) -> None:
        cursor.next()
        label = None
        if not cursor.at_end():
            label = self._label_operand(cursor)
        self._consume_rest(cursor)
        self._emit("resume", resume_label=label)

    def _timer(self, cursor: Cursor) -> None:
        cursor.next()
        milliseconds = self._expression(cursor)
        handler = None
        if cursor.accept_op(","):
            handler = Literal(self._handler(cursor))
        self._consume_rest(cursor)
        self._emit("timer", expr=milliseconds, handler=handler)

    def _scan(self, cursor: Cursor) -> None:
        cursor.next()
        self._consume_rest(cursor)
        self._emit("scan")

    def _single(self, cursor: Cursor, op: str) -> None:
        cursor.next()
        self._consume_rest(cursor)
        self._emit(op)

    def _beep(self, cursor: Cursor) -> None:
        self._single(cursor, "beep")

    def _cls(self, cursor: Cursor) -> None:
        self._single(cursor, "cls")

    def _dump(self, cursor: Cursor) -> None:
        self._single(cursor, "dump")

    def _stopmidi(self, cursor: Cursor) -> None:
        self._single(cursor, "stopmidi")

    def _printerdialog(self, cursor: Cursor) -> None:
        self._single(cursor, "printerdialog")

    def _titlebar(self, cursor: Cursor) -> None:
        cursor.next()
        text = self._expression(cursor)
        self._consume_rest(cursor)
        self._emit("titlebar", expr=text)

    def _mainwin(self, cursor: Cursor) -> None:
        cursor.next()
        values: list[Expr] = []
        while not cursor.at_end() and len(values) < 2:
            values.append(self._expression(cursor))
        self._consume_rest(cursor)
        self._emit("mainwin", values=values)

    def _locate(self, cursor: Cursor) -> None:
        cursor.next()
        column = self._expression(cursor)
        cursor.expect_op(",")
        row = self._expression(cursor)
        self._consume_rest(cursor)
        self._emit("locate", column=column, row=row)

    def _cursor(self, cursor: Cursor) -> None:
        cursor.next()
        token = cursor.expect_ident("cursor shape")
        self._consume_rest(cursor)
        self._emit("cursor", shape=Literal(str(token.value).lower()))

    def _trace(self, cursor: Cursor) -> None:
        cursor.next()
        level = self._expression(cursor)
        self._consume_rest(cursor)
        self._emit("trace", expr=level)

    def _stylebits(self, cursor: Cursor) -> None:
        cursor.next()
        handle = self._handle_ref(cursor)
        values: list[Expr] = []
        while cursor.accept_op(",") and len(values) < 4:
            values.append(self._expression(cursor))
        self._consume_rest(cursor)
        self._emit("stylebits", handle=handle, values=values)

    def _maphandle(self, cursor: Cursor) -> None:
        cursor.next()
        old = self._handle_ref(cursor)
        cursor.expect_op(",")
        if cursor.at_op("#"):
            new: Expr = Literal(self._handle_ref(cursor))
        else:
            new = self._expression(cursor)
        self._consume_rest(cursor)
        self._emit("maphandle", old=old, new=new)

    def _loadbmp(self, cursor: Cursor) -> None:
        cursor.next()
        name = self._expression(cursor)
        cursor.expect_op(",")
        source = self._expression(cursor)
        self._consume_rest(cursor)
        self._emit("loadbmp", name=name, source=source)

    def _unloadbmp(self, cursor: Cursor) -> None:
        cursor.next()
        name = self._expression(cursor)
        self._consume_rest(cursor)
        self._emit("unloadbmp", name=name)

    def _bmpsave(self, cursor: Cursor) -> None:
        cursor.next()
        name = self._expression(cursor)
        cursor.expect_op(",")
        path = self._expression(cursor)
        self._consume_rest(cursor)
        self._emit("bmpsave", name=name, path=path)

    def _playwave(self, cursor: Cursor) -> None:
        cursor.next()
        spec = self._expression(cursor)
        mode: Expr | None = None
        if cursor.accept_op(","):
            token = cursor.peek()
            if token is not None and token.kind == IDENT:
                cursor.next()
                mode = Literal(str(token.value).lower())
            else:
                mode = self._expression(cursor)
        self._consume_rest(cursor)
        self._emit("playwave", spec=spec, mode=mode)

    def _playmidi(self, cursor: Cursor) -> None:
        cursor.next()
        spec = self._expression(cursor)
        length: tuple[str, list[Expr] | None] | None = None
        if cursor.accept_op(","):
            length = self._var_target(cursor)
        self._consume_rest(cursor)
        self._emit("playmidi", spec=spec, length=length)

    def _readjoystick(self, cursor: Cursor) -> None:
        cursor.next()
        port = self._expression(cursor)
        self._consume_rest(cursor)
        self._emit("readjoystick", expr=port)

    def _filedialog(self, cursor: Cursor) -> None:
        cursor.next()
        title = self._expression(cursor)
        cursor.expect_op(",")
        template = self._expression(cursor)
        cursor.expect_op(",")
        target = self._var_target(cursor)
        self._consume_rest(cursor)
        self._emit("filedialog", title=title, template=template, var=target)

    def _colordialog(self, cursor: Cursor) -> None:
        cursor.next()
        start = self._expression(cursor)
        cursor.expect_op(",")
        target = self._var_target(cursor)
        self._consume_rest(cursor)
        self._emit("colordialog", start=start, var=target)

    def _fontdialog(self, cursor: Cursor) -> None:
        cursor.next()
        start = self._expression(cursor)
        cursor.expect_op(",")
        target = self._var_target(cursor)
        self._consume_rest(cursor)
        self._emit("fontdialog", start=start, var=target)

    def _typed_argument(self, cursor: Cursor) -> tuple[Expr, str]:
        expression = self._expression(cursor)
        cursor.expect_word("as")
        token = cursor.expect_ident("CALLDLL type")
        type_name = str(token.value).lower()
        if type_name == "struct" and isinstance(expression, VarRef):
            return StructPointer(expression.name), type_name
        return expression, type_name

    def _calldll(self, cursor: Cursor) -> None:
        cursor.next()
        handle = self._handle_ref(cursor)
        cursor.expect_op(",")
        name = self._expression(cursor)
        arguments: list[tuple[Expr, str]] = []
        while cursor.accept_op(","):
            arguments.append(self._typed_argument(cursor))
        if not arguments:
            raise LBCompileError(
                "CALLDLL needs a result variable, as in result as long", cursor.line()
            )
        result = self._call_result(arguments[-1], "CALLDLL", cursor)
        self._consume_rest(cursor)
        self._emit(
            "calldll", handle=handle, name=name, args=arguments[:-1], result=result
        )

    def _call_result(
        self, argument: tuple[Expr, str], statement: str, cursor: Cursor
    ) -> tuple[str, list[Expr] | None, str]:
        expression, type_name = argument
        if not isinstance(expression, VarRef):
            raise LBCompileError(
                f"{statement} needs a variable for its result, as in result as long",
                cursor.line(),
            )
        return expression.name, None, type_name

    def _callfn(self, cursor: Cursor) -> None:
        cursor.next()
        address = self._expression(cursor)
        arguments: list[tuple[Expr, str]] = []
        while cursor.accept_op(","):
            arguments.append(self._typed_argument(cursor))
        if not arguments:
            raise LBCompileError(
                "CALLFN needs a result variable, as in result as long", cursor.line()
            )
        result = self._call_result(arguments[-1], "CALLFN", cursor)
        self._consume_rest(cursor)
        self._emit("callfn", address=address, args=arguments[:-1], result=result)

    def _struct(self, cursor: Cursor) -> None:
        cursor.next()
        token = cursor.expect_ident("struct name")
        name = str(token.value).lower()
        self.structs.add(name)
        fields: list[tuple[str, str]] = []
        while cursor.accept_op(","):
            field_token = cursor.expect_ident("struct field")
            field = str(field_token.value)
            cursor.expect_word("as")
            type_token = cursor.expect_ident("struct field type")
            field_type = str(type_token.value).lower()
            size = self._struct_field_size(cursor)
            if size:
                field_type = f"{field_type}[{size}]"
            fields.append((field, field_type))
        if not fields:
            raise LBCompileError("STRUCT needs at least one field", cursor.line())
        self._consume_rest(cursor)
        self._emit("struct", name=name, fields=fields)

    def _struct_field_size(self, cursor: Cursor) -> int:
        """The N of a STRUCT field written as ``name as char[N]``, or 0."""
        token = cursor.peek()
        if token is not None and token.kind == LABEL:
            text = str(token.value).strip()
            if text.isdigit() and int(text) > 0:
                cursor.next()
                return int(text)
            raise LBCompileError(
                "STRUCT array fields need a numeric size, as in name as char[128]",
                cursor.line(),
            )
        if cursor.accept_op("["):
            count = cursor.next()
            if count.kind != NUMBER:
                raise LBCompileError(
                    "STRUCT array fields need a numeric size, as in name as char[128]",
                    cursor.line(),
                )
            cursor.expect_op("]")
            return int(float(count.value))
        return 0

    def _callback(self, cursor: Cursor) -> None:
        cursor.next()
        token = cursor.expect_ident("callback address variable")
        address = str(token.value)
        cursor.expect_op(",")
        routine_token = cursor.expect_ident("callback function")
        routine = str(routine_token.value).lower()
        types: list[str] = []
        cursor.expect_op("(")
        if not cursor.at_op(")"):
            while True:
                type_token = cursor.expect_ident("callback argument type")
                types.append(str(type_token.value).lower())
                if not cursor.accept_op(","):
                    break
        cursor.expect_op(")")
        result_type = "long"
        if cursor.accept_op(","):
            result_token = cursor.expect_ident("callback return type")
            result_type = str(result_token.value).lower()
        self._consume_rest(cursor)
        self._emit(
            "callback",
            address=address,
            routine=routine,
            types=types,
            result_type=result_type,
        )

    def _out(self, cursor: Cursor) -> None:
        cursor.next()
        port = self._expression(cursor)
        cursor.expect_op(",")
        value = self._expression(cursor)
        self._consume_rest(cursor)
        self._emit("out", port=port, value=value)

    def _unsupported(self, cursor: Cursor) -> None:
        token = cursor.peek()
        raise LBCompileError(f"{str(token.value).upper()} is not supported", token.line)

    STATEMENTS = {
        "rem": _nop,
        "print": _print,
        "lprint": _lprint,
        "input": _input,
        "line": _line_input,
        "dim": _dim,
        "redim": _dim,
        "let": lambda self, cursor: (cursor.next(), self._assignment(cursor)),
        "if": _if,
        "for": _for,
        "while": _while,
        "do": _do,
        "select": _select,
        "goto": _goto,
        "gosub": _gosub,
        "return": _return,
        "end": _end,
        "stop": _stop,
        "call": _call,
        "sub": _sub,
        "function": _function,
        "open": _open,
        "close": _close,
        "notice": _notice,
        "confirm": _confirm,
        "prompt": _prompt,
        "randomize": _randomize,
        "wait": _wait,
        "global": _global,
        "exit": _exit,
        "nomainwin": _nop,
        "run": _run,
        "on": _on,
        "oncomerror": _oncomerror,
        "resume": _resume,
        "data": _data,
        "read": _read,
        "restore": _restore,
        "sort": _sort,
        "field": _field,
        "get": _get,
        "gettrim": _gettrim,
        "put": _put,
        "seek": _seek,
        "files": _files,
        "kill": _kill,
        "mkdir": _mkdir,
        "rmdir": _rmdir,
        "name": _name,
        "timer": _timer,
        "scan": _scan,
        "beep": _beep,
        "cls": _cls,
        "dump": _dump,
        "stopmidi": _stopmidi,
        "printerdialog": _printerdialog,
        "titlebar": _titlebar,
        "mainwin": _mainwin,
        "locate": _locate,
        "cursor": _cursor,
        "trace": _trace,
        "stylebits": _stylebits,
        "maphandle": _maphandle,
        "loadbmp": _loadbmp,
        "unloadbmp": _unloadbmp,
        "bmpsave": _bmpsave,
        "playwave": _playwave,
        "playmidi": _playmidi,
        "readjoystick": _readjoystick,
        "filedialog": _filedialog,
        "colordialog": _colordialog,
        "fontdialog": _fontdialog,
        "calldll": _calldll,
        "callfn": _callfn,
        "struct": _struct,
        "callback": _callback,
        "out": _out,
        "button": _button,
        "bmpbutton": _bmpbutton,
        "checkbox": _checkbox,
        "radiobutton": _radiobutton,
        "groupbox": _groupbox,
        "statictext": _statictext,
        "textbox": _textbox,
        "texteditor": _texteditor,
        "graphicbox": _graphicbox,
        "listbox": _listbox,
        "combobox": _combobox,
        "menu": _menu,
        "popupmenu": _popupmenu,
    }

    # -------------------------------------------------------------- expressions
    def _expression(self, cursor: Cursor, min_precedence: int = 0) -> Expr:
        left = self._unary(cursor)
        while True:
            token = cursor.peek()
            if token is None:
                break
            operator = self._binary_operator(token)
            if operator is None:
                break
            precedence, right_assoc = BINOPS[operator]
            if precedence < min_precedence:
                break
            cursor.next()
            next_min = precedence if right_assoc else precedence + 1
            right = self._expression(cursor, next_min)
            left = Binary(operator, left, right)
        return left

    @staticmethod
    def _binary_operator(token: Token) -> str | None:
        if token.kind == OP and token.value in (
            "+",
            "-",
            "*",
            "/",
            "^",
            "=",
            "<",
            ">",
            "<=",
            ">=",
            "<>",
        ):
            return str(token.value)
        if token.kind == IDENT and str(token.value).lower() in ("and", "or", "xor", "mod"):
            return str(token.value).lower()
        return None

    def _unary(self, cursor: Cursor) -> Expr:
        token = cursor.peek()
        if token is not None and token.kind == OP and token.value in ("-", "+"):
            cursor.next()
            operand = self._expression(cursor, UNARY_PRECEDENCE)
            return Unary(str(token.value), operand)
        if token is not None and token.is_word("not"):
            cursor.next()
            operand = self._expression(cursor, NOT_PRECEDENCE)
            return Unary("not", operand)
        return self._primary(cursor)

    def _primary(self, cursor: Cursor) -> Expr:
        token = cursor.peek()
        if token is None:
            raise LBCompileError("expression expected", cursor.line())
        if token.kind == NUMBER:
            cursor.next()
            return Literal(float(token.value))
        if token.kind == STRING:
            cursor.next()
            return Literal(str(token.value))
        if token.kind == OP and token.value == "(":
            cursor.next()
            inner = self._expression(cursor)
            cursor.expect_op(")")
            return inner
        if token.kind == OP and token.value == "#":
            cursor.next()
            name = cursor.expect_ident("file handle")
            return HandleRef(str(name.value))
        if token.kind == IDENT:
            dotted = self._dotted_name(cursor)
            if dotted is not None:
                return VarRef(dotted)
            cursor.next()
            name = str(token.value)
            if cursor.at_op("("):
                return CallExpr(name, tuple(self._argument_list(cursor)))
            if cursor.at_op("."):
                return self._struct_expression(cursor, name)
            return VarRef(name)
        raise LBCompileError(f"unexpected {token.value!r} in an expression", token.line)

    def _argument_list(self, cursor: Cursor) -> list[Expr]:
        cursor.expect_op("(")
        args: list[Expr] = []
        if cursor.accept_op(")"):
            return args
        while True:
            args.append(self._expression(cursor))
            if cursor.accept_op(","):
                continue
            break
        cursor.expect_op(")")
        return args


def parse(source: str) -> Program:
    return Parser(source).parse()


__all__ = ["Parser", "parse", "Cursor", "Segment"]
