def hanoi(n, origen, destino, auxiliar):
    if n == 0:
        return 0
    antes = hanoi(n - 1, origen, auxiliar, destino)
    print("Mover disco", n, "de", origen, "a", destino)
    despues = hanoi(n - 1, auxiliar, destino, origen)
    return antes + despues + 1


total = hanoi(3, "A", "C", "B")
print("Movimientos:", total)
