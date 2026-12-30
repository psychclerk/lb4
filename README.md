# lb4 — Liberty BASIC 4 in Python + wxPython

A Liberty BASIC 4 interpreter written in Python: the core language, the graphics
command language, `SUB`/`FUNCTION`, labels and line numbers, and text files —
plus a DPI-aware wxPython IDE that runs programs on a worker thread, collects
their console output, and opens real graphics windows driven by
`PRINT #handle, "line 10 10 200 200"` style commands.

![The IDE with the built in demo program](docs/ide.png)

![The same program drawing into a graphics window](docs/ide-graphics.png)

![Console output collected in the output pane](docs/ide-output.png)

The renderer is shared by the window and the bitmap backend, so the same program
can be written to a PNG (`OPEN "out.png" FOR graphics`) — this image was produced
by replaying the command list of `examples/graphics.bas`:

![Rendered with the same command list](docs/graphics.png)

## What works

| Area | Status |
| --- | --- |
| `PRINT` / `INPUT` / `LINE INPUT`, `;` and `,` zones | yes |
| `LET` and implicit assignment, `$` string typing, case-insensitive names | yes |
| `IF/THEN/ELSE/ELSE IF/END IF`, inline `IF ... THEN ... ELSE ...`, `IF ... THEN <line>` | yes |
| `FOR/NEXT/STEP`, `WHILE/WEND`, `DO/LOOP` (`UNTIL`, `WHILE`, pre and post test) | yes |
| `SELECT CASE` with lists, `TO` ranges, `IS` comparisons, `CASE ELSE` | yes |
| `GOTO`/`GOSUB`/`RETURN`, `[labels]`, numeric line numbers | yes |
| `SUB`/`FUNCTION` with parameters, local scope, `GLOBAL`, recursion | yes |
| `EXIT FOR/WHILE/DO/SELECT/SUB/FUNCTION` | yes |
| `DIM`, multi-dimensional numeric and string arrays, auto dimensioning | yes |
| Files: `OPEN ... FOR INPUT/OUTPUT/APPEND`, `CLOSE`, `EOF`, `INPUT$` | yes |
| Graphics: `OPEN ... FOR graphics[_nsb]`, the command string language | yes |
| Drawing to an image file: `OPEN "out.png" FOR graphics` | yes |
| `NOTICE`, `CONFIRM`, `PROMPT`, `WAIT`, `WAIT ms`, `RANDOMIZE` | yes |
| `LPRINT`, binary/random files, UI widgets, `ON ERROR`, DLL calls | no |

Anything in the last row is reported as a clear syntax or runtime error instead
of silently doing nothing. See "Known limitations" for the exact gaps.

## Install and run

```bash
python -m pip install -e ".[gui]"     # wxPython is only needed for the IDE
lbide                                 # start the IDE
lbide examples/graphics.bas           # start the IDE with a program loaded
lb4py examples/hello.bas              # run in the terminal
lb4py -e 'print "hi"; 2^10'           # run a one liner
lb4py --check examples/sieve.bas      # parse only
lb4py --dump examples/loops.bas       # show the compiled instruction list
python -m liberty_basic               # same as lbide
```

Without wxPython the interpreter and the command line runner still work; only
the IDE and on-screen graphics are unavailable (`lb4py` then draws into a no-op
surface, and `OPEN "x.png" FOR graphics` says that it needs wxPython).

## The IDE

* Scintilla editor with BASIC syntax highlighting (statements, intrinsics,
  graphics words, strings, numbers, comments), line numbers, 4-space indentation.
* Toolbar and menu: New/Open/Save, Run (F5), Stop (Shift+F5), Clear (Ctrl+L),
  language help (F1), and the bundled demo.
* Programs run on a worker thread; output is marshalled to the output pane,
  errors are shown with their line number and highlighted in the editor, and the
  Stop button sets a flag the interpreter polls.
* `OPEN "title" FOR graphics` creates a separate window; `TRAPCLOSE [label]`
  branches back into the program, and `WAIT` idles until such an event arrives.
* DPI awareness: `SetProcessDpiAwareness(PER_MONITOR_AWARE_V2)` on Windows before
  wx starts, `FromDIP` for every size and margin, a DPI-scaled drawing transform
  for graphics coordinates, and `EVT_DPI_CHANGED` to re-apply editor metrics when
  a window moves to another monitor.

## A short language tour

```basic
'Hello world, Liberty BASIC style
nomainwin
WindowWidth = 320
WindowHeight = 240

open "Demo" for graphics as #g
print #g, "trapclose [quit]"
print #g, "down; fill white; color darkblue; size 3"
print #g, "line 20 200 300 200; box 40 60 120 180"
print #g, "color darkred; circlefilled 220 120 45"
print #g, "place 20 30; \Hello!"
print #g, "flush"
wait

[quit]
close #g
end
```

`examples/` holds runnable programs for loops, `SUB`/`FUNCTION`, `GOSUB`,
arrays (a sieve), files and graphics.

## Graphics command language

Commands are separated by `;` and use the same strings Liberty BASIC takes:

```
cls            fill <color>      color <name|r g b>   backcolor <color>
size w [h]     line x1 y1 x2 y2  box x1 y1 x2 y2      boxfilled ...
circle x y r   circlefilled ...  place x y            \text
set x y        font "face" size [bold] [italic]       flush
down  up       trapclose [label]  getbmp "file.png"
```

Colours can be Liberty BASIC names (`black blue brown cyan darkblue darkcyan
darkgray darkgreen darkpink darkred darkyellow gray green ltblue ...`) or three
numbers (`color 200 30 60`).

## Architecture

```
liberty_basic/
  lexer.py     tokens; names are folded to lower case (the language is case insensitive)
  parser.py    line/colon statements -> flat instruction list, jumps patched as blocks close
  program.py   Instr / Routine / Program (labels resolved to instruction indices)
  expr.py      expression nodes
  runtime.py   the interpreter loop, scopes, files, graphics handles, ProgramIO
  builtins.py  intrinsic functions
  graphics.py  graphics command parser, colour table, headless backend
  wxgfx.py     wx renderer, graphics window, bitmap backend, GETBMP
  ide.py       the wxPython IDE (DPI aware, worker thread, output bridge)
  cli.py       lb4py entry point
  help_text.py the in-app language reference
tests/         lexer, parser, runtime, builtins, files, graphics, programs, cli, IDE
```

The parser emits a flat instruction stream because `GOTO` needs one, and patches
jump targets as blocks close, so structured statements and line numbers coexist.
Programs run on a program counter in `Interpreter.execute`; a stop flag and an
instruction budget keep runaway programs under control, and `WAIT` idles until a
window event branches.

## Tests

```bash
python -m pytest                     # 97 passed, 1 skipped headless
python -m pytest tests/test_ide.py   # + IDE tests when a display is available
```

The IDE tests skip themselves when wxPython or a display is missing, so the suite
runs in headless CI.  With a display they build the real frame, run a program,
stop an endless loop, check error line reporting, marshal `NOTICE`, exercise the
graphics window and render a command list to PNG.

## Known limitations

These are the places where this is *not* a complete Liberty BASIC 4 system:

* No UI widgets (`BUTTON`, `LISTBOX`, `MENU`, `GRAPHICBOX`, …), no event model
  beyond `TRAPCLOSE`, and no `ON ERROR` handling.
* Binary and random access files are not implemented; text files are.
* Arrays passed to `SUB`/`FUNCTION` are copied like scalars, so a subroutine
  cannot sort a caller's array in place.
* `LPRINT`, DLL calls, timers with `WHEN`, and the graphical UI designer are out
  of scope.
* No true type metrics matching: text placement is per-pixel, glyph widths differ
  slightly from the original implementation.
* Numbers are IEEE doubles formatted with up to ten decimals, which matches for
  the usual cases but not for every magnitude.

Liberty BASIC itself is a closed-source commercial product, so this is an
independent implementation of its documented language, not a copy of its code.
