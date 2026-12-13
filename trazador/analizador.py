import re

from antlr4 import CommonTokenStream, InputStream
from antlr4.error.ErrorListener import ErrorListener

from .errores import PythonSyntaxError
from .generado.Python3Lexer import Python3Lexer
from .generado.Python3LexerBase import INCONSISTENT_DEDENT_MESSAGE
from .generado.Python3Parser import Python3Parser

OPENING_BRACKETS = {"(": ")", "[": "]", "{": "}"}
CLOSING_BRACKETS = {")", "]", "}"}
CONDITION_KEYWORDS = {"if", "elif", "while"}
MISSING_TOKEN_PATTERN = re.compile(r"missing (.+?) at ")


def describe_token(token):
    if token is None:
        return "un carácter no reconocido"
    if token.type == Python3Parser.EOF:
        return "el final del archivo"
    if token.type == Python3Parser.NEWLINE:
        return "el fin de la línea"
    if token.type == Python3Parser.INDENT:
        return "una sangría"
    if token.type == Python3Parser.DEDENT:
        return "el fin de un bloque"
    return f"'{token.text}'"


def find_unclosed_bracket(tokens):
    open_brackets = []
    for token in tokens:
        if token.text in OPENING_BRACKETS:
            open_brackets.append(token)
        elif token.text in CLOSING_BRACKETS and open_brackets:
            open_brackets.pop()
    return open_brackets[-1] if open_brackets else None


def first_token_of_line(tokens, line):
    for token in tokens:
        if token.line == line and token.type not in (Python3Parser.INDENT, Python3Parser.DEDENT):
            return token
    return None


def describe_missing(expected):
    if expected == "':'":
        return "falta ':' al final de la línea"
    if expected == "INDENT":
        return "se esperaba un bloque con sangría en la línea siguiente"
    return f"falta {expected}"


def explain_parser_error(parser, token, message):
    if token.type == Python3Parser.INDENT:
        return "sangría inesperada: esta línea tiene más espacios al inicio que la anterior", token
    if message.startswith("missing INDENT"):
        return "se esperaba un bloque con sangría después de ':'", token
    if token.type == Python3Parser.UNKNOWN_CHAR:
        if token.text in ("'", '"'):
            return "cadena sin cerrar: falta la comilla de cierre", token
        return f"carácter no reconocido '{token.text}'", token
    previous_tokens = parser.getTokenStream().tokens[:token.tokenIndex]
    line_start = first_token_of_line(previous_tokens + [token], token.line)
    if token.text == "=" and line_start is not None and line_start.text in CONDITION_KEYWORDS:
        return "para comparar se usa '==', pues '=' es asignación", token
    unclosed = find_unclosed_bracket(previous_tokens)
    if unclosed is not None and unclosed.line < token.line:
        return f"este '{unclosed.text}' no se cerró con '{OPENING_BRACKETS[unclosed.text]}'", unclosed
    missing = MISSING_TOKEN_PATTERN.match(message)
    if missing:
        return describe_missing(missing.group(1)), token
    return f"no se esperaba {describe_token(token)}", token


class SpanishErrorListener(ErrorListener):
    def syntaxError(self, recognizer, offendingSymbol, line, column, msg, e):
        if isinstance(recognizer, Python3Lexer):
            if msg == INCONSISTENT_DEDENT_MESSAGE:
                raise PythonSyntaxError(
                    "la sangría no coincide con la de ningún bloque anterior", line, column + 1
                )
            raise PythonSyntaxError(f"carácter no reconocido (columna {column + 1})", line, column + 1)
        explanation, location = explain_parser_error(recognizer, offendingSymbol, msg)
        raise PythonSyntaxError(explanation, location.line, location.column + 1)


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
