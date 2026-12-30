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
from .expr import Binary, CallExpr, Expr, HandleRef, Literal, Unary, VarRef
from .lexer import EOF, IDENT, LABEL, NEWLINE, NUMBER, OP, STRING, Token, tokenize
from .program import Instr, Program, Routine

BINOPS: dict[str, tuple[int, bool]] = {
    "or": (1, False),
    "and": (2, False),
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
    r"^[ \t]*(sub|function)[ \t]+([A-Za-z_][A-Za-z0-9_]*\$?)[ \t]*(\(|$)",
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
        self.loop_stack: list[dict[str, object]] = []
        self.routine_stack: list[dict[str, object]] = []
        self.counter = 0
        self.current_line: int | None = None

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
                self.labels[str(token.value).strip().lower()] = len(self.code)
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
        if token.kind == IDENT:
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
    def _assignment(self, cursor: Cursor) -> None:
        token = cursor.expect_ident()
        name = str(token.value)
        indices: list[Expr] | None = None
        if cursor.at_op("("):
            indices = self._argument_list(cursor)
            self.declared_arrays.add(name.lower())
        cursor.expect_op("=")
        value = self._expression(cursor)
        self._consume_rest(cursor)
        self._emit("assign", name=name, indices=indices, expr=value)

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
        handle: Expr | None = None
        if cursor.at_op("#"):
            cursor.next()
            handle_token = cursor.expect_ident("file handle")
            handle = HandleRef(str(handle_token.value))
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
        self._emit("print", items=items, handle=handle)

    def _lprint(self, cursor: Cursor) -> None:
        self._print(cursor)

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

    def _routine_definition(self, cursor: Cursor, kind: str) -> None:
        cursor.next()
        token = cursor.expect_ident("routine name")
        name = str(token.value)
        params: list[str] = []
        if cursor.accept_op("("):
            while not cursor.at_op(")"):
                param = cursor.expect_ident("parameter name")
                params.append(str(param.value))
                if not cursor.accept_op(","):
                    break
            cursor.expect_op(")")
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
        self._emit("enter", routine=routine)
        self.routine_stack.append({"kind": kind, "exits": [], "routine": routine})
        self._block({f"end {kind}"})
        self._expect_terminator(f"end {kind}")
        return_index = self._emit("routine_end", routine=routine)
        context = self.routine_stack.pop()
        self._patch(context["exits"], return_index)  # type: ignore[arg-type]
        self.code[skip].target = len(self.code)

    def _routine_call(self, cursor: Cursor) -> None:
        token = cursor.next()
        name = str(token.value)
        routine = self.routines[name.lower()]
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
        cursor.expect_word("for")
        mode_token = cursor.expect_ident("open mode")
        mode = str(mode_token.value).lower()
        handle = None
        if cursor.accept_word("as"):
            cursor.expect_op("#")
            handle = str(cursor.expect_ident("file handle").value)
        self._consume_rest(cursor)
        self._emit("open", spec=spec, mode=mode, handle=handle)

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
        message = self._expression(cursor)
        self._consume_rest(cursor)
        self._emit("notice", expr=message)

    def _confirm(self, cursor: Cursor) -> None:
        cursor.next()
        message = self._expression(cursor)
        target = None
        if cursor.accept_op(";") or cursor.accept_op(","):
            target = self._var_target(cursor)
        self._consume_rest(cursor)
        self._emit("confirm", expr=message, target=target)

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

    def _unsupported(self, cursor: Cursor) -> None:
        token = cursor.peek()
        raise LBCompileError(f"{str(token.value).upper()} is not supported", token.line)

    STATEMENTS = {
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
        "on": _unsupported,
        "run": _nop,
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
        if token.kind == IDENT and str(token.value).lower() in ("and", "or", "mod"):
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
            cursor.next()
            name = str(token.value)
            if cursor.at_op("("):
                return CallExpr(name, tuple(self._argument_list(cursor)))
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
