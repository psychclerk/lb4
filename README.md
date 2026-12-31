# lb4 — Liberty BASIC 4 in Python + wxPython

An independent implementation of the Liberty BASIC 4 language in Python: the core
language, `SUB`/`FUNCTION` with `BYREF`, `DATA`/`READ`, error trapping, sequential,
binary and random access files, the graphics command language with sprites, the
whole graphical user interface (windows, dialogs, text windows, every control,
menus, events, timers) and a DPI-aware wxPython IDE that runs programs on a worker
thread.

![The IDE with the built in demo program](docs/ide.png)

![The same program drawing into a graphics window](docs/ide-graphics.png)

![Console output collected in the output pane](docs/ide-output.png)

The renderer is shared by the window and the bitmap backend, so the same program
can be written to a PNG (`OPEN "out.png" FOR graphics`) — this image was produced
by replaying the command list of `examples/graphics.bas`:

![Rendered with the same command list](docs/graphics.png)

A window built with `BUTTON`, `CHECKBOX`, `LISTBOX`, `GROUPBOX`, `STATICTEXT`,
`TEXTBOX`, `GRAPHICBOX` and `MENU`, running in the IDE.  The preview is drawn with
graphics commands sent to the `graphicbox`:

![Controls of a Liberty BASIC dialog](docs/ide-controls.png)

Clicking a checkbox runs its event handler, which asks the control for its value
and shows the result with `NOTICE`:

![A notice opened from an event handler](docs/notice.png)

## What works

Every statement, function and command of the Liberty BASIC 4 command reference is
implemented, except the Windows-only API, hardware and serial port features:

| Area | Status |
| --- | --- |
| `PRINT` / `INPUT` / `LINE INPUT`, `;` and `,` zones, `TAB()` | yes |
| `LET` and implicit assignment, `$` string typing, case-insensitive names | yes |
| `IF/THEN/ELSE/ELSE IF/END IF`, inline `IF ... THEN ... ELSE ...`, `THEN <line>`, `THEN [label]` | yes |
| `FOR/NEXT/STEP`, `WHILE/WEND`, `DO/LOOP` (`UNTIL`, `WHILE`, pre and post test) | yes |
| `SELECT CASE` with lists, `TO` ranges, `IS` comparisons, `CASE ELSE`, `SELECT CASE` without an expression | yes |
| `GOTO`/`GOSUB`/`RETURN` (also `RETURN [label]`), `[labels]`, numeric line numbers | yes |
| `SUB`/`FUNCTION` with parameters, `BYREF`, local scope, `GLOBAL`, recursion | yes |
| `EXIT FOR/WHILE/DO/SELECT/SUB/FUNCTION` | yes |
| `DIM`/`REDIM`, multi-dimensional arrays, auto dimensioning, `SORT` (1D and 2D) | yes |
| `DATA`/`READ`/`RESTORE [label]`, `DATA` local to its routine | yes |
| Sequential files: `OPEN ... FOR INPUT/OUTPUT/APPEND`, `CLOSE`, `EOF`, `INPUT$`, `INPUTTO$` | yes |
| Binary files: `OPEN ... FOR BINARY`, `SEEK`, `LOC`, `LOF`, byte I/O | yes |
| Random files: `OPEN ... FOR RANDOM LEN=n`, `FIELD`, `GET`, `GETTRIM`, `PUT` | yes |
| File system: `FILES`, `KILL`, `MKDIR`, `RMDIR`, `NAME ... AS ...`, `RUN` | yes |
| `ON ERROR GOTO` / `RESUME` / `ERR` / `ERR$` with the documented error codes | yes |
| Windows: `OPEN ... FOR WINDOW/DIALOG/TEXT`, style suffixes, `MAPHANDLE`, `STYLEBITS` | yes |
| Controls: `BUTTON`, `BMPBUTTON`, `CHECKBOX`, `RADIOBUTTON`, `GROUPBOX`, `STATICTEXT`, `TEXTBOX`, `TEXTEDITOR`, `LISTBOX`, `COMBOBOX`, `GRAPHICBOX`, `MENU`, `POPUPMENU` | yes |
| Events: branch labels and subs, `TRAPCLOSE`, `RESIZEHANDLER`, `TIMER`, `SCAN`, `WAIT`, `INPUT` | yes |
| Graphicbox and graphics window input: `MOUSEMOVE`, `LEFTBUTTONDOWN`/`UP`, `RIGHTBUTTONDOWN`/`UP`, `CHARACTERINPUT` handlers with `MouseX`, `MouseY` and `Inkey$` | yes (from wx events) |
| Text window and text window commands (`!contents`, `!line`, `!select`, `!clipboard`, …) | yes |
| Graphics: `OPEN ... FOR graphics[_nsb|_nsbfont|_font]`, the command language, turtle pen | yes |
| Sprites: `ADDSPRITE` … `SPRITETRAVELXY`, masks, cycles, z-order, collisions | yes |
| `LOADBMP`/`UNLOADBMP`/`BMPSAVE`, `DRAW BMP`, `GETBMP`, `HBMP` (native handle) | yes (wx) |
| `NOTICE`, `CONFIRM`, `PROMPT`, `FILEDIALOG`, `COLORDIALOG`, `FONTDIALOG`, `PRINTERDIALOG` | yes |
| `LPRINT`/`DUMP`, `PrinterFont$`, `BEEP`, `PLAYWAVE` (`SYNC`/`ASYNCH`/`LOOP`, `""` stops), `PLAYMIDI file, length`, `STOPMIDI`, `MIDIPOS()` | yes (wx sound) |
| `EVAL`/`EVAL$`, `DECHEX$`, `HEXDEC`, `MAX`, `MIN`, `VERSION$`, `PLATFORM$`, `DEFAULTDIR$`, `DRIVES$`, `DISPLAYWIDTH/HEIGHT`, `INKEY$` | yes |
| `DATE$()` with `"mm/dd/yyyy"`, `"mm/dd/yy"`, `"yyyy/mm/dd"`, `"days"`, a date, or a day number; `TIME$()` with `"seconds"`, `"ms"` | yes |
| Arrays and structs shared by the main program and every `SUB`/`FUNCTION` | yes |
| `STYLEBITS` with the documented `_ES_*`, `_WS_*`, `_BS_*`, `_LBS_*` and `_SS_*` constants | yes (best effort, see below) |
| `REM` comments, `'` comments, `:` separators | yes |
| Windows API: `OPEN ... FOR DLL` (plus the `#user32`, `#kernel32`, `#gdi32`, `#winmm`, `#shell32`, `#comdlg32`, `#comctl32` default handles), `CALLDLL`, `CALLFN`, `STRUCT`, `CALLBACK`, `HWND()`, `WINSTRING()` | yes (real calls, see below) |
| Serial ports: `OPEN "COMn:baud,parity,data,stop,options" FOR RANDOM`, `PRINT #h`, `INPUT$`, `LOF`, `TXCOUNT`, `ONCOMERROR`, `Com`, `ComError$`, `ComPortNumber`, `ComErrorNumber` | yes (real port on Windows) |
| `INP(port)` / `OUT port, byte` with the `ntport` driver | yes (needs the driver) |

Nothing is silently ignored: a call that cannot work on the host raises an error
that names the missing piece.

`STYLEBITS` keeps every flag value in the window model, and the wxPython window
applies the ones GTK can honour: `_ES_PASSWORD`, `_ES_RIGHT`, `_ES_CENTRE`,
`_ES_READONLY` and `_ES_MULTILINE` on text boxes and text editors, `_SS_CENTER` /
`_SS_RIGHT` on statictexts and `_BS_LEFT` / `_BS_RIGHT` on buttons, `_LBS_SORT` on
listboxes, and `_WS_POPUP` plus the caption/system-menu/resize/minimize/maximize
frame bits on windows.  The `window_popup`, `window_nf`, `dialog`, `*_modal` and
`*_fs` suffixes also change the frame the wxPython renderer builds.

### Calling the Windows API

The whole DLL bridge is real, not a stub:

```basic
    open "user32" for dll as #user          ' or use the #user32 default handle
    h = hwnd(#main)
    calldll #user, "CloseWindow", h as long, result as boolean
    close #user

    struct winRect, orgX as long, orgY as long, cnrX as long, cnrY as long
    calldll #user, "GetWindowRect", h as long, winRect as struct, r as long
    print winRect.orgX.struct; ", "; winRect.orgY.struct

    callback address, enumProc(ulong, long), long
    calldll #user, "EnumWindows", address as ptr, 0 as long, r as long
```

`long`/`ulong`/`short`/`ushort`/`word`/`byte`/`double`/`ptr`/`struct`/`boolean`
keep their Windows widths, a `struct` field is read and written through
`name.field.struct`, `LEN()` gives the structure's size, `WINSTRING(ptr)` reads a
string back out of memory, and a string that ends in `CHR$(0)` is passed by
reference so the call can change it.  A field may also be a fixed size array,
`szCSDVersion as char[128]` or `points as long[4]`, which stays inline in the
structure: `WINSTRING(szCSDVersion.struct)` reads its text back.  On a host without those libraries the same
code raises an error that says so instead of failing obscurely.

The window calls a program makes about its own windows are the exception: on the
wx port `SetWindowTextA`, `MoveWindow`, `SetWindowPos`, `ShowWindow`,
`GetSystemMenu`/`GetMenuItemID`/`DeleteMenu` and `ShowScrollBar` are carried out
on the widget `HWND()` named, so programs that retitle a button, resize a dialog
or drop the maximize item from the system menu still work.  `HWND()` hands out a
stable number per window and control, using the platform handle where the port
has one.

A form program also asks the API about things that are not a widget yet: which
menu a window has, whether a modifier key is down, the short form of a path, the
folder the shell picked.  Those calls are answered on every host, with or without
a display, so a designer can get through its own startup and menu bookkeeping:
`GetParent`, `GetMenu`, `GetSubMenu`, `GetMenuItemID`, `CheckMenuItem`,
`GetActiveWindow`, `GetFocus`, `GetAsyncKeyState`, `SendMessageA`, `PostMessageA`,
`EnableWindow`, `MessageBeep`, `MessageBoxA`, `InitCommonControlsEx`,
`CreateWindowExA`, `GetShortPathNameA`, `SHBrowseForFolder`, `CoTaskMemFree` and
their neighbours.  A message box that nobody can see answers "no", which is what
a save prompt should do when it is asked headlessly.

### Files and folders

`OPEN`, `FILES`, `KILL`, `NAME`, `MKDIR`, `RMDIR`, `LOADBMP` and a `bmpbutton`'s
bitmap take a path the way Liberty BASIC writes one, so `bmp\button.bmp` and
`forms\invoice.ffd` name the same folders on Linux and macOS as they do on
Windows.  A name that really contains a backslash still wins, because the file is
tried as given first.

A relative path is relative to the program, not to the shell that started it, as
it is in Liberty BASIC: `lbide examples/freeform_designer.bas` loads
`examples/bmp/toolbar2.bmp` whatever the current directory is, and a program that
writes `numbers.txt` writes it beside its `.bas` file.  `DefaultDir$` reports that
folder.  The port resolves the path per program rather than changing the process
directory, so the IDE and the test suite are not pulled along.

### Serial ports

```basic
    com = 16384
    open "com2:19200,n,8,1,ds0" for random as #modem
    oncomerror [comFailed]
    print #modem, "ATZ"
    answer$ = input$(#modem, lof(#modem))
    close #modem

[comFailed] comerror$; comportnumber; comerrornumber
```

See "Known limitations" for the remaining behavioural differences.

## Install and run

```bash
python -m pip install -e ".[gui]"     # wxPython is only needed for the IDE
lbide                                 # start the IDE
lbide examples/window.bas             # a dialog with most of the controls
lbide examples/freeform.bas           # a form laid out the way FreeForm does
lbide examples/freeform_designer.bas  # the designer itself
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
* `OPEN "title" FOR window|dialog|text` builds real windows with real controls;
  clicks, selections, timers and close requests are queued and dispatched at
  `WAIT`, `INPUT` or `SCAN`, exactly as Liberty BASIC documents.
* DPI awareness: `SetProcessDpiAwareness(PER_MONITOR_AWARE_V2)` on Windows before
  wx starts, `FromDIP` for every size and margin, a DPI-scaled drawing transform
  for graphics coordinates, bitmaps drawn through it too, and `EVT_DPI_CHANGED` to
  re-apply editor metrics when a window moves to another monitor.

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

A dialog with an event handler and a text box:

```basic
statictext #main.label, "What is your name?", 10, 10, 160, 20
textbox #main.name, 10, 34, 160, 24
button #main.ok, "OK", [accepted], UL, 10, 70

open "Name getter" for dialog as #main
print #main, "trapclose [quit]"
print #main.name, "Ada"
wait

[accepted]
print #main.name, "!contents? who$"
notice "Hello "; who$
wait

[quit]
close #main
end
```

`print #handle, "!text"` puts text straight into a textbox, and into the entry
field of a combobox, which is how a form program fills a field it is not typing
into; `contents?` reads it back and `reload` refills a listbox or combobox from
its array.

`examples/` holds runnable programs for loops, `SUB`/`FUNCTION`, `GOSUB`,
arrays (a sieve), files, graphics, a full dialog window and
`freeform.bas`, a task list written the way the FreeForm designer lays a form
out: every control declared before `OPEN`, a listbox and combobox filled from
arrays whose element 0 is the item count, menus branching to labels, and a
`graphicbox` drawn with the graphics command language.

`freeform_designer.bas` is the other half of that story: a working form designer
in Liberty BASIC.  A bitmap button on its toolbar adds each kind of control, the
mouse picks and drags them, arrow keys nudge, Delete removes, Control properties
and Window properties edit what is picked, forms save and open as `.ffd` files,
and Produce code writes the Liberty BASIC source for the form you built - the
same source this port then runs.  It draws its mock window with the graphics
command language, in a flat light style rather than the 1995 bevels: an accent
coloured app icon, hairline borders under the bars, glyphs for minimise,
maximise and close, and fields painted white with a single grey rule.  The code
it produces asks for the same modern face, so a designed form does not fall back
to MS Sans Serif.  Its icons come from `examples/bmp/`, which it finds because a
program's relative paths are relative to its own folder:

```bash
lbide examples/freeform_designer.bas
lb4py examples/freeform_designer.bas    # same program, terminal output
```

That `bmp` folder also carries the bitmap names FreeForm303 itself loads
(`95sysbx.bmp`, `cmbobttn.bmp`, `button01.bmp` through `button26.bmp`,
`toolbar2.bmp` and the rest), so the original designer has its artwork here too.

## Graphics command language

Commands are separated by `;` and use the same strings Liberty BASIC takes:

```
cls            fill <color>      color <name|r g b>   backcolor <color>
size w [h]     line x1 y1 x2 y2  box x1 y1 x2 y2      boxfilled ...
circle x y r   circlefilled ...  ellipse w h  ellipsefilled w h
pie w h a1 a2  piefilled ...     place x y   goto x y   home
go d           turn a            north south east west  up  down
set x y        font "face" size [bold] [italic]   \text
flush [name]   segment name      discards/redraw/delsegment
posxy xVar yVar   stringwidth? text var   drawbmp name x y
when <event> [handler]   trapclose [label]   getbmp name x y w h
```

Sprites follow the documented model: `addsprite`, `spriteimage`, `spritexy`,
`spritevisible`, `spritescale`, `spriteorient`, `spriteoffset`, `spritemovexy`,
`spritetravelxy`, `cyclesprite [once]`, `centersprite`, `spriteround`,
`spritetofront`, `spritetoback`, `spritecollides`, `drawsprites`, `background`,
`backgroundxy`.  A sprite bitmap holds the mask in its top half, as in Liberty
BASIC, and the wx renderer composites it with alpha.

Colours can be Liberty BASIC names (`black blue brown cyan darkblue darkcyan
darkgray darkgreen darkpink darkred darkyellow gray green ltblue ...`) or three
numbers (`color 200 30 60`).

## Architecture

```
liberty_basic/
  lexer.py     tokens; names folded to lower case, handle paths (#win.ok), _ continuation
  parser.py    statements -> flat instruction list, jumps patched as blocks close
  program.py   Instr / Routine / Program (labels resolved to instruction indices, DATA)
  expr.py      expression nodes
  runtime.py   interpreter loop, scopes, error trapping, files, devices, events, ProgramIO
  builtins.py  intrinsic functions
  widgets.py   the window/control model and its command language (backend independent)
  wxwidgets.py the wx renderer for windows, dialogs and controls
  graphics.py  graphics command parser, colour table, sprite table, headless backend
  wxgfx.py     wx renderer, graphics window, bitmap backend, sprite compositing
  ide.py       the wxPython IDE (DPI aware, worker thread, output and dialog bridge)
  cli.py       lb4py entry point
  help_text.py the in-app language reference
tests/         lexer, parser, runtime, builtins, files, graphics, GUI, extras, programs, cli, IDE
```

The parser emits a flat instruction stream because `GOTO` needs one, and patches
jump targets as blocks close, so structured statements and line numbers coexist.
Programs run on a program counter in `Interpreter.execute`; a stop flag and an
instruction budget keep runaway programs under control, and `WAIT` idles until a
window event branches.  A branch that runs into its own `WAIT` hands control back
to the program it interrupted, so a `TIMER` branch cannot swallow the main flow,
while a program already sitting in `WAIT` simply waits again.  Windows keep all of their state in `widgets.Window`, so a
program behaves identically with the wx renderer, with the headless renderer used
by the test suite, or with no display at all.

## Tests

```bash
python -m pytest                     # the whole suite, headless
python -m pytest tests/test_ide.py   # + IDE tests when a display is available
```

The suite covers the language, files, error trapping, the graphics language and
sprites, and drives the GUI: it runs a program on a worker thread, injects button
clicks, checkbox toggles, menu choices and timers, and asserts what the program
printed.  The IDE tests skip themselves when wxPython or a display is missing, so
the suite runs in headless CI.  With a display they build the real frame, run a
program, stop an endless loop, check error line reporting, marshal `NOTICE`,
exercise the graphics window and render a command list to PNG.

## Known limitations

These are the places where this is *not* the original system:

* `STYLEBITS` stores every documented flag, but only the styles listed above reach
  the screen; the rest have no GTK equivalent.
* `INP()`/`OUT` need the `ntport` driver Liberty BASIC ships next to its own
  executable, and a real `OPEN "COMn:"` port needs Windows; both raise a clear
  error otherwise.
* Arrays passed to `SUB`/`FUNCTION` are copied like scalars unless the parameter
  is declared `BYREF`, which rebinds a variable, not an array element.
* Text metrics differ from the original GDI font matching, so `STRINGWIDTH?`
  approximates and printed text may break at different places.
* `WHEN` handlers on graphics windows fire from the wx mouse and keyboard events;
  the headless backend records them but has no input to report.
* `PLAYMIDI` and `PLAYWAVE` use the wx sound backend, so playback and the
  `MIDIPOS()` clock depend on the platform's mixer.
* `HBMP()` returns `wx.Bitmap.GetHandle()`, which is the real `HBITMAP` on
  Windows and `0` on the other ports, where wx keeps no such handle.
* Controls declared on a window opened `FOR graphics` are drawn over the canvas
  and driven from the window model, but Liberty BASIC itself warns that they
  misbehave in graphics windows, and the original GDI placement of a control on a
  drawing surface can differ by a pixel or two.
* Numbers are IEEE doubles formatted with up to ten decimals, which matches for
  the usual cases but not for every magnitude.
* `TRACE` levels are recorded but the IDE has no step debugger yet.

Liberty BASIC itself is a closed-source commercial product, so this is an
independent implementation of its documented language, not a copy of its code.
