cuadrados = []
for i in range(1, 6):
    cuadrados.append(i * i)
print("Cuadrados:", cuadrados)

for i in range(len(cuadrados) - 1, -1, -2):
    print("posición", i, "->", cuadrados[i])

fila = ""
for _ in range(3):
    fila = fila + "*"
    print(fila)
