'SUB and FUNCTION, plus GOSUB for old style code
print "factorial(6) = "; factorial(6)
print "reverse$ = "; reverse$("Liberty BASIC")
call banner "sub with an argument"
gosub [old_style]
print "back from the gosub"
end

function factorial(n)
    result = 1
    for i = 2 to n
        result = result * i
    next i
    factorial = result
end function

function reverse$(text$)
    out$ = ""
    for i = len(text$) to 1 step -1
        out$ = out$ + mid$(text$, i, 1)
    next i
    reverse$ = out$
end function

sub banner(message$)
    print "== "; upper$(message$); " =="
end sub

[old_style]
print "inside a gosub subroutine"
return
