import builtins

SUPPORTED_BUILTINS = {
    "print", "len", "range", "str", "int", "float", "bool", "abs", "max", "min", "sum",
    "sorted", "reversed", "enumerate", "zip", "list", "tuple", "round",
}
LIST_METHODS = {"append", "pop", "insert", "remove", "index", "count", "sort", "reverse", "extend"}
STRING_METHODS = {
    "upper", "lower", "strip", "split", "join", "replace", "find", "count", "startswith", "endswith",
    "isdigit", "title",
}
DICT_METHODS = {"get", "keys", "values", "items", "pop"}
SUPPORTED_METHODS = LIST_METHODS | STRING_METHODS | DICT_METHODS
PYTHON_BUILTINS = {name for name in dir(builtins) if not name.startswith("_") and name.islower()}


def unsupported_builtin_feature(name):
    if name == "input":
        return "La función integrada 'input()' (el visualizador no puede leer del teclado: escriba los datos en el código)"
    return f"La función integrada '{name}()'"
