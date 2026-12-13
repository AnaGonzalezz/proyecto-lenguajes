a = 48
b = 18
print("Calculando el MCD de", a, "y", b)
while b != 0:
    resto = a % b
    a = b
    b = resto
print("MCD =", a)
if a == 1:
    print("Son primos relativos")
elif a % 2 == 0:
    print("Comparten un divisor par")
else:
    print("Comparten un divisor impar")
