inventario = {"manzana": 12, "pera": 0, "uva": 30}
precios = {"manzana": 1.5, "pera": 2.25, "uva": 0.4}

def vender(producto, cantidad):
    disponible = inventario.get(producto, 0)
    if cantidad > disponible:
        return False, disponible
    inventario[producto] = disponible - cantidad
    return True, inventario[producto]

pedidos = [("manzana", 5), ("pera", 1), ("uva", 12), ("kiwi", 2)]
total_vendido = 0.0
for producto, cantidad in pedidos:
    vendido, quedan = vender(producto, cantidad)
    if vendido:
        valor = cantidad * precios[producto]
        total_vendido += valor
        print(f"Vendidas {cantidad} de {producto}: ${valor:.2f} (quedan {quedan})")
    else:
        print(f"No hay suficiente {producto}: solo quedan {quedan}")

agotados = [producto for producto, cantidad in inventario.items() if cantidad == 0]
inventario["kiwi"] = 8
print(f"Total vendido: ${total_vendido:.2f}")
print("Agotados:", agotados)
for producto in sorted(inventario):
    print(f"{producto:<8}{inventario[producto]:>4}")
