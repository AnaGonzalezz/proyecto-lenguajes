class TracerError(Exception):
    kind = "Error"

    def __init__(self, message, line, column=None):
        super().__init__(message)
        self.message = message
        self.line = line
        self.column = column

    def describe(self):
        return f"{self.kind} en la línea {self.line}: {self.message}"


class PythonSyntaxError(TracerError):
    kind = "Error de sintaxis"


class UnsupportedError(TracerError):
    kind = "Construcción no soportada"


class ExecutionError(TracerError):
    kind = "Error de ejecución"


def unsupported_message(feature):
    verb = "no forman parte" if feature.startswith(("Los ", "Las ")) else "no forma parte"
    return f"{feature} {verb} del subconjunto de Python soportado"
