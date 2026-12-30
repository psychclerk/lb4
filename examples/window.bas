' window.bas - a dialog with most of the Liberty BASIC 4 controls
nomainwin
WindowWidth = 460
WindowHeight = 300
UpperLeftX = 40
UpperLeftY = 40

menu #main, "&File", "E&xit", [quit]
statictext #main.title, "Name:", 12, 12, 60, 20
textbox #main.name, 80, 10, 160, 24
checkbox #main.remember, "Remember me", [remembered], [forgotten], 80, 40, 160, 20
statictext #main.pick, "Pick a colour:", 12, 70, 100, 20
listbox #main.colors, colour$(), [colourPicked], 12, 92, 120, 90
groupbox #main.box, "Preview:", 150, 70, 290, 150
graphicbox #main.preview, 165, 90, 260, 120
button #main.ok, "OK", [okay], UL, 150, 232
button #main.cancel, "Cancel", [quit], UR, 40, 232

colour$(0) = "red"
colour$(1) = "green"
colour$(2) = "blue"
colour$(3) = "yellow"

open "Liberty BASIC 4 controls" for dialog as #main
print #main, "trapclose [quit]"
print #main.name, "Type your name"
print #main.colors, "selectindex 1"

chosen$ = "red"
#main.preview "down ; size 3"
gosub [drawPreview]

[waitHere]
wait

[drawPreview]
print #main.preview, "cls ; color "; chosen$; " ; backcolor white"
print #main.preview, "circlefilled 130 55 40"
print #main.preview, "color black ; size 1"
print #main.preview, "\"; chosen$; " preview"
return

[remembered]
print #main.remember, "value? flag$"
notice "Remember me is now "; flag$
wait

[forgotten]
notice "Remember me is off"
wait

[colourPicked]
print #main.colors, "selection? chosen$"
gosub [drawPreview]
wait

[okay]
print #main.name, "!contents? who$"
print #main.colors, "selection? chosen$"
notice "Hello "; who$; ", you chose "; chosen$
wait

[quit]
confirm "Close the window?"; answer$
if answer$ = "no" then [waitHere]
close #main
end
