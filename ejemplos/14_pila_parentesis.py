def balanceado(texto):
    pila = []
    for caracter in texto:
        if caracter == "(" or caracter == "[":
            pila.append(caracter)
        elif caracter == ")" or caracter == "]":
            if len(pila) == 0:
                return False
            tope = pila.pop()
            if caracter == ")" and tope != "(":
                return False
            if caracter == "]" and tope != "[":
                return False
    return len(pila) == 0


print("(a[1] + b) ->", balanceado("(a[1] + b)"))
print("([)] ->", balanceado("([)]"))
