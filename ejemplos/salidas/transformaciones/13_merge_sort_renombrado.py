def mezclar(izquierda, derecha):
    resultado = []
    i = 0
    j = 0
    while i < len(izquierda) and j < len(derecha):
        if izquierda[i] <= derecha[j]:
            resultado.append(izquierda[i])
            i += 1
        else:
            resultado.append(derecha[j])
            j += 1
    while i < len(izquierda):
        resultado.append(izquierda[i])
        i += 1
    while j < len(derecha):
        resultado.append(derecha[j])
        j += 1
    return resultado


def ordenar(lista):
    if len(lista) <= 1:
        return lista
    medio = len(lista) // 2
    mitad_izquierda = []
    derecha = []
    for k in range(len(lista)):
        if k < medio:
            mitad_izquierda.append(lista[k])
        else:
            derecha.append(lista[k])
    return mezclar(ordenar(mitad_izquierda), ordenar(derecha))


numeros = [38, 27, 43, 3, 9, 82, 10]
print("Antes:", numeros)
print("Después:", ordenar(numeros))
