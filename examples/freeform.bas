'FreeForm To-Do - a form laid out the way the FreeForm designer writes one.
'Every statement is plain Liberty BASIC 4, so the same source runs in Liberty
'BASIC for Windows and in this port.

    'FreeForm always declares the array its file dialog fills.
    dim info$(10, 10)

    'The task list.  A listbox takes its items from an array whose element 0
    'holds the number of items, so task$(0) is the count and task$(1..count)
    'are the tasks.  done$(n) remembers whether task n is finished.
    dim task$(100)
    dim done$(100)
    dim priority$(4)

    nomainwin
    WindowWidth = 460
    WindowHeight = 360
    UpperLeftX = int((DisplayWidth - WindowWidth) / 2)
    UpperLeftY = int((DisplayHeight - WindowHeight) / 2)

    menu #form, "&File", "&New List", [newList], "E&xit", [quit]
    menu #form, "&Help", "&About", [about]

    groupbox #form.entry, "New task:", 10, 8, 440, 92
    statictext #form.taskLabel, "Task:", 24, 34, 42, 20
    textbox #form.taskText, 68, 32, 250, 24
    statictext #form.priorityLabel, "Priority:", 24, 64, 62, 20
    combobox #form.priority, priority$(), [priorityPicked], 90, 60, 120, 140
    button #form.add, "&Add task", [addTask], UL, 330, 30, 110, 26
    button #form.remove, "&Remove", [removeTask], UL, 330, 62, 110, 26

    groupbox #form.list, "Tasks:", 10, 106, 300, 202
    listbox #form.tasks, task$(), [taskPicked], 22, 126, 276, 170

    groupbox #form.details, "Details:", 320, 106, 130, 202
    statictext #form.selected, "(no task picked)", 332, 128, 112, 68
    checkbox #form.done, "Done", [doneToggled], [doneToggled], 332, 200, 112, 20
    graphicbox #form.gauge, 332, 228, 108, 62

    statictext #form.status, "Ready.", 10, 316, 440, 20

    open "FreeForm To-Do" for dialog as #form
    print #form, "trapclose [quit]"
    print #form, "font ms_sans_serif 9"
    print #form.taskLabel, "!font ms_sans_serif 9 bold"
    print #form.selected, "!font ms_sans_serif 9"

    call seedTasks
    call seedPriorities
    call refreshTasks
    call showTask
    wait

'--------------------------------------------------------------- the handlers
[addTask]
    print #form.taskText, "!contents? entry$"
    entry$ = trim$(entry$)
    if entry$ = "" then
        print #form.status, "Type a task first."
        wait
    end if
    print #form.priority, "selection? chosen$"
    if chosen$ = "" then chosen$ = "Normal"
    count = val(task$(0))
    if count >= 100 then
        print #form.status, "The list is full."
        wait
    end if
    count = count + 1
    task$(count) = "[" + chosen$ + "] " + entry$
    done$(count) = "open"
    task$(0) = str$(count)
    print #form.taskText, ""
    call refreshTasks
    print #form.tasks, "selectindex "; count
    call showTask
    wait

[removeTask]
    print #form.tasks, "selectionindex? pick"
    if pick = 0 then
        print #form.status, "Pick a task to remove."
        wait
    end if
    message$ = "Remove "; task$(pick); "?"
    confirm message$; answer$
    if answer$ <> "yes" then
        print #form.status, "Kept the task."
        wait
    end if
    count = val(task$(0))
    for i = pick to count - 1
        task$(i) = task$(i + 1)
        done$(i) = done$(i + 1)
    next i
    task$(count) = ""
    done$(count) = ""
    task$(0) = str$(count - 1)
    call refreshTasks
    call showTask
    wait

[doneToggled]
    print #form.done, "value? state$"
    print #form.tasks, "selectionindex? pick"
    if pick > 0 then
        if state$ = "set" then
            done$(pick) = "done"
        else
            done$(pick) = "open"
        end if
        call refreshTasks
        print #form.tasks, "selectindex "; pick
        call showTask
    end if
    wait

[taskPicked]
    call showTask
    call drawGauge
    wait

[priorityPicked]
    print #form.priority, "selection? chosen$"
    print #form.status, "The next task will be marked "; chosen$; "."
    wait

[newList]
    confirm "Clear every task?"; answer$
    if answer$ <> "yes" then
        print #form.status, "Kept the list."
        wait
    end if
    for i = 1 to val(task$(0))
        task$(i) = ""
        done$(i) = ""
    next i
    task$(0) = "0"
    call refreshTasks
    call showTask
    wait

[about]
    message$ = "FreeForm To-Do" + chr$(13)
    message$ = message$ + "A form written the way the FreeForm designer lays one out, "
    message$ = message$ + "in plain Liberty BASIC 4."
    notice message$
    wait

[quit]
    close #form
    end

'------------------------------------------------------------- the subroutines
sub seedTasks
    task$(1) = "[High] Post the invoice"
    done$(1) = "open"
    task$(2) = "[Low] Read the manual"
    done$(2) = "open"
    task$(0) = "2"
end sub

sub seedPriorities
    priority$(0) = "3"
    priority$(1) = "Low"
    priority$(2) = "Normal"
    priority$(3) = "High"
    print #form.priority, "reload"
    print #form.priority, "select Normal"
end sub

sub refreshTasks
    print #form.tasks, "reload"
    count = val(task$(0))
    print #form.status, str$(count); " task(s) in the list."
    call drawGauge
end sub

sub showTask
    print #form.selected, "!font ms_sans_serif 9"
    print #form.tasks, "selectionindex? pick"
    if pick = 0 then
        print #form.selected, "(no task picked)"
        print #form.done, "reset"
    else
        print #form.selected, task$(pick)
        if done$(pick) = "done" then
            print #form.done, "set"
        else
            print #form.done, "reset"
        end if
    end if
end sub

sub drawGauge
    total = val(task$(0))
    finished = 0
    for i = 1 to total
        if done$(i) = "done" then finished = finished + 1
    next i
    print #form.gauge, "cls"
    print #form.gauge, "backcolor buttonface"
    print #form.gauge, "fill white"
    print #form.gauge, "boxfilled 4 4 103 53"
    if total > 0 then
        width = int((finished / total) * 98)
    else
        width = 0
    end if
    if width > 0 then
        print #form.gauge, "fill blue"
        print #form.gauge, "boxfilled 5 5 "; (5 + width); " 52"
    end if
    print #form.gauge, "place 6 24"
    print #form.gauge, "color black"
    print #form.gauge, "\" + str$(finished) + "/" + str$(total) + " done"
end sub
