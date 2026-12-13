def busqueda_binaria(lista, objetivo):
    izquierda = 0
    derecha = len(lista) - 1
    while izquierda <= derecha:
        medio = (izquierda + derecha) // 2
        if lista[medio] == objetivo:
            return medio
        elif lista[medio] < objetivo:
            izquierda = medio + 1
        else:
            derecha = medio - 1
    return -1

ordenados = [2, 5, 8, 12, 16, 23, 38, 56]
print("23 está en la posición", busqueda_binaria(ordenados, 23))
print("7 está en la posición", busqueda_binaria(ordenados, 7))
