def recorrer(nodos, cabeza):
    actual = cabeza
    while actual != -1:
        print(nodos[actual][0], end=" -> ")
        actual = nodos[actual][1]
    print("fin")


nodos = [[10, 2], [20, -1], [30, 3], [40, 1]]
cabeza = 0
recorrer(nodos, cabeza)

nodos.append([35, 3])
nodos[2][1] = 4
recorrer(nodos, cabeza)
