def es_par(n):
    if n == 0:
        return True
    return es_impar(n - 1)

def es_impar(n):
    if n == 0:
        return False
    return es_par(n - 1)

def sin_usar(x):
    return x * 2
    print("esto nunca se ejecuta")

total = 0
contador = 0
for i in range(1, 7):
    if es_par(i):
        total += i
    elif i > 10:
        print(totl)
print("Suma de los pares:", total)
