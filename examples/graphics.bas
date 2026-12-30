'Graphics: bars, circles and text, with a window close trap
nomainwin
WindowWidth = 520
WindowHeight = 420
open "Liberty BASIC graphics" for graphics_nsb as #g
print #g, "trapclose [quit]"
print #g, "down"
print #g, "fill white"

'axes
print #g, "color darkblue; size 2"
print #g, "line 40 360 480 360"
print #g, "line 40 360 40 40"

'bar chart - boxfilled paints with the current colour
for i = 1 to 8
    barHeight = 30 + i * 28
    x = 50 + i * 45
    print #g, "color ltblue"
    print #g, "boxfilled "; x; " "; 360 - barHeight; " "; x + 30; " 360"
    print #g, "color navy; place "; x + 4; " "; 336 - barHeight; ";\"; i
next i

'circles
print #g, "color darkred"
print #g, "circlefilled 400 90 34"
print #g, "color darkgreen"
print #g, "circle 400 90 46"

'caption
print #g, "color black"
print #g, "font "; chr$(34); "DejaVu Sans"; chr$(34); " 12 bold"
print #g, "place 40 392"
print #g, "\Liberty BASIC 4 - Python + wxPython"
print #g, "flush"

notice "The window is drawn. Close it to quit."
wait

[quit]
close #g
end
