"""Reference text shown by the IDE's Help window."""

from __future__ import annotations

LANGUAGE_HELP = """\
LIBERTY BASIC 4 INTERPRETER - SUPPORTED LANGUAGE

Statements
  Assignment         x = 5, a$(3) = "hi", grid(i, j) = 42
  PRINT              print "a"; x, y$        (; joins, , moves to the next zone)
  PRINT #handle      console output, file output or graphics commands
  INPUT              input "Name"; n$   /   input #f, a, b$
  LINE INPUT         line input "Text"; t$  /  line input #f, t$
  DIM                dim a(10), names$(5, 4)     (indices 0..n, 11 elements)
  IF                 if a > b then print "big" else print "small"
                     if a > b then / ... / else / ... / end if
                     if a > b then 500          (jump to a line number)
  FOR/NEXT           for i = 1 to 10 step 2 ... next i
  WHILE/WEND         while a < 10 ... wend
  DO/LOOP            do ... loop  /  loop until cond  /  loop while cond
                     do while cond ... loop  /  do until cond ... loop
  SELECT CASE        select case n / case 1, 2 / case 5 to 9 / case is > 20 /
                     case else / end select
  GOTO/GOSUB         goto [label]  /  goto 100  /  gosub [draw]  /  return
  Labels             [label]    and numeric line labels: 100 print "x"
  SUB/FUNCTION       sub draw(x, y) ... end sub
                     function double(n) / double = n * 2 / end function
                     call draw 10, 20      or      draw 10, 20
                     exit sub / exit function
  Loop control       exit for / exit while / exit do / exit select
  Files              open "a.txt" for input as #f
                     open "a.txt" for output as #f
                     open "a.txt" for append as #f
                     close #f      close      eof(#f)      input$(n, #f)
  Graphics           open "Title" for graphics as #g      (graphics_nsb too)
                     open "out.png" for graphics as #b    (draws to an image)
                     close #g
  Other              nomainwin, wait ms, wait, randomize seed, notice msg,
                     confirm "question"; ok, prompt "text"; answer$,
                     global x, y, end, stop
  Comments           ' comment      rem comment
  Separators         several statements on one line: x = 1 : y = 2

Expressions
  + - * / mod ^   = <> < > <= >=   and or not   ( )   "text"
  Numbers are doubles; strings end with $; names are case insensitive.

Intrinsic functions
  ABS INT FIX SQR SGN EXP LOG SIN COS TAN ASN ACS ATN PI RND
  LEN CHR$ ASC LEFT$ RIGHT$ MID$ INSTR UPPER$ LOWER$ UCASE$ LCASE$
  TRIM$ SPACE$ STRING$ STR$ VAL HEX$ WORD$ WORDCOUNT USING
  DATE$ TIME$ TIMER EOF INPUT$

Graphics commands (PRINT #handle, "...")
  cls  fill <color>  color <name|r g b>  backcolor <color>  size w [h]
  line x1 y1 x2 y2   box x1 y1 x2 y2   boxfilled ...   circle x y r
  circlefilled x y r   place x y   \\text   set x y   font "face" size bold
  flush  down  up  trapclose [label]  getbmp "file.png"
  Colors: black blue brown cyan darkblue darkcyan darkgray darkgreen darkpink
  darkred darkyellow gray green ltblue ltcyan ltgray ltgreen ltpink ltred
  ltyellow magenta pink red white yellow navy teal olive purple maroon
  orange gold silver

Window sizing
  WindowWidth = 520
  WindowHeight = 400
  open "Title" for graphics as #g        ' the variables above size the window

Not implemented: LPRINT, binary/random files, UI widgets (buttons, listboxes,
menus), DLL calls, event branches other than TRAPCLOSE, ON ERROR trapping.
"""

__all__ = ["LANGUAGE_HELP"]
