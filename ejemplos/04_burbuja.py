def burbuja(lista):
    n = len(lista)
    for i in range(n - 1):
        for j in range(n - 1 - i):
            if lista[j] > lista[j + 1]:
                lista[j], lista[j + 1] = lista[j + 1], lista[j]
    return lista

numeros = [5, 2, 9, 1, 6]
print("Antes:", numeros)
burbuja(numeros)
print("Después:", numeros)
