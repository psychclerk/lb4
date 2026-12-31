'FreeForm Designer - lay out a Liberty BASIC window, then produce its code.
'
'Click a tool on the toolbar to place that kind of control, click a control to
'pick it, drag it with the mouse or nudge it with the arrow keys, and press
'Delete to remove it.  Control properties changes the picked control; Window
'properties changes the title, handle, size and menus of the form being built.
'Produce code shows the Liberty BASIC source for that form, ready to save as a
'.bas file and run.
'
'The form on the canvas is drawn flat and light, the way a current desktop
'application looks: one accent colour, hairline borders, a single row of
'window glyphs and a modern face.  Change the numbers at the top of the program
'(deskR/accentR, uiFont$) to restyle it, and the code Produce code writes
'carries the same face into the forms you build.
'
'Every statement below is plain Liberty BASIC 4, so this same source runs in
'Liberty BASIC for Windows and in this port.  The bitmaps the tool bar shows
'live in the bmp folder beside this program.
'
'Because Liberty BASIC keeps the variables of a SUB or FUNCTION private to it,
'the form being designed lives in arrays, and everything that walks over the
'form is a GOSUB in the main flow - the same shape FreeForm303 itself has.

    'FreeForm always declares the array its file dialogs fill.
    dim info$(10, 10)

    'The form being designed: one entry per control, in stacking order.
    dim type$(60), name$(60), text$(60), bitmap$(60)
    dim cx(60), cy(60), cw(60), cht(60)
    dim menuTitle$(6)

    'The source Produce code assembles, and the branches it declares.
    dim code$(900)
    dim branch$(140)

    nomainwin
    canvasW = 700
    canvasH = 520
    WindowWidth = canvasW
    WindowHeight = canvasH
    UpperLeftX = int((DisplayWidth - canvasW) / 2)
    UpperLeftY = int((DisplayHeight - canvasH) / 2)

    'Where the window being designed sits on this canvas.
    formX = 12
    formY = 96

    'A flat, light look: one accent colour, hairline borders, a modern face.
    deskR = 240: deskG = 240: deskB = 240
    accentR = 0: accentG = 103: accentB = 192
    toolbarH = 35
    uiFont$ = "segoe_ui"

    gosub [checkAssets]
    gosub [resetForm]
    menuList$ = "&File,&Help"

    menu #design, "&File", _
        "&New Form", [newForm], _
        "&Open Form...", [openForm], _
        "&Save Form...", [saveForm], |, _
        "E&xit", [quit]
    menu #design, "&Control", _
        "&Properties", [controlProperties], _
        "&Delete", [deleteControl], |, _
        "Bring to &front", [toFront], _
        "Send to &back", [toBack]
    menu #design, "&Window", _
        "Window &Properties", [windowProperties]
    menu #design, "&Output", _
        "Produce &Code", [produceCode], _
        "Save Code &As...", [saveCode]

    bmpbutton #design.tStatic, "bmp\statictext.bmp", [addStatic], UL, 8, 4
    bmpbutton #design.tText, "bmp\textbox.bmp", [addTextbox], UL, 42, 4
    bmpbutton #design.tButton, "bmp\button.bmp", [addButton], UL, 76, 4
    bmpbutton #design.tBmp, "bmp\bmpbutton.bmp", [addBmpbutton], UL, 110, 4
    bmpbutton #design.tList, "bmp\listbox.bmp", [addListbox], UL, 144, 4
    bmpbutton #design.tCombo, "bmp\combobox.bmp", [addCombobox], UL, 178, 4
    bmpbutton #design.tRadio, "bmp\radiobutton.bmp", [addRadiobutton], UL, 212, 4
    bmpbutton #design.tCheck, "bmp\checkbox.bmp", [addCheckbox], UL, 246, 4
    bmpbutton #design.tGroup, "bmp\groupbox.bmp", [addGroupbox], UL, 280, 4
    bmpbutton #design.tEdit, "bmp\texteditor.bmp", [addTexteditor], UL, 314, 4
    bmpbutton #design.tGraphic, "bmp\graphicbox.bmp", [addGraphicbox], UL, 348, 4
    bmpbutton #design.tProps, "bmp\inspect.bmp", [controlProperties], UL, 392, 4
    bmpbutton #design.tDelete, "bmp\delete.bmp", [deleteControl], UL, 426, 4
    bmpbutton #design.tCode, "bmp\code.bmp", [produceCode], UL, 460, 4
    textbox #design.info, 500, 4, 192, 22

    open "FreeForm Designer" for graphics_nsb as #design
    print #design, "trapclose [quit]"
    print #design, "font "; uiFont$; " 9"
    print #design.info, "!font "; uiFont$; " 9"
    print #design, "setfocus;when characterInput [keyPressed]"
    print #design, "when leftButtonDown [canvasDown]"
    print #design, "when leftButtonMove [canvasDrag]"
    print #design, "when leftButtonUp [canvasUp]"
    print #design, "down;flush"

    selected = 0
    dragging = 0
    gosub [render]
    gosub [showStatus]
    wait

'---------------------------------------------------------------- the tool bar
'Each tool places one control at a fresh spot, so a form can be built without
'dragging anything; the mouse is there to tidy the layout afterwards.
[addStatic]
    newType$ = "statictext"
    goto [addControl]

[addTextbox]
    newType$ = "textbox"
    goto [addControl]

[addButton]
    newType$ = "button"
    goto [addControl]

[addBmpbutton]
    newType$ = "bmpbutton"
    goto [addControl]

[addListbox]
    newType$ = "listbox"
    goto [addControl]

[addCombobox]
    newType$ = "combobox"
    goto [addControl]

[addRadiobutton]
    newType$ = "radiobutton"
    goto [addControl]

[addCheckbox]
    newType$ = "checkbox"
    goto [addControl]

[addGroupbox]
    newType$ = "groupbox"
    goto [addControl]

[addTexteditor]
    newType$ = "texteditor"
    goto [addControl]

[addGraphicbox]
    newType$ = "graphicbox"
    goto [addControl]

[addControl]
    if count >= 60 then
        notice "This form is as big as this designer allows."
        wait
    end if
    count = count + 1
    i = count
    type$(i) = newType$
    name$(i) = freshName$(newType$, count - 1)
    text$(i) = defaultText$(newType$)
    bitmap$(i) = ""
    if newType$ = "bmpbutton" then bitmap$(i) = "bmp\button.bmp"
    cw(i) = defaultWidth(newType$)
    cht(i) = defaultHeight(newType$)
    if placeX + cw(i) > clientWidth then
        placeX = 8
        placeY = placeY + rowH + 8
        rowH = 0
    end if
    cx(i) = placeX
    cy(i) = placeY
    placeX = placeX + cw(i) + 8
    if cht(i) > rowH then rowH = cht(i)
    argI = i
    gosub [keepInside]
    selected = i
    gosub [render]
    gosub [showStatus]
    print #design, "setfocus"
    wait

'----------------------------------------------------------------- the canvas
[canvasDown]
    mX = mousex
    mY = mousey
    hit = 0
    for i = count to 1 step -1
        if mX >= clientX + cx(i) and mX <= clientX + cx(i) + cw(i) then
            if mY >= clientY + cy(i) and mY <= clientY + cy(i) + cht(i) then
                hit = i
                exit for
            end if
        end if
    next i
    selected = hit
    dragging = 0
    if hit > 0 then
        dragging = 1
        grabX = mX - clientX - cx(hit)
        grabY = mY - clientY - cy(hit)
    end if
    gosub [render]
    gosub [showStatus]
    wait

[canvasDrag]
    if dragging = 0 then wait
    if selected = 0 then wait
    cx(selected) = mousex - clientX - grabX
    cy(selected) = mousey - clientY - grabY
    argI = selected
    gosub [keepInside]
    gosub [render]
    gosub [showStatus]
    wait

[canvasUp]
    dragging = 0
    wait

[keyPressed]
    key$ = Inkey$
    if len(key$) = 0 then wait
    keyCode = asc(left$(key$, 1))
    if len(key$) > 1 then keyCode = asc(right$(key$, 1))
    if keyCode = 8 or keyCode = 83 then [deleteControl]
    if keyCode = 9 then [nextControl]
    if keyCode = 72 then [nudgeUp]
    if keyCode = 80 then [nudgeDown]
    if keyCode = 75 then [nudgeLeft]
    if keyCode = 77 then [nudgeRight]
    wait

[nextControl]
    if count = 0 then wait
    selected = selected + 1
    if selected > count then selected = 1
    gosub [render]
    gosub [showStatus]
    wait

[nudgeUp]
    if selected = 0 then wait
    cy(selected) = cy(selected) - 1
    argI = selected
    gosub [keepInside]
    gosub [render]
    gosub [showStatus]
    wait

[nudgeDown]
    if selected = 0 then wait
    cy(selected) = cy(selected) + 1
    argI = selected
    gosub [keepInside]
    gosub [render]
    gosub [showStatus]
    wait

[nudgeLeft]
    if selected = 0 then wait
    cx(selected) = cx(selected) - 1
    argI = selected
    gosub [keepInside]
    gosub [render]
    gosub [showStatus]
    wait

[nudgeRight]
    if selected = 0 then wait
    cx(selected) = cx(selected) + 1
    argI = selected
    gosub [keepInside]
    gosub [render]
    gosub [showStatus]
    wait

'------------------------------------------------------ arranging the controls
[deleteControl]
    if selected = 0 then
        notice "Click a control first."
        wait
    end if
    for i = selected to count - 1
        type$(i) = type$(i + 1)
        name$(i) = name$(i + 1)
        text$(i) = text$(i + 1)
        bitmap$(i) = bitmap$(i + 1)
        cx(i) = cx(i + 1)
        cy(i) = cy(i + 1)
        cw(i) = cw(i + 1)
        cht(i) = cht(i + 1)
    next i
    count = count - 1
    selected = 0
    gosub [render]
    gosub [showStatus]
    wait

[toFront]
    if selected = 0 or selected = count then wait
    moveTarget = count
    gosub [moveControl]
    gosub [render]
    gosub [showStatus]
    wait

[toBack]
    if selected = 0 or selected = 1 then wait
    moveTarget = 1
    gosub [moveControl]
    gosub [render]
    gosub [showStatus]
    wait

'------------------------------------------------------------- the form itself
[newForm]
    gosub [resetForm]
    menuList$ = "&File,&Help"
    selected = 0
    gosub [render]
    gosub [showStatus]
    wait

[windowProperties]
    WindowWidth = 285
    WindowHeight = 250
    UpperLeftX = int((DisplayWidth - WindowWidth) / 2)
    UpperLeftY = int((DisplayHeight - WindowHeight) / 2)
    statictext #wp.s1, "Title", 10, 14, 60, 18
    statictext #wp.s2, "Handle", 10, 40, 60, 18
    statictext #wp.s3, "Width", 10, 66, 60, 18
    statictext #wp.s4, "Height", 10, 92, 60, 18
    statictext #wp.s5, "Menus", 10, 118, 60, 18
    statictext #wp.s6, "comma separated, in bar order", 10, 140, 260, 18
    textbox #wp.title, 72, 12, 200, 22
    textbox #wp.handle, 72, 38, 200, 22
    textbox #wp.width, 72, 64, 80, 22
    textbox #wp.height, 72, 90, 80, 22
    textbox #wp.menus, 72, 116, 200, 22
    button #wp.ok, "OK", [windowAccept], UL, 60, 180, 75, 26
    button #wp.cancel, "Cancel", [windowCancel], UL, 155, 180, 75, 26
    open "Window Properties" for dialog_modal as #wp
    print #wp, "trapclose [windowCancel]"
    print #wp, "font "; uiFont$; " 9"
    print #wp.s1, "!font "; uiFont$; " 9"
    print #wp.s6, "!font "; uiFont$; " 8"
    print #wp.title, "!"; formTitle$
    print #wp.handle, "!"; formHandle$
    print #wp.width, "!"; nStr$(formWidth)
    print #wp.height, "!"; nStr$(formHeight)
    print #wp.menus, "!"; menuList$
    print #wp.title, "!setfocus"
    wait

[windowAccept]
    print #wp.title, "!contents? v$"
    if trim$(v$) <> "" then formTitle$ = safe$(v$)
    print #wp.handle, "!contents? v$"
    v$ = trim$(v$)
    if v$ <> "" then
        if left$(v$, 1) <> "#" then v$ = "#" + v$
        formHandle$ = v$
    end if
    print #wp.width, "!contents? v$"
    if val(v$) >= 200 then formWidth = int(val(v$))
    print #wp.height, "!contents? v$"
    if val(v$) >= 150 then formHeight = int(val(v$))
    print #wp.menus, "!contents? v$"
    menuList$ = safe$(v$)
    menuIn$ = menuList$
    gosub [readMenus]
    gosub [clampForm]
    close #wp
    gosub [render]
    gosub [showStatus]
    wait

[windowCancel]
    close #wp
    wait

[controlProperties]
    if selected = 0 then
        notice "Click a control first."
        wait
    end if
    WindowWidth = 285
    WindowHeight = 250
    UpperLeftX = int((DisplayWidth - WindowWidth) / 2)
    UpperLeftY = int((DisplayHeight - WindowHeight) / 2)
    statictext #cp.s0, "Kind", 10, 14, 60, 18
    statictext #cp.s1, "Name", 10, 40, 60, 18
    statictext #cp.s2, "Caption", 10, 66, 60, 18
    statictext #cp.s3, "X", 10, 92, 30, 18
    statictext #cp.s4, "Y", 100, 92, 30, 18
    statictext #cp.s5, "Width", 10, 118, 48, 18
    statictext #cp.s6, "Height", 100, 118, 60, 18
    textbox #cp.kind, 72, 12, 200, 22
    textbox #cp.name, 72, 38, 200, 22
    textbox #cp.text, 72, 64, 200, 22
    textbox #cp.x, 46, 90, 45, 22
    textbox #cp.y, 136, 90, 45, 22
    textbox #cp.w, 62, 116, 45, 22
    textbox #cp.h, 160, 116, 45, 22
    button #cp.ok, "OK", [controlAccept], UL, 60, 180, 75, 26
    button #cp.cancel, "Cancel", [controlCancel], UL, 155, 180, 75, 26
    open "Control Properties" for dialog_modal as #cp
    print #cp, "trapclose [controlCancel]"
    print #cp, "font "; uiFont$; " 9"
    print #cp.s0, "!font "; uiFont$; " 9"
    print #cp.kind, "!"; upper$(type$(selected))
    print #cp.name, "!"; name$(selected)
    print #cp.text, "!"; text$(selected)
    print #cp.x, "!"; nStr$(cx(selected))
    print #cp.y, "!"; nStr$(cy(selected))
    print #cp.w, "!"; nStr$(cw(selected))
    print #cp.h, "!"; nStr$(cht(selected))
    print #cp.name, "!setfocus"
    wait

[controlAccept]
    print #cp.name, "!contents? v$"
    v$ = trim$(v$)
    if v$ <> "" then name$(selected) = safeName$(v$)
    print #cp.text, "!contents? v$"
    text$(selected) = safe$(v$)
    print #cp.x, "!contents? v$"
    if trim$(v$) <> "" then cx(selected) = int(val(v$))
    print #cp.y, "!contents? v$"
    if trim$(v$) <> "" then cy(selected) = int(val(v$))
    print #cp.w, "!contents? v$"
    if val(v$) > 4 then cw(selected) = int(val(v$))
    print #cp.h, "!contents? v$"
    if val(v$) > 4 then cht(selected) = int(val(v$))
    argI = selected
    gosub [keepInside]
    close #cp
    gosub [render]
    gosub [showStatus]
    wait

[controlCancel]
    close #cp
    wait

'-------------------------------------------------------------------- the files
[openForm]
    filedialog "Open a form", "*.ffd", openName$
    if openName$ = "" then wait
    open openName$ for input as #in
    line input #in, header$
    if left$(header$, 5) <> "!form" then
        close #in
        notice "That file is not a FreeForm Designer form."
        wait
    end if
    formTitle$ = safe$(word$(header$, 2, "|"))
    formHandle$ = word$(header$, 3, "|")
    if left$(formHandle$, 1) <> "#" then formHandle$ = "#" + formHandle$
    if val(word$(header$, 4, "|")) >= 200 then formWidth = int(val(word$(header$, 4, "|")))
    if val(word$(header$, 5, "|")) >= 150 then formHeight = int(val(word$(header$, 5, "|")))
    menuIn$ = word$(header$, 6, "|")
    menuList$ = menuIn$
    gosub [readMenus]
    count = 0
    while eof(#in) = 0
        line input #in, row$
        if trim$(row$) <> "" then
            count = count + 1
            type$(count) = trim$(word$(row$, 1, "|"))
            name$(count) = word$(row$, 2, "|")
            text$(count) = word$(row$, 3, "|")
            bitmap$(count) = word$(row$, 4, "|")
            cx(count) = int(val(word$(row$, 5, "|")))
            cy(count) = int(val(word$(row$, 6, "|")))
            cw(count) = int(val(word$(row$, 7, "|")))
            cht(count) = int(val(word$(row$, 8, "|")))
        end if
    wend
    close #in
    selected = 0
    gosub [clampForm]
    gosub [render]
    gosub [showStatus]
    notice openName$; " opened."
    wait

[saveForm]
    if saveName$ = "" then saveName$ = "form.ffd"
    filedialog "Save this form", "*.ffd", saveName$
    if saveName$ = "" then wait
    if right$(lower$(saveName$), 4) <> ".ffd" then saveName$ = saveName$ + ".ffd"
    open saveName$ for output as #out
    print #out, "!form|"; formTitle$; "|"; formHandle$; "|"; nStr$(formWidth); "|"; nStr$(formHeight); "|"; menuList$
    for i = 1 to count
        print #out, type$(i); "|"; name$(i); "|"; text$(i); "|"; bitmap$(i); "|";
        print #out, nStr$(cx(i)); "|"; nStr$(cy(i)); "|"; nStr$(cw(i)); "|"; nStr$(cht(i))
    next i
    close #out
    notice saveName$; " saved."
    wait

'-------------------------------------------------------------------- the output
[produceCode]
    gosub [buildCode]
    WindowWidth = 600
    WindowHeight = 470
    UpperLeftX = int((DisplayWidth - WindowWidth) / 2)
    UpperLeftY = int((DisplayHeight - WindowHeight) / 2)
    button #view.save, "Save As...", [saveCode], UL, 8, 8, 110, 26
    button #view.close, "Close", [closeCode], UR, 8, 8, 110, 26
    texteditor #view.code, 8, 42, 584, 420
    open "Produced Code" for window as #view
    print #view, "trapclose [closeCode]"
    print #view, "font "; uiFont$; " 9"
    print #view.code, "!font Courier_New 10"
    print #view.code, "!cls"
    for i = 1 to codeCount
        print #view.code, code$(i)
    next i
    wait

[saveCode]
    if codeCount = 0 then
        notice "Produce code first."
        wait
    end if
    if saveName$ = "" then saveName$ = "form.bas"
    filedialog "Save the code", "*.bas", saveName$
    if saveName$ = "" then wait
    if right$(lower$(saveName$), 4) <> ".bas" then saveName$ = saveName$ + ".bas"
    open saveName$ for output as #out
    for i = 1 to codeCount
        print #out, code$(i)
    next i
    close #out
    notice saveName$; " saved."
    wait

[closeCode]
    close #view
    wait

[quit]
    close #design
    end

'-------------------------------------------------------- drawing the designer
[render]
    print #design, "cls"
    print #design, "down"
    print #design, "color "; deskR; " "; deskG; " "; deskB
    print #design, "backcolor "; deskR; " "; deskG; " "; deskB
    print #design, "place 0 0;boxfilled "; canvasW; " "; canvasH
    print #design, "color 250 250 250;backcolor 250 250 250"
    print #design, "place 0 0;boxfilled "; canvasW; " "; toolbarH - 1
    print #design, "color 226 226 226"
    print #design, "place 0 "; toolbarH - 1; ";line "; canvasW; " "; toolbarH - 1
    gosub [drawFrame]
    print #design, "down;flush"
return

[layOut]
    titleH = 34
    menuH = 0
    if menuCount > 0 then menuH = 26
    clientX = formX + 1
    clientY = formY + titleH + menuH
    clientWidth = formWidth - 2
    clientHeight = formHeight - titleH - menuH - 1
return

[drawFrame]
    gosub [layOut]
    formRight = formX + formWidth
    formBottom = formY + formHeight
    print #design, "color 226 226 226;backcolor 226 226 226"
    print #design, "place "; formX + 3; " "; formY + 3
    print #design, "boxfilled "; formRight + 3; " "; formBottom + 3
    print #design, "color 255 255 255;backcolor 255 255 255"
    print #design, "place "; formX; " "; formY
    print #design, "boxfilled "; formRight; " "; formBottom
    print #design, "color 255 255 255;backcolor 255 255 255"
    print #design, "place "; formX + 1; " "; formY + 1
    print #design, "boxfilled "; formRight - 1; " "; formY + titleH
    print #design, "color 232 232 232"
    print #design, "place "; formX + 1; " "; formY + titleH
    print #design, "line "; formRight - 1; " "; formY + titleH
    gosub [drawWindowButtons]
    print #design, "color "; accentR; " "; accentG; " "; accentB
    print #design, "backcolor "; accentR; " "; accentG; " "; accentB
    print #design, "place "; formX + 13; " "; formY + 11
    print #design, "boxfilled "; formX + 25; " "; formY + 23
    print #design, "color 255 255 255;backcolor 255 255 255"
    print #design, "place "; formX + 17; " "; formY + 15
    print #design, "boxfilled "; formX + 21; " "; formY + 19
    print #design, "color 26 26 26;font "; uiFont$; " 10 bold"
    print #design, "place "; formX + 33; " "; formY + 12
    print #design, "\"; formTitle$
    print #design, "font "; uiFont$
    if menuH > 0 then
        print #design, "color 255 255 255;backcolor 255 255 255"
        print #design, "place "; formX + 1; " "; formY + titleH
        print #design, "boxfilled "; formRight - 1; " "; formY + titleH + menuH
        print #design, "color 232 232 232"
        print #design, "place "; formX + 1; " "; formY + titleH + menuH
        print #design, "line "; formRight - 1; " "; formY + titleH + menuH
        print #design, "color 51 51 51"
        for i = 1 to menuCount
            print #design, "place "; formX + 16 + ((i - 1) * 62); " "; formY + titleH + 8
            print #design, "\"; menuTitle$(i)
        next i
    end if
    print #design, "color 255 255 255;backcolor 255 255 255"
    print #design, "place "; clientX; " "; clientY
    print #design, "boxfilled "; clientX + clientWidth; " "; clientY + clientHeight
    for i = 1 to count
        gosub [drawControl]
    next i
    if selected > 0 then gosub [drawSelection]
    print #design, "color 214 214 214"
    print #design, "place "; formX; " "; formY
    print #design, "box "; formRight; " "; formBottom
return

[drawWindowButtons]
    print #design, "color 70 70 70"
    bx = formRight - 22
    print #design, "place "; bx - 5; " "; formY + 12
    print #design, "line "; bx + 5; " "; formY + 22
    print #design, "place "; bx + 5; " "; formY + 12
    print #design, "line "; bx - 5; " "; formY + 22
    bx = formRight - 62
    print #design, "place "; bx - 5; " "; formY + 12
    print #design, "box "; bx + 5; " "; formY + 22
    bx = formRight - 102
    print #design, "place "; bx - 5; " "; formY + 17
    print #design, "line "; bx + 5; " "; formY + 17
return

[drawControl]
    gx = clientX + cx(i)
    gy = clientY + cy(i)
    kind$ = type$(i)
    if kind$ = "statictext" then
        print #design, "color 26 26 26"
        print #design, "place "; gx + 1; " "; gy + 4
        print #design, "\"; text$(i)
    end if
    if kind$ = "textbox" then
        gosub [drawField]
        if text$(i) <> "" then
            print #design, "color 90 90 90"
            print #design, "place "; gx + 7; " "; gy + int((cht(i) - 12) / 2)
            print #design, "\"; text$(i)
        end if
    end if
    if kind$ = "texteditor" then
        gosub [drawField]
        rows = int((cht(i) - 10) / 13)
        for row = 0 to rows - 1
            print #design, "color 240 240 240"
            print #design, "place "; gx + 7; " "; gy + 8 + (row * 13)
            print #design, "line "; gx + cw(i) - 16; " "; gy + 8 + (row * 13)
        next row
        gosub [drawScrollBar]
    end if
    if kind$ = "button" then
        gosub [drawFlatButton]
        print #design, "color 26 26 26"
        print #design, "place "; gx + centredX(text$(i), cw(i)); " "; gy + int((cht(i) - 12) / 2)
        print #design, "\"; text$(i)
    end if
    if kind$ = "bmpbutton" then
        gosub [drawFlatButton]
        print #design, "color "; accentR; " "; accentG; " "; accentB
        print #design, "place "; gx + 6; " "; gy + int(cht(i) / 2) - 5
        print #design, "box "; gx + 20; " "; gy + int(cht(i) / 2) + 5
        print #design, "place "; gx + 6; " "; gy + int(cht(i) / 2) + 5
        print #design, "line "; gx + 20; " "; gy + int(cht(i) / 2) - 5
        print #design, "color 90 90 90"
        print #design, "place "; gx + 26; " "; gy + int((cht(i) - 12) / 2)
        print #design, "\"; name$(i)
    end if
    if kind$ = "checkbox" then
        print #design, "color 255 255 255;backcolor 255 255 255"
        print #design, "place "; gx; " "; gy + int((cht(i) - 13) / 2)
        print #design, "boxfilled "; gx + 13; " "; gy + int((cht(i) - 13) / 2) + 13
        print #design, "color 122 122 122"
        print #design, "place "; gx; " "; gy + int((cht(i) - 13) / 2)
        print #design, "box "; gx + 13; " "; gy + int((cht(i) - 13) / 2) + 13
        print #design, "color 26 26 26"
        print #design, "place "; gx + 20; " "; gy + int((cht(i) - 12) / 2)
        print #design, "\"; text$(i)
    end if
    if kind$ = "radiobutton" then
        cyc = gy + int(cht(i) / 2)
        print #design, "color 255 255 255;backcolor 255 255 255"
        print #design, "place "; gx + 7; " "; cyc
        print #design, "circlefilled "; gx + 7; " "; cyc; " 6"
        print #design, "color 122 122 122"
        print #design, "place "; gx + 7; " "; cyc
        print #design, "circle "; gx + 7; " "; cyc; " 6"
        print #design, "color 26 26 26"
        print #design, "place "; gx + 20; " "; int(cyc) - 6
        print #design, "\"; text$(i)
    end if
    if kind$ = "groupbox" then
        print #design, "color 214 214 214"
        print #design, "place "; gx; " "; gy
        print #design, "box "; gx + cw(i); " "; gy + cht(i)
        print #design, "color 255 255 255;backcolor 255 255 255"
        print #design, "place "; gx + 8; " "; gy - 7
        print #design, "boxfilled "; gx + 16 + (5 * len(text$(i))); " "; gy + 7
        print #design, "color 70 70 70"
        print #design, "place "; gx + 10; " "; gy - 6
        print #design, "\"; text$(i)
    end if
    if kind$ = "listbox" then
        gosub [drawField]
        rows = int((cht(i) - 6) / 15)
        for row = 1 to rows
            print #design, "color 240 240 240"
            print #design, "place "; gx + 6; " "; gy + 6 + (row * 15)
            print #design, "line "; gx + cw(i) - 16; " "; gy + 6 + (row * 15)
        next row
        gosub [drawScrollBar]
    end if
    if kind$ = "combobox" then
        gosub [drawField]
        print #design, "color 236 236 236"
        print #design, "place "; gx + cw(i) - 18; " "; gy + 1
        print #design, "line "; gx + cw(i) - 18; " "; gy + cht(i) - 1
        cverb = gy + int(cht(i) / 2) - 2
        print #design, "color 90 90 90"
        print #design, "place "; gx + cw(i) - 13; " "; cverb
        print #design, "line "; gx + cw(i) - 9; " "; cverb + 4
        print #design, "place "; gx + cw(i) - 5; " "; cverb
        print #design, "line "; gx + cw(i) - 9; " "; cverb + 4
        if text$(i) <> "" then
            print #design, "color 90 90 90"
            print #design, "place "; gx + 7; " "; gy + int((cht(i) - 12) / 2)
            print #design, "\"; text$(i)
        end if
    end if
    if kind$ = "graphicbox" then
        gosub [drawField]
        print #design, "color 190 215 240"
        print #design, "place "; gx + int(cw(i) / 2); " "; gy + int(cht(i) / 2)
        print #design, "circle "; gx + int(cw(i) / 2); " "; gy + int(cht(i) / 2); " 14"
        print #design, "place "; gx + 8; " "; gy + cht(i) - 10
        print #design, "line "; gx + cw(i) - 8; " "; gy + 10
    end if
return

[drawField]
    print #design, "color 255 255 255;backcolor 255 255 255"
    print #design, "place "; gx; " "; gy
    print #design, "boxfilled "; gx + cw(i); " "; gy + cht(i)
    print #design, "color 200 200 200"
    print #design, "place "; gx; " "; gy
    print #design, "box "; gx + cw(i); " "; gy + cht(i)
return

[drawFlatButton]
    print #design, "color 251 251 251;backcolor 251 251 251"
    print #design, "place "; gx; " "; gy
    print #design, "boxfilled "; gx + cw(i); " "; gy + cht(i)
    print #design, "color 200 200 200"
    print #design, "place "; gx; " "; gy
    print #design, "box "; gx + cw(i); " "; gy + cht(i)
return

[drawScrollBar]
    print #design, "color 247 247 247;backcolor 247 247 247"
    print #design, "place "; gx + cw(i) - 12; " "; gy + 1
    print #design, "boxfilled "; gx + cw(i) - 1; " "; gy + cht(i) - 1
    print #design, "color 208 208 208"
    print #design, "place "; gx + cw(i) - 10; " "; gy + 3
    print #design, "boxfilled "; gx + cw(i) - 3; " "; gy + 3 + int(cht(i) / 3)
return

[drawSelection]
    gx = clientX + cx(selected)
    gy = clientY + cy(selected)
    gx2 = gx + cw(selected)
    gy2 = gy + cht(selected)
    print #design, "color "; accentR; " "; accentG; " "; accentB
    print #design, "backcolor "; accentR; " "; accentG; " "; accentB
    print #design, "place "; gx - 2; " "; gy - 2
    print #design, "box "; gx2 + 2; " "; gy2 + 2
    hx = gx - 3
    hy = gy - 3
    gosub [handle]
    hx = gx2 - 3
    hy = gy - 3
    gosub [handle]
    hx = gx - 3
    hy = gy2 - 3
    gosub [handle]
    hx = gx2 - 3
    hy = gy2 - 3
    gosub [handle]
    print #design, "color 26 26 26;backcolor 26 26 26"
return

[handle]
    print #design, "place "; hx; " "; hy
    print #design, "boxfilled "; hx + 6; " "; hy + 6
return

'------------------------------------------------------------ form bookkeeping
[resetForm]
    formTitle$ = "Untitled Form"
    formHandle$ = "#main"
    formWidth = 480
    formHeight = 340
    count = 0
    selected = 0
    placeX = 8
    placeY = 8
    rowH = 0
    menuIn$ = "&File,&Help"
    gosub [readMenus]
    gosub [clampForm]
return

[readMenus]
    menuCount = 0
    for i = 1 to 6
        part$ = trim$(word$(menuIn$, i, ","))
        if part$ <> "" then
            menuCount = menuCount + 1
            menuTitle$(menuCount) = safe$(part$)
        end if
    next i
return

[clampForm]
    if formWidth < 200 then formWidth = 200
    if formHeight < 150 then formHeight = 150
    if formWidth > canvasW - 20 then formWidth = canvasW - 20
    if formHeight > canvasH - formY - 12 then formHeight = canvasH - formY - 12
    gosub [layOut]
    for i = 1 to count
        argI = i
        gosub [keepInside]
    next i
return

[keepInside]
    if cw(argI) < 12 then cw(argI) = 12
    if cht(argI) < 12 then cht(argI) = 12
    if cw(argI) > clientWidth then cw(argI) = clientWidth
    if cht(argI) > clientHeight then cht(argI) = clientHeight
    if cx(argI) < 0 then cx(argI) = 0
    if cy(argI) < 0 then cy(argI) = 0
    if cx(argI) + cw(argI) > clientWidth then cx(argI) = clientWidth - cw(argI)
    if cy(argI) + cht(argI) > clientHeight then cy(argI) = clientHeight - cht(argI)
return

[moveControl]
    t$ = type$(selected)
    nm$ = name$(selected)
    tx$ = text$(selected)
    bm$ = bitmap$(selected)
    tx = cx(selected)
    ty = cy(selected)
    tw = cw(selected)
    th = cht(selected)
    if moveTarget < selected then
        for i = selected to moveTarget + 1 step -1
            type$(i) = type$(i - 1)
            name$(i) = name$(i - 1)
            text$(i) = text$(i - 1)
            bitmap$(i) = bitmap$(i - 1)
            cx(i) = cx(i - 1)
            cy(i) = cy(i - 1)
            cw(i) = cw(i - 1)
            cht(i) = cht(i - 1)
        next i
    else
        for i = selected to moveTarget - 1
            type$(i) = type$(i + 1)
            name$(i) = name$(i + 1)
            text$(i) = text$(i + 1)
            bitmap$(i) = bitmap$(i + 1)
            cx(i) = cx(i + 1)
            cy(i) = cy(i + 1)
            cw(i) = cw(i + 1)
            cht(i) = cht(i + 1)
        next i
    end if
    type$(moveTarget) = t$
    name$(moveTarget) = nm$
    text$(moveTarget) = tx$
    bitmap$(moveTarget) = bm$
    cx(moveTarget) = tx
    cy(moveTarget) = ty
    cw(moveTarget) = tw
    cht(moveTarget) = th
    selected = moveTarget
return

[showStatus]
    if selected = 0 then
        print #design.info, "!"; formTitle$; "  "; nStr$(count); " control(s)"
        return
    end if
    print #design.info, "!"; name$(selected); " "; type$(selected); "  "; nStr$(cx(selected)); ","; nStr$(cy(selected)); "  "; nStr$(cw(selected)); "x"; nStr$(cht(selected))
return

[checkAssets]
    files "bmp", "button.bmp", info$(
    if val(info$(0, 0)) = 0 then
        notice "FreeForm Designer needs the bmp folder that lives beside it." + chr$(13) + _
            "Copy examples"; chr$(92); "bmp next to this program and run it again."
        end
    end if
return

'-------------------------------------------------------------------- the source
[buildCode]
    codeCount = 0
    branchCount = 0
    gosub [emitHeader]
    emitLine$ = ""
    gosub [emit]
    dimsEmitted = 0
    for i = 1 to count
        if type$(i) = "listbox" or type$(i) = "combobox" then
            dimsEmitted = 1
            emitLine$ = "    dim "; name$(i); "$(20)"
            gosub [emit]
            emitLine$ = "    "; name$(i); "$(0) = "; chr$(34); "0"; chr$(34)
            gosub [emit]
        end if
    next i
    if dimsEmitted = 1 then
        emitLine$ = ""
        gosub [emit]
    end if
    for i = 1 to count
        gosub [declare]
    next i
    emitLine$ = ""
    gosub [emit]
    emitLine$ = "    open "; chr$(34); formTitle$; chr$(34); " for dialog as "; formHandle$
    gosub [emit]
    emitLine$ = "    print "; formHandle$; ", "; chr$(34); "trapclose [quit"; mid$(formHandle$, 2); "]"; chr$(34)
    gosub [emit]
    emitLine$ = "    print "; formHandle$; ", "; chr$(34); "font "; uiFont$; " 9"; chr$(34)
    gosub [emit]
    emitLine$ = "    wait"
    gosub [emit]
    emitLine$ = ""
    gosub [emit]
    emitLine$ = "[quit"; mid$(formHandle$, 2); "]"
    gosub [emit]
    emitLine$ = "    close "; formHandle$
    gosub [emit]
    emitLine$ = "    end"
    gosub [emit]
    for i = 1 to branchCount
        emitLine$ = ""
        gosub [emit]
        emitLine$ = branch$(i)
        gosub [emit]
        emitLine$ = "    notice "; chr$(34); mid$(branch$(i), 2, len(branch$(i)) - 2); " ran."; chr$(34)
        gosub [emit]
        emitLine$ = "    wait"
        gosub [emit]
    next i
return

[emitHeader]
    emitLine$ = "    nomainwin"
    gosub [emit]
    emitLine$ = "    WindowWidth = " + nStr$(formWidth)
    gosub [emit]
    emitLine$ = "    WindowHeight = " + nStr$(formHeight)
    gosub [emit]
    emitLine$ = "    UpperLeftX = int((DisplayWidth - WindowWidth) / 2)"
    gosub [emit]
    emitLine$ = "    UpperLeftY = int((DisplayHeight - WindowHeight) / 2)"
    gosub [emit]
    emitLine$ = ""
    gosub [emit]
    emitLine$ = "    dim info$(10, 10)"
    gosub [emit]
    emitLine$ = ""
    gosub [emit]
    for j = 1 to menuCount
        if j = 1 then
            item$ = "E&xit"
            target$ = "[quit" + mid$(formHandle$, 2) + "]"
        else
            branchCount = branchCount + 1
            branch$(branchCount) = "[" + safeName$(menuTitle$(j)) + "Menu]"
            item$ = "&About"
            target$ = branch$(branchCount)
        end if
        emitLine$ = "    menu " + formHandle$ + ", " + chr$(34) + menuTitle$(j) + chr$(34)
        emitLine$ = emitLine$ + ", " + chr$(34) + item$ + chr$(34) + ", " + target$
        gosub [emit]
    next j
return

[declare]
    head$ = "    " + type$(i) + " " + formHandle$ + "." + name$(i) + ", "
    if type$(i) = "statictext" or type$(i) = "groupbox" then
        emitLine$ = head$ + chr$(34) + text$(i) + chr$(34) + ", " + geometry$(i)
        gosub [emit]
        return
    end if
    if type$(i) = "button" then
        branchCount = branchCount + 1
        branch$(branchCount) = "[" + name$(i) + "Click]"
        emitLine$ = head$ + chr$(34) + text$(i) + chr$(34) + ", " + branch$(branchCount) + ", UL, " + geometry$(i)
        gosub [emit]
        return
    end if
    if type$(i) = "bmpbutton" then
        branchCount = branchCount + 1
        branch$(branchCount) = "[" + name$(i) + "Click]"
        emitLine$ = head$ + chr$(34) + bitmap$(i) + chr$(34) + ", " + branch$(branchCount) + ", UL, " + origin$(i)
        gosub [emit]
        return
    end if
    if type$(i) = "checkbox" or type$(i) = "radiobutton" then
        branchCount = branchCount + 1
        branch$(branchCount) = "[" + name$(i) + "Set]"
        setLabel$ = branch$(branchCount)
        branchCount = branchCount + 1
        branch$(branchCount) = "[" + name$(i) + "Reset]"
        emitLine$ = head$ + chr$(34) + text$(i) + chr$(34) + ", " + setLabel$ + ", " + branch$(branchCount) + ", " + geometry$(i)
        gosub [emit]
        return
    end if
    if type$(i) = "listbox" or type$(i) = "combobox" then
        branchCount = branchCount + 1
        branch$(branchCount) = "[" + name$(i) + "DoubleClick]"
        emitLine$ = head$ + name$(i) + "$(, " + branch$(branchCount) + ", " + geometry$(i)
        gosub [emit]
        return
    end if
    emitLine$ = head$ + geometry$(i)
    gosub [emit]
return

[emit]
    codeCount = codeCount + 1
    code$(codeCount) = emitLine$
return

'---------------------------------------------------------------------- helpers
function geometry$(index)
    geometry$ = nStr$(cx(index)) + ", " + nStr$(cy(index)) + ", "
    geometry$ = geometry$ + nStr$(cw(index)) + ", " + nStr$(cht(index))
end function

function origin$(index)
    origin$ = nStr$(cx(index)) + ", " + nStr$(cy(index))
end function

function centredX(caption$, wide)
    centredX = int((wide - (6 * len(caption$))) / 2)
    if centredX < 8 then centredX = 8
end function

function nStr$(value)
    nStr$ = trim$(str$(int(value + 0.5)))
end function

function safe$(value$)
    kept$ = ""
    for i = 1 to len(value$)
        ch$ = mid$(value$, i, 1)
        if ch$ <> ";" and ch$ <> chr$(34) then kept$ = kept$ + ch$
    next i
    safe$ = kept$
end function

function safeName$(value$)
    kept$ = ""
    for i = 1 to len(value$)
        ch$ = lower$(mid$(value$, i, 1))
        if instr("abcdefghijklmnopqrstuvwxyz0123456789_", ch$) > 0 then kept$ = kept$ + ch$
    next i
    if kept$ = "" then kept$ = "control"
    if instr("0123456789", left$(kept$, 1)) > 0 then kept$ = "c" + kept$
    safeName$ = kept$
end function

function freshName$(kind$, total)
    used = 0
    for i = 1 to total
        if type$(i) = kind$ then used = used + 1
    next i
    freshName$ = kind$ + str$(used + 1)
end function

function defaultText$(kind$)
    defaultText$ = ""
    if kind$ = "statictext" then defaultText$ = "StaticText"
    if kind$ = "button" then defaultText$ = "Button"
    if kind$ = "checkbox" then defaultText$ = "CheckBox"
    if kind$ = "radiobutton" then defaultText$ = "RadioButton"
    if kind$ = "groupbox" then defaultText$ = "GroupBox"
end function

function defaultWidth(kind$)
    defaultWidth = 110
    if kind$ = "statictext" then defaultWidth = 100
    if kind$ = "textbox" then defaultWidth = 130
    if kind$ = "button" then defaultWidth = 100
    if kind$ = "bmpbutton" then defaultWidth = 60
    if kind$ = "listbox" then defaultWidth = 130
    if kind$ = "combobox" then defaultWidth = 130
    if kind$ = "groupbox" then defaultWidth = 170
    if kind$ = "texteditor" then defaultWidth = 180
    if kind$ = "graphicbox" then defaultWidth = 140
end function

function defaultHeight(kind$)
    defaultHeight = 24
    if kind$ = "button" then defaultHeight = 26
    if kind$ = "bmpbutton" then defaultHeight = 26
    if kind$ = "listbox" then defaultHeight = 70
    if kind$ = "combobox" then defaultHeight = 26
    if kind$ = "groupbox" then defaultHeight = 80
    if kind$ = "texteditor" then defaultHeight = 90
    if kind$ = "graphicbox" then defaultHeight = 80
end function
