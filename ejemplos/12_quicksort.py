def particion(lista, inicio, fin):
    pivote = lista[fin]
    i = inicio - 1
    for j in range(inicio, fin):
        if lista[j] <= pivote:
            i += 1
            lista[i], lista[j] = lista[j], lista[i]
    lista[i + 1], lista[fin] = lista[fin], lista[i + 1]
    return i + 1


def quicksort(lista, inicio, fin):
    if inicio < fin:
        p = particion(lista, inicio, fin)
        quicksort(lista, inicio, p - 1)
        quicksort(lista, p + 1, fin)


numeros = [7, 2, 9, 4, 1, 8, 3]
print("Antes:", numeros)
quicksort(numeros, 0, len(numeros) - 1)
print("Después:", numeros)
