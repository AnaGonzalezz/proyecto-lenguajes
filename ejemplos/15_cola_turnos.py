cola = []
llegadas = ["Ana", "Luis", "Marta", "Juan"]
for nombre in llegadas:
    cola.append(nombre)
    print("Llega", nombre, "- en espera:", len(cola))

atendidos = 0
while len(cola) > 0:
    persona = cola.pop(0)
    atendidos += 1
    print("Atendiendo a", persona, "- quedan:", cola)
print("Total atendidos:", atendidos)
