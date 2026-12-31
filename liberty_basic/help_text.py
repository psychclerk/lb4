"""Reference text shown by the IDE's Help window."""

from __future__ import annotations

LANGUAGE_HELP = """\
LIBERTY BASIC 4 INTERPRETER - SUPPORTED LANGUAGE

Statements
  Assignment         x = 5, a$(3) = "hi", grid(i, j) = 42
  PRINT              print "a"; x, y$        (; joins, , moves to the next zone)
  PRINT #handle      console output, file, window, control or graphics commands
  LPRINT / DUMP      lprint "text" / dump    (collects a page and prints it)
  INPUT              input "Name"; n$   /   input #f, a, b$
  LINE INPUT         line input "Text"; t$  /  line input #f, t$
  DIM / REDIM        dim a(10), names$(5, 4)     (indices 0..n)
  IF                 if a > b then print "big" else print "small"
                     if a > b then / ... / else / ... / end if
                     if a > b then 500          (jump to a line number)
                     if a > b then [label]
  FOR/NEXT           for i = 1 to 10 step 2 ... next i
  WHILE/WEND         while a < 10 ... wend
  DO/LOOP            do ... loop  /  loop until cond  /  loop while cond
  SELECT CASE        select case n / case 1, 2 / case 5 to 9 / case is > 20 /
                     case else / end select
  GOTO/GOSUB         goto [label]  /  goto 100  /  gosub [draw]  /  return
  Labels             [label]    and numeric line labels: 100 print "x"
  SUB/FUNCTION       sub draw(x, y) ... end sub / sub draw x, y ... end sub
                     function double(n) / double = n * 2 / end function
                     byref parameters: sub swap byref a, byref b
                     call draw 10, 20      or      draw 10, 20
                     exit sub / exit function / exit for / exit while / exit do
  DATA/READ          data "one", 1, "two", 2   read a$, b   restore [part2]
  Files              open "a.txt" for input|output|append as #f
                     open "a.bin" for binary as #f      seek #f, pos
                     open "rec.dat" for random as #r len = 70
                     field #r, 20 as name$, 3 as age    get #r, 1
                     gettrim #r, 1    put #r, 1
                     close #f      eof(#f)   lof(#f)   loc(#f)
                     input$(#f, n)   inputto$(#f, ",")
  File system        files "*.txt", info$()   kill "a.txt"   mkdir "sub"
                     result = mkdir("sub")  result = rmdir("sub")  (DOS codes)
  Windows API        open "user32" for dll as #u   (or the #user32 default handle)
                     calldll #u, "CloseWindow", h as long, r as boolean
                     types: long ulong short ushort word byte double ptr
                            struct boolean void
                     struct winRect, orgX as long, orgY as long
                     winRect.orgX.struct = 10      print winRect.orgX.struct
                     len(winRect.struct)   winstring(ptr)   hwnd(#w)
                     callback addr, myFunc(long), long    callfn addr, ...
                     constants: _WS_* _WS_EX_* _ES_* _BS_* _LBS_* _SS_*
                                _R2_* _VK_* _SW_*
  Serial ports       open "COM2:9600,n,8,1,ds0" for random as #com
                     print #com, "ATZ"   data$ = input$(#com, lof(#com))
                     txcount(#com)   oncomerror [handler]   close #com
                     Com = 16384 sets the buffer   ComError$ ComPortNumber
                     ComErrorNumber describe a fault
                     rmdir "sub"   name "a" as "b"   run "program"
  Windows            open "Title" for window|dialog|text as #w
                     open "Title" for window_nf|dialog_modal|... as #w
                     WindowWidth/WindowHeight/UpperLeftX/UpperLeftY before OPEN
                     close #w   print #w, "trapclose [quit]"   maphandle #a, #b
  Controls           button, bmpbutton, checkbox, radiobutton, groupbox,
                     statictext, textbox, texteditor, listbox, combobox,
                     graphicbox, menu (all declared before OPEN)
                     menu titles and items may be bare words: menu #w, &File
                     listbox/combobox take an array: listbox #w.l, a$(, [pick]
  Events             branch labels [label] or subs for clicks, selections,
                     timer, close and resize events; scan processes events
                     without blocking; wait blocks until an event arrives
  Error trapping     on error goto [handler] / resume / err / err$
  Dialogs            filedialog "Open", "*.bas", name$   colordialog "red", c$
                     fontdialog "arial 10", f$   printerdialog
  Graphics           open "Title" for graphics as #g      (graphics_nsb too)
                     open "out.png" for graphics as #b    (draws to an image)
                     controls declared for #g are drawn over the canvas and the
                     menu is installed, so buttons and menus work on the window
                     line x1 y1 x2 y2   box|boxfilled x1 y1 [x2 y2]
                     circle|circlefilled r [x y r]   place x y   goto x y
                     a box or circle without every coordinate starts at the pen
  Devices            beep   playwave "x.wav" [, sync | async | loop]
                     sync (the default) waits for the clip, async returns at once,
                     loop repeats, playwave "" stops the sound that is playing
                     playmidi "x.mid", length   stopmidi   midipos()
                     playmidi stores the clip length in its variable and midipos()
                     returns how far playback has reached, in milliseconds
                     cursor normal|arrow|crosshair|hourglass|text
                     cls   titlebar "text"   mainwin columns [rows]
                     locate column, row   timer ms, [handler]
                     stylebits #main.name, add, remove [, addEx, removeEx]
                     records the documented _ES_* / _WS_* flags for a control or
                     window; the wxPython window applies _ES_PASSWORD, _ES_RIGHT,
                     _ES_CENTRE, _ES_READONLY, _ES_MULTILINE, _WS_POPUP and the
                     frame bits it can honour, the rest are kept in the model
  Other              nomainwin, wait ms, wait, randomize seed, notice msg,
                     confirm "question"; ok, prompt "text"; answer$, global x,
                     end, stop, trace n
  Comments           ' comment      rem comment   (REM runs to the end of the line)
  Continuation       trailing underscore at the end of a line, also after a word
  Separators         several statements on one line: x = 1 : y = 2

Expressions
  + - * / mod ^   = <> < > <= >=   and or xor not   ( )   "text"
  AND/OR/XOR/NOT are the bitwise operators Liberty BASIC documents.
  Numbers are doubles; strings end with $; names are case insensitive.

Intrinsic functions
  ABS INT FIX SQR SGN EXP LOG SIN COS TAN ASN ACS ATN PI RND
  LEN CHR$ ASC LEFT$ RIGHT$ MID$ INSTR UPPER$ LOWER$ UCASE$ LCASE$
  TRIM$ SPACE$ STRING$ STR$ VAL HEX$ DECHEX$ HEXDEC WORD$ WORDCOUNT USING
  MAX MIN EVAL EVAL$ TAB DATE$ TIME$ TIMER EOF INPUT$ INPUTTO$ LOF LOC
  ERR ERR$ VERSION$ PLATFORM$ COMMANDLINE$ DEFAULTDIR$ DRIVES$
  DISPLAYWIDTH DISPLAYHEIGHT INKEY$ HWND HBMP TXCOUNT MIDIPOS
  HWND() and HBMP() return the platform's native window and bitmap handles;
  HBMP() is 0 where the platform exposes no bitmap handle (anywhere but Windows)
  DATE$() "Nov 30, 1999"   DATE$("mm/dd/yyyy"|"mm/dd/yy"|"yyyy/mm/dd")
  DATE$("days") days since 1901   DATE$("4/1/2002") days for a date
  DATE$(36980) "04/01/2002"       TIME$()   TIME$("seconds"|"ms")

Special variables
  WindowWidth WindowHeight UpperLeftX UpperLeftY DisplayWidth DisplayHeight
  BackgroundColor$ ForegroundColor$ TextboxColor$ TexteditorColor$
  ListboxColor$ ComboboxColor$ PrinterFont$ PrinterName$ PrintCopies
  PrintCollate Err Err$ Joy1x Joy1y Joy1z Joy1button1 Joy1button2 (and Joy2)
  MouseX MouseY hold the pointer position over a graphicbox or graphics window and
  Inkey$ the key typed there (control keys use the documented names, such as "Alt")

Text window and texteditor commands
  !cls  !contents text  !contents #file  !contents? var$  !copy  !cut
  !paste  !insert var$  !line n var$  !lines count  !modified? var$
  !origin column row  !origin? columnVar rowVar  !select column row
  !selectall  !selection? var$  !setfocus  !trapclose [label]  !font spec

Control commands
  all controls        locate x y w h   font spec   enable   disable
                      show   hide   setfocus   refresh
  button              "new caption"    bitmap name (bmpbutton)
  checkbox/radiobutton set   reset   value? var$
  textbox             "contents"   contents? var$
  listbox/combobox    select text   selectindex n   selection? var$
                      selectionindex? var   reload   singleclickselect
  graphicbox          every graphics command below

Graphics commands (PRINT #handle, "...")
  cls  fill <color>  color <name|r g b>  backcolor <color>  size w [h]
  line x1 y1 x2 y2   box x1 y1 x2 y2   boxfilled ...   circle x y r
  circlefilled x y r   ellipse w h   ellipsefilled w h   pie w h a1 a2
  piefilled w h a1 a2   place x y   goto x y   home   go d   turn a
  north south east west   down up   set x y   rule eor|noeor
  \\text   font "face" size bold italic   drawbmp name x y   flush [name]
  segment name   delsegment name   redraw name   discard
  posxy xVar yVar   stringwidth? text var   getbmp name x y w h
  when event [handler]   trapclose [handler]   setfocus   autoresize
  Sprites: addsprite name bmp...   spriteimage name bmp   spritexy name x y
  spritexy? name x y   spritevisible name on|off   spritescale name percent
  spriteorient name normal|flip|mirror|rotate180   spriteoffset name dx dy
  spritemovexy name dx dy   spritetravelxy name x y speed [handler]
  cyclesprite name n [once]   centersprite name   spriteround name
  spritetofront name   spritetoback name   spritecollides name list$
  drawsprites   background bmp   backgroundxy x y
  Colors: black blue brown cyan darkblue darkcyan darkgray darkgreen darkpink
  darkred darkyellow gray green ltblue ltcyan ltgray ltgreen ltpink ltred
  ltyellow magenta pink red white yellow navy teal olive purple maroon
  orange gold silver

Not available on this host
  The Windows API calls reach the real libraries on Windows; on other hosts the
  window calls of user32 (SetWindowTextA, MoveWindow, SetWindowPos, ShowWindow,
  GetSystemMenu, GetMenuItemID, DeleteMenu, ShowScrollBar) act on the wx window
  HWND() named, and the rest report "needs Liberty BASIC for Windows".  INP() and OUT need the ntport
  driver Liberty BASIC ships, and OPEN "COMn:" needs the Windows communications
  API.  Everything else in the Liberty BASIC 4 command reference is implemented;
  look at the README for the remaining behavioural differences.
"""

__all__ = ["LANGUAGE_HELP"]
