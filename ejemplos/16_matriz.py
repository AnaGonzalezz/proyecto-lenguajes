def transpuesta(matriz):
    filas = len(matriz)
    columnas = len(matriz[0])
    resultado = []
    for j in range(columnas):
        fila = []
        for i in range(filas):
            fila.append(matriz[i][j])
        resultado.append(fila)
    return resultado


m = [[1, 2, 3], [4, 5, 6]]
t = transpuesta(m)
for fila in t:
    print(fila)
