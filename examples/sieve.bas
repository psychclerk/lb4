'Sieve of Eratosthenes - arrays, modulus and string building
limit = 100
dim flags(100)
for i = 2 to limit
    flags(i) = 1
next i

for i = 2 to sqr(limit)
    if flags(i) = 1 then
        for j = i * i to limit step i
            flags(j) = 0
        next j
    end if
next i

primes = 0
line$ = ""
for i = 2 to limit
    if flags(i) = 1 then
        primes = primes + 1
        line$ = line$ + str$(i) + " "
    end if
next i
print "primes below "; limit; ": "; primes
print line$
end
