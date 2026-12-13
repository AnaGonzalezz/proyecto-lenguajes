from antlr4 import CommonTokenStream, InputStream
from antlr4.error.ErrorListener import ErrorListener

from .errores import PythonSyntaxError
from .generado.Python3Lexer import Python3Lexer
from .generado.Python3Parser import Python3Parser


def describe_token(token):
    if token is None:
        return "un carácter no reconocido"
    if token.type == Python3Parser.EOF:
        return "el final del archivo"
    if token.type == Python3Parser.NEWLINE:
        return "un fin de línea"
    if token.type == Python3Parser.INDENT:
        return "una sangría"
    if token.type == Python3Parser.DEDENT:
        return "el fin de un bloque"
    return f"'{token.text}'"


class SpanishErrorListener(ErrorListener):
    def syntaxError(self, recognizer, offendingSymbol, line, column, msg, e):
        if isinstance(recognizer, Python3Lexer):
            raise PythonSyntaxError(f"carácter no reconocido (columna {column + 1})", line)
        if offendingSymbol is not None and offendingSymbol.type == Python3Parser.INDENT:
            raise PythonSyntaxError("sangría inesperada", line)
        raise PythonSyntaxError(
            f"no se esperaba {describe_token(offendingSymbol)} (columna {column + 1})", line
        )


def parse_program(source):
    if not source.endswith("\n"):
        source += "\n"
    listener = SpanishErrorListener()
    lexer = Python3Lexer(InputStream(source))
    lexer.removeErrorListeners()
    lexer.addErrorListener(listener)
    parser = Python3Parser(CommonTokenStream(lexer))
    parser.removeErrorListeners()
    parser.addErrorListener(listener)
    return parser.file_input()
