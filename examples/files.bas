'File output and input, plus USING for formatted numbers
path$ = "numbers.txt"
open path$ for output as #out
for i = 1 to 5
    print #out, i; " "; i * i; " "; i / 3
next i
close #out

print "wrote "; path$
open path$ for input as #in
while eof(#in) = 0
    line input #in, row$
    print "read: "; row$
wend
close #in
print using("pi is %8.5f", pi)
end
