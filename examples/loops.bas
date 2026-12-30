'Every loop form in the language
sum = 0
for i = 1 to 10
    sum = sum + i
next i
print "for/next sum: "; sum

n = 1
while n < 100
    n = n * 2
wend
print "while/wend reached "; n

count = 0
do
    count = count + 1
loop until count = 3
print "do/loop until: "; count

k = 0
do while k < 4
    k = k + 1
loop
print "do while/loop: "; k

select case sum
    case 1 to 49
        print "sum is small"
    case 50
        print "sum is exactly fifty"
    case is > 50
        print "sum is big"
    case else
        print "no idea"
end select
end
