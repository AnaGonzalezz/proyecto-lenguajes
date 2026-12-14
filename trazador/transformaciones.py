import keyword
import re
from pathlib import Path

from .analisis_estatico import last_visible_line, run_analyzer
from .analizador import parse_program
from .errores import TracerError
from .generado.Python3Lexer import Python3Lexer
from .subconjunto import SUPPORTED_BUILTINS

IDENTIFIER_PATTERN = re.compile(r"(?<![\w.])[A-Za-z_]\w*")
QUOTED_PATTERN = re.compile(r"'[^']*'|\"[^\"]*\"")
OPENING_BRACKETS = {"(", "[", "{"}
CLOSING_BRACKETS = {")", "]", "}"}


class TransformationError(Exception):
    def __init__(self, message):
        super().__init__(message)
        self.message = message


class NameOccurrence:
    def __init__(self, name, start, stop, line, is_definition=False):
        self.name = name
        self.start = start
        self.stop = stop
        self.line = line
        self.is_definition = is_definition


def line_ending(path):
    return "\r\n" if b"\r\n" in Path(path).read_bytes() else "\n"


def parse_and_analyze(source):
    try:
        tree = parse_program(source)
    except TracerError as error:
        raise TransformationError(f"no se puede transformar un programa con errores: {error.describe()}")
    return tree, run_analyzer(tree, source)


def visible_tokens(tree):
    return [token for token in tree.parser.getTokenStream().tokens if token.channel == 0 and token.type != -1]


def fstring_prefix_length(text):
    quote_position = min(text.find(quote) for quote in "'\"" if quote in text)
    prefix = text[:quote_position].lower()
    return quote_position if "f" in prefix else None


def fstring_occurrences(token):
    text = token.text
    prefix_length = fstring_prefix_length(text)
    if prefix_length is None:
        return []
    occurrences = []
    depth = 0
    start = None
    position = 0
    while position < len(text):
        character = text[position]
        if depth == 0 and text[position:position + 2] in ("{{", "}}"):
            position += 2
            continue
        if character == "{":
            if depth == 0:
                start = position + 1
            depth += 1
        elif character == "}" and depth > 0:
            depth -= 1
            if depth == 0:
                occurrences.extend(field_occurrences(token, text[start:position], start))
        position += 1
    return occurrences


def field_occurrences(token, field, offset):
    expression_end = len(field)
    for separator in ("!", ":"):
        position = field.find(separator)
        if position != -1 and field[position:position + 2] != "!=":
            expression_end = min(expression_end, position)
    expression = QUOTED_PATTERN.sub(lambda match: " " * len(match.group(0)), field[:expression_end])
    found = []
    for match in IDENTIFIER_PATTERN.finditer(expression):
        word = match.group(0)
        if keyword.iskeyword(word):
            continue
        start = token.start + offset + match.start()
        found.append(NameOccurrence(word, start, start + len(word), token.line))
    return found


def name_occurrences(tree):
    tokens = visible_tokens(tree)
    occurrences = []
    depth = 0
    for position, token in enumerate(tokens):
        if token.text in OPENING_BRACKETS:
            depth += 1
        elif token.text in CLOSING_BRACKETS:
            depth = max(0, depth - 1)
        if token.type == Python3Lexer.STRING:
            occurrences.extend(fstring_occurrences(token))
            continue
        if token.type != Python3Lexer.NAME:
            continue
        previous = tokens[position - 1].text if position > 0 else ""
        following = tokens[position + 1].text if position + 1 < len(tokens) else ""
        if previous == ".":
            continue
        if depth > 0 and following == "=":
            continue
        occurrences.append(NameOccurrence(token.text, token.start, token.stop + 1, token.line, previous == "def"))
    return occurrences


def function_at(analyzer, line):
    for scope in analyzer.functions:
        if scope.line <= line <= scope.end_line:
            return scope
    return None


def occurrence_scope(analyzer, occurrence):
    if occurrence.is_definition:
        return None
    return function_at(analyzer, occurrence.line)


def is_local(scope, name):
    return scope is not None and name in scope.stores


def select_occurrences(analyzer, occurrences, name, target_scope):
    selected = []
    for occurrence in occurrences:
        if occurrence.name != name:
            continue
        scope = occurrence_scope(analyzer, occurrence)
        if target_scope is not None:
            if scope is target_scope:
                selected.append(occurrence)
        elif not is_local(scope, name):
            selected.append(occurrence)
    return selected


def affected_scopes(analyzer, selected):
    return {id(occurrence_scope(analyzer, occurrence)) for occurrence in selected}


def check_new_name(new_name):
    if not new_name.isidentifier():
        raise TransformationError(f"'{new_name}' no es un nombre válido: use letras, dígitos y '_', sin empezar por un dígito")
    if keyword.iskeyword(new_name):
        raise TransformationError(f"'{new_name}' es una palabra reservada de Python")
    if new_name in SUPPORTED_BUILTINS:
        raise TransformationError(f"'{new_name}' es una función integrada; ocultarla cambiaría el programa")


def check_collision(analyzer, occurrences, selected, new_name):
    scopes = affected_scopes(analyzer, selected)
    for occurrence in occurrences:
        if occurrence.name == new_name and id(occurrence_scope(analyzer, occurrence)) in scopes:
            raise TransformationError(f"el nombre '{new_name}' ya se usa en la línea {occurrence.line}; elija otro")
    for scope in analyzer.functions:
        if id(scope) in scopes and new_name in scope.stores:
            raise TransformationError(f"el nombre '{new_name}' ya es una variable de {scope.name}(); elija otro")


def apply_edits(source, edits):
    ordered = sorted(edits, key=lambda edit: edit[0], reverse=True)
    result = source
    limit = len(source) + 1
    for start, stop, text in ordered:
        if stop > limit:
            continue
        result = result[:start] + text + result[stop:]
        limit = start
    return result


def ensure_valid(code):
    try:
        parse_program(code)
    except TracerError as error:
        raise TransformationError(f"la transformación produjo código inválido: {error.describe()}")


def describe_lines(lines):
    unique = sorted(set(lines))
    if len(unique) == 1:
        return f"la línea {unique[0]}"
    return "las líneas " + ", ".join(str(line) for line in unique[:-1]) + f" y {unique[-1]}"


def rename_symbol(source, old_name, new_name, line=None):
    old_name = old_name.strip()
    new_name = new_name.strip()
    if old_name == new_name:
        raise TransformationError("el nombre nuevo es igual al actual")
    check_new_name(new_name)
    tree, analyzer = parse_and_analyze(source)
    occurrences = name_occurrences(tree)
    function = function_at(analyzer, line) if line is not None else None
    target_scope = function if is_local(function, old_name) else None
    selected = select_occurrences(analyzer, occurrences, old_name, target_scope)
    if not selected:
        raise TransformationError(f"no se encontró el nombre '{old_name}' en el programa")
    undefined = target_scope is None and old_name not in analyzer.module.stores
    if not undefined:
        check_collision(analyzer, occurrences, selected, new_name)
    code = apply_edits(source, [(occurrence.start, occurrence.stop, new_name) for occurrence in selected])
    ensure_valid(code)
    lines = describe_lines([occurrence.line for occurrence in selected])
    if undefined:
        description = f"'{old_name}' nunca se definía; se cambió por '{new_name}' en {lines}"
    else:
        where = f"dentro de {target_scope.name}()" if target_scope is not None else "en el programa"
        description = f"'{old_name}' se renombró a '{new_name}' {where}: {len(selected)} uso(s) en {lines}"
    return {"codigo": code, "cambios": [{"linea": selected[0].line, "descripcion": description}]}


def line_starts(source):
    starts = [0]
    for position, character in enumerate(source):
        if character == "\n":
            starts.append(position + 1)
    return starts


def unreachable_ranges(analyzer):
    ranges = []
    for first, last, flow_keyword in analyzer.unreachable_blocks:
        ranges.append((first.start.line, last_visible_line(last), flow_keyword))
    ranges.sort()
    kept = []
    for start, stop, flow_keyword in ranges:
        if kept and start <= kept[-1][1]:
            continue
        kept.append((start, stop, flow_keyword))
    return kept


def correct_source(source):
    tree, analyzer = parse_and_analyze(source)
    occurrences = name_occurrences(tree)
    starts = line_starts(source)
    edits = []
    changes = []
    removed_lines = set()
    for start_line, stop_line, flow_keyword in unreachable_ranges(analyzer):
        begin = starts[start_line - 1]
        end = starts[stop_line] if stop_line < len(starts) else len(source)
        edits.append((begin, end, ""))
        removed_lines.update(range(start_line, stop_line + 1))
        lines = f"la línea {start_line}" if start_line == stop_line else f"las líneas {start_line} a {stop_line}"
        changes.append({"linea": start_line, "descripcion": f"se eliminó el código inalcanzable de {lines}, que estaba después de '{flow_keyword}'"})
    for wrong, suggestion in sorted(analyzer.misspellings.items()):
        selected = [
            occurrence for occurrence in select_occurrences(analyzer, occurrences, wrong, None)
            if occurrence.line not in removed_lines
        ]
        if not selected:
            continue
        edits.extend((occurrence.start, occurrence.stop, suggestion) for occurrence in selected)
        changes.append({
            "linea": selected[0].line,
            "descripcion": f"'{wrong}' se cambió por '{suggestion}' en {describe_lines([o.line for o in selected])}",
        })
    if not edits:
        return {"codigo": source, "cambios": []}
    code = apply_edits(source, edits)
    ensure_valid(code)
    changes.sort(key=lambda change: change["linea"])
    return {"codigo": code, "cambios": changes}
