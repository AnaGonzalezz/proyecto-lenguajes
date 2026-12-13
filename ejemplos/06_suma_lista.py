def sumar(lista):
    total = 0
    for valor in lista:
        total += valor
    return total

notas = [4, 3, 5]
notas.append(2)
print("Notas:", notas, "- cantidad:", len(notas))
print("Suma:", sumar(notas))
print("Promedio entero:", sumar(notas) // len(notas))
