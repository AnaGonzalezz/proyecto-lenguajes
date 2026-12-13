import difflib
import keyword
import re

from antlr4 import ParseTreeWalker
from antlr4.tree.Tree import TerminalNode

from .analizador import parse_program
from .errores import PythonSyntaxError, unsupported_message
from .generado.Python3Parser import Python3Parser
from .generado.Python3ParserListener import Python3ParserListener
from .subconjunto import PYTHON_BUILTINS, SUPPORTED_BUILTINS, SUPPORTED_METHODS, unsupported_builtin_feature

BUILTIN_NAMES = SUPPORTED_BUILTINS
SUPPORTED_AUGMENTED = {"+=", "-=", "*=", "/=", "//=", "%=", "**="}
UNSUPPORTED_BINARY = {"@", "<<", ">>", "&", "^", "|"}
IDENTIFIER_PATTERN = re.compile(r"(?<![\w.])[A-Za-z_]\w*")
QUOTED_PATTERN = re.compile(r"'[^']*'|\"[^\"]*\"")
HIDDEN_TOKEN_TYPES = {Python3Parser.NEWLINE, Python3Parser.INDENT, Python3Parser.DEDENT, Python3Parser.EOF}
FLOW_ENDING_RULES = (Python3Parser.Return_stmtContext, Python3Parser.Break_stmtContext, Python3Parser.Continue_stmtContext)
MAX_PARSE_TREE_NODES = 5000
MODULE_SCOPE = "<módulo>"


def is_token(node, text=None):
    return isinstance(node, TerminalNode) and (text is None or node.getText() == text)


def single_atom_expr(ctx):
    node = ctx
    while not isinstance(node, Python3Parser.Atom_exprContext):
        if isinstance(node, TerminalNode) or node.getChildCount() != 1:
            return None
        node = node.getChild(0)
    return node


def assigns_to_slice(ctx):
    atom_expr = single_atom_expr(ctx)
    if atom_expr is None or not atom_expr.trailer():
        return False
    last = atom_expr.trailer()[-1]
    if not is_token(last.getChild(0), "["):
        return False
    return any(subscript.COLON() is not None for subscript in last.subscriptlist().subscript_())


def fstring_fields(text):
    fields = []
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
                fields.append(text[start:position])
        position += 1
    return fields


def simple_name(ctx):
    node = ctx
    while not isinstance(node, Python3Parser.Atom_exprContext):
        if isinstance(node, TerminalNode) or node.getChildCount() != 1:
            return None
        node = node.getChild(0)
    if node.trailer() or node.AWAIT() is not None:
        return None
    return node.atom().name()


def is_hidden(node):
    return isinstance(node, TerminalNode) and node.getSymbol().type in HIDDEN_TOKEN_TYPES


def visible_children(node):
    return [child for child in node.getChildren() if not is_hidden(child)]


def last_visible_line(node):
    if isinstance(node, TerminalNode):
        return None if is_hidden(node) else node.getSymbol().line
    for child in reversed(list(node.getChildren())):
        line = last_visible_line(child)
        if line is not None:
            return line
    return None


def expression_items(ctx):
    return [child for child in ctx.getChildren() if not is_token(child)]


class Scope:
    def __init__(self, name, line):
        self.name = name
        self.line = line
        self.stores = {}
        self.reads = {}
        self.parameters = set()
        self.calls = set()
        self.complexity = 1

    def store(self, name, line):
        self.stores.setdefault(name, line)

    def read(self, name, line):
        self.reads.setdefault(name, line)


class StaticAnalyzer(Python3ParserListener):
    def __init__(self, source):
        self.source = source
        self.problems = []
        self.warnings = []
        self.module = Scope(MODULE_SCOPE, 1)
        self.functions = []
        self.scopes = [self.module]
        self.store_names = set()
        self.nesting = 0
        self.max_nesting = 0
        self.loops = 0
        self.conditionals = 0
        self.unresolved_reads = {}
        self.builtin_reads = {}
        self.local_candidates = {}
        self.misspellings = {}
        self.unreachable_blocks = []

    def current(self):
        return self.scopes[-1]

    def unsupported(self, ctx, feature):
        problem = {
            "line": ctx.start.line,
            "column": ctx.start.column + 1,
            "message": unsupported_message(feature),
        }
        if problem not in self.problems:
            self.problems.append(problem)

    def warn(self, line, kind, message):
        self.warnings.append({"line": line, "kind": kind, "message": message})

    def enter_nested(self):
        self.nesting += 1
        self.max_nesting = max(self.max_nesting, self.nesting)

    def exit_nested(self):
        self.nesting -= 1

    def enterClassdef(self, ctx):
        self.unsupported(ctx, "Las clases")

    def enterDecorated(self, ctx):
        self.unsupported(ctx, "Los decoradores")

    def enterTry_stmt(self, ctx):
        self.unsupported(ctx, "Las excepciones ('try')")

    def enterWith_stmt(self, ctx):
        self.unsupported(ctx, "La sentencia 'with'")

    def enterAsync_stmt(self, ctx):
        self.unsupported(ctx, "La palabra 'async'")

    def enterMatch_stmt(self, ctx):
        self.unsupported(ctx, "La sentencia 'match'")

    def enterImport_stmt(self, ctx):
        self.unsupported(ctx, "La sentencia 'import'")

    def enterGlobal_stmt(self, ctx):
        self.unsupported(ctx, "La sentencia 'global'")

    def enterNonlocal_stmt(self, ctx):
        self.unsupported(ctx, "La sentencia 'nonlocal'")

    def enterDel_stmt(self, ctx):
        self.unsupported(ctx, "La sentencia 'del'")

    def enterAssert_stmt(self, ctx):
        self.unsupported(ctx, "La sentencia 'assert'")

    def enterRaise_stmt(self, ctx):
        self.unsupported(ctx, "Las excepciones ('raise')")

    def enterYield_expr(self, ctx):
        self.unsupported(ctx, "La expresión 'yield'")

    def enterLambdef(self, ctx):
        self.unsupported(ctx, "Las funciones lambda")

    def enterLambdef_nocond(self, ctx):
        self.unsupported(ctx, "Las funciones lambda")

    def enterComp_for(self, ctx):
        if ctx.ASYNC() is not None:
            self.unsupported(ctx, "La palabra 'async'")
        for item in expression_items(ctx.exprlist()):
            self.mark_store(item, ctx.start.line)

    def enterStar_expr(self, ctx):
        self.unsupported(ctx, "El operador de desempaquetado '*'")

    def enterAnnassign(self, ctx):
        self.unsupported(ctx, "Las anotaciones de tipo")

    def enterSubscriptlist(self, ctx):
        if len(ctx.subscript_()) > 1:
            self.unsupported(ctx, "Los índices múltiples")

    def enterComp_op(self, ctx):
        symbol = ctx.getText()
        if symbol == "<>":
            self.unsupported(ctx, "El operador '<>'")

    def enterExpr(self, ctx):
        children = list(ctx.getChildren())
        if len(children) == 3 and is_token(children[1]) and children[1].getText() in UNSUPPORTED_BINARY:
            self.unsupported(ctx, f"El operador '{children[1].getText()}'")
        if children and is_token(children[0], "~"):
            self.unsupported(ctx, "Los operadores de bits")

    def enterAtom(self, ctx):
        first = ctx.getChild(0).getText()
        if ctx.NUMBER() is not None:
            text = ctx.NUMBER().getText()
            if text.lower().endswith("j"):
                self.unsupported(ctx, f"Los números complejos como '{text}'")
        for token in ctx.STRING():
            text = token.getText()
            prefix = text[:min(text.find(quote) for quote in "'\"" if quote in text)].lower()
            if "b" in prefix:
                self.unsupported(ctx, "Los literales de bytes")
            if "f" in prefix:
                self.register_fstring_reads(text[len(prefix):], ctx.start.line)
        if first == "{" and ctx.dictorsetmaker() is not None:
            content = ctx.dictorsetmaker()
            if content.comp_for() is not None:
                self.unsupported(ctx, "Las comprensiones de diccionarios y conjuntos")
            elif content.POWER():
                self.unsupported(ctx, "El desempaquetado '**' en diccionarios")
            elif not content.COLON():
                self.unsupported(ctx, "Los conjuntos")
        if first == "...":
            self.unsupported(ctx, "La expresión '...'")
        name = ctx.name()
        if name is not None and id(name) not in self.store_names:
            self.register_read(name.getText(), ctx.start.line)
            if name.getText() in PYTHON_BUILTINS and name.getText() not in SUPPORTED_BUILTINS:
                self.builtin_reads.setdefault(name.getText(), ctx)

    def register_fstring_reads(self, body, line):
        for field in fstring_fields(body):
            expression = QUOTED_PATTERN.sub("", field.split("!")[0] if "!=" not in field else field)
            for match in IDENTIFIER_PATTERN.finditer(expression):
                word = match.group(0)
                if not keyword.iskeyword(word):
                    self.register_read(word, line)

    def enterAtom_expr(self, ctx):
        if ctx.AWAIT() is not None:
            self.unsupported(ctx, "La palabra 'await'")
        trailers = ctx.trailer()
        if trailers and ctx.atom().name() is not None and is_token(trailers[0].getChild(0), "("):
            self.current().calls.add(ctx.atom().name().getText())
        for position, trailer in enumerate(trailers):
            if not is_token(trailer.getChild(0), "."):
                continue
            method = trailer.name().getText()
            is_call = position + 1 < len(trailers) and is_token(trailers[position + 1].getChild(0), "(")
            if not is_call:
                self.unsupported(trailer, f"El acceso al atributo '.{method}'")
            elif method not in SUPPORTED_METHODS:
                self.unsupported(trailer, f"El método '.{method}()'")

    def enterArgument(self, ctx):
        if is_token(ctx.getChild(0)):
            self.unsupported(ctx, "Los argumentos con '*' o '**'")
        if ctx.getChildCount() == 3 and is_token(ctx.getChild(1), "="):
            keyword = ctx.test(0)
            while not isinstance(keyword, Python3Parser.AtomContext) and keyword.getChildCount() == 1:
                keyword = keyword.getChild(0)
            if isinstance(keyword, Python3Parser.AtomContext) and keyword.name() is not None:
                self.store_names.add(id(keyword.name()))

    def register_read(self, name, line):
        self.current().read(name, line)

    def mark_store(self, target_ctx, line):
        name = simple_name(target_ctx)
        if name is not None:
            self.store_names.add(id(name))
            self.current().store(name.getText(), line)

    def enterExpr_stmt(self, ctx):
        line = ctx.start.line
        if ctx.augassign() is not None:
            symbol = ctx.augassign().getText()
            if symbol not in SUPPORTED_AUGMENTED:
                self.unsupported(ctx.augassign(), f"El operador '{symbol}'")
            name = simple_name(ctx.testlist_star_expr(0))
            if name is not None:
                self.current().store(name.getText(), line)
            return
        sides = ctx.testlist_star_expr()
        for target in sides[:-1]:
            for item in expression_items(target):
                if assigns_to_slice(item):
                    self.unsupported(item, "Asignar a una rebanada")
                self.mark_store(item, line)

    def enterFor_stmt(self, ctx):
        self.loops += 1
        self.current().complexity += 1
        if len(ctx.block()) > 1:
            self.unsupported(ctx, "El 'else' de un ciclo")
        for item in expression_items(ctx.exprlist()):
            self.mark_store(item, ctx.start.line)
        self.enter_nested()

    def exitFor_stmt(self, ctx):
        self.exit_nested()

    def enterWhile_stmt(self, ctx):
        self.loops += 1
        self.current().complexity += 1
        if len(ctx.block()) > 1:
            self.unsupported(ctx, "El 'else' de un ciclo")
        if ctx.test().getText() in ("True", "1") and not self.contains_break(ctx.block(0)):
            self.warn(ctx.start.line, "ciclo-infinito", "el ciclo 'while' nunca termina: su condición siempre es verdadera y no tiene 'break'")
        self.enter_nested()

    def exitWhile_stmt(self, ctx):
        self.exit_nested()

    def contains_break(self, node):
        if isinstance(node, Python3Parser.Break_stmtContext):
            return True
        if isinstance(node, (TerminalNode, Python3Parser.While_stmtContext, Python3Parser.For_stmtContext, Python3Parser.FuncdefContext)):
            return False
        return any(self.contains_break(child) for child in node.getChildren())

    def enterIf_stmt(self, ctx):
        conditions = len(ctx.test())
        self.conditionals += conditions
        self.current().complexity += conditions
        self.enter_nested()

    def exitIf_stmt(self, ctx):
        self.exit_nested()

    def enterOr_test(self, ctx):
        self.current().complexity += len(ctx.and_test()) - 1

    def enterAnd_test(self, ctx):
        self.current().complexity += len(ctx.not_test()) - 1

    def enterFuncdef(self, ctx):
        name = ctx.name().getText()
        if len(self.scopes) > 1:
            self.unsupported(ctx, "Las funciones definidas dentro de otras funciones")
        if ctx.test() is not None:
            self.unsupported(ctx, "Las anotaciones de tipo")
        scope = Scope(name, ctx.start.line)
        scope.end_line = last_visible_line(ctx)
        arguments = ctx.parameters().typedargslist()
        if arguments is not None:
            for child in arguments.getChildren():
                if is_token(child, ","):
                    continue
                if not isinstance(child, Python3Parser.TfpdefContext):
                    self.unsupported(arguments, "Los parámetros con valores por defecto, '*' o '**'")
                    continue
                if child.test() is not None:
                    self.unsupported(child, "Las anotaciones de tipo")
                scope.parameters.add(child.name().getText())
                scope.store(child.name().getText(), ctx.start.line)
        self.module.store(name, ctx.start.line)
        self.functions.append(scope)
        self.scopes.append(scope)
        self.enter_nested()

    def exitFuncdef(self, ctx):
        self.exit_nested()
        scope = self.scopes.pop()
        for name, line in scope.reads.items():
            if name not in scope.stores:
                self.unresolved_reads.setdefault(name, line)
                self.module.reads.setdefault(name, line)
                self.local_candidates.setdefault(name, set()).update(scope.stores)
        for name, line in scope.stores.items():
            if name not in scope.reads and name not in scope.parameters and not name.startswith("_"):
                self.warn(line, "variable-sin-uso", f"la variable local '{name}' de {scope.name}() se asigna pero nunca se usa")

    def enterBlock(self, ctx):
        self.check_unreachable(ctx.stmt())

    def enterFile_input(self, ctx):
        self.check_unreachable(ctx.stmt())

    def check_unreachable(self, statements):
        for position, statement in enumerate(statements[:-1]):
            simple = statement.simple_stmts()
            if simple is None:
                continue
            last = simple.simple_stmt()[-1].getChild(0)
            if isinstance(last, Python3Parser.Flow_stmtContext) and isinstance(last.getChild(0), FLOW_ENDING_RULES):
                keyword = last.getChild(0).start.text
                following = statements[position + 1]
                self.unreachable_blocks.append((following, statements[-1], keyword))
                self.warn(
                    following.start.line,
                    "codigo-inalcanzable",
                    f"esta línea nunca se ejecuta porque está después de un '{keyword}'",
                )
                return

    def exitFile_input(self, ctx):
        function_names = {scope.name for scope in self.functions}
        for name, line in self.module.stores.items():
            if name in function_names or name in self.module.reads or name.startswith("_"):
                continue
            self.warn(line, "variable-sin-uso", f"la variable '{name}' se asigna pero nunca se usa")
        known = set(self.module.stores) | BUILTIN_NAMES
        every_store = set(self.module.stores)
        for scope in self.functions:
            every_store |= set(scope.stores)
        for name, ctx in self.builtin_reads.items():
            if name not in every_store:
                self.unsupported(ctx, unsupported_builtin_feature(name))
        for name, line in self.module.reads.items():
            if name in known or (name in self.builtin_reads and name not in every_store):
                continue
            candidates = known | self.local_candidates.get(name, set())
            suggestion = difflib.get_close_matches(name, sorted(candidates), n=1, cutoff=0.6)
            hint = f"; ¿quiso decir '{suggestion[0]}'?" if suggestion else ""
            if suggestion:
                self.misspellings[name] = suggestion[0]
            self.warn(line, "nombre-sin-definir", f"el nombre '{name}' se usa pero nunca se le asigna un valor{hint}")
        called = set(self.module.calls)
        for scope in self.functions:
            called |= scope.calls
        for scope in self.functions:
            if scope.name not in called:
                self.warn(scope.line, "funcion-sin-uso", f"la función '{scope.name}' se define pero nunca se llama")
        self.warnings.sort(key=lambda warning: warning["line"])

    def recursion_kind(self, scope):
        function_calls = {function.name: function.calls for function in self.functions}
        if scope.name in scope.calls:
            return "directa"
        pending = [name for name in scope.calls if name in function_calls]
        seen = set()
        while pending:
            name = pending.pop()
            if name in seen:
                continue
            seen.add(name)
            if scope.name in function_calls[name]:
                return "indirecta"
            pending.extend(callee for callee in function_calls[name] if callee in function_calls)
        return None

    def metrics(self):
        lines = self.source.splitlines()
        code_lines = [line for line in lines if line.strip() and not line.strip().startswith("#")]
        return {
            "totalLines": len(lines),
            "codeLines": len(code_lines),
            "functions": len(self.functions),
            "loops": self.loops,
            "conditionals": self.conditionals,
            "maxNesting": self.max_nesting,
            "moduleComplexity": self.module.complexity,
        }

    def function_summaries(self):
        return [
            {
                "name": scope.name,
                "line": scope.line,
                "endLine": scope.end_line,
                "parameters": sorted(scope.parameters, key=lambda name: scope.stores[name]),
                "complexity": scope.complexity,
                "recursion": self.recursion_kind(scope),
                "calls": sorted(name for name in scope.calls if name not in BUILTIN_NAMES),
            }
            for scope in self.functions
        ]

    def result(self):
        return {
            "problems": sorted(self.problems, key=lambda problem: (problem["line"], problem["column"])),
            "warnings": self.warnings,
            "metrics": self.metrics(),
            "functions": self.function_summaries(),
        }


def run_analyzer(tree, source):
    analyzer = StaticAnalyzer(source)
    ParseTreeWalker.DEFAULT.walk(analyzer, tree)
    return analyzer


def analyze_program(tree, source):
    return run_analyzer(tree, source).result()


def analyze_source(source):
    try:
        tree = parse_program(source)
    except PythonSyntaxError as error:
        return {
            "syntaxError": {"line": error.line, "column": error.column, "message": error.describe()},
            "problems": [],
            "warnings": [],
        }
    analysis = analyze_program(tree, source)
    return {"syntaxError": None, "problems": analysis["problems"], "warnings": analysis["warnings"]}


def build_parse_tree(tree):
    counter = [0]

    def convert(node, compact=True):
        if isinstance(node, TerminalNode):
            token = node.getSymbol()
            if token.type in HIDDEN_TOKEN_TYPES:
                return None
            counter[0] += 1
            name = Python3Parser.symbolicNames[token.type] if token.type < len(Python3Parser.symbolicNames) else "TOKEN"
            return {"token": name, "text": token.text, "line": token.line}
        chain = [Python3Parser.ruleNames[node.getRuleIndex()]]
        while compact and len(visible_children(node)) == 1 and not isinstance(visible_children(node)[0], TerminalNode):
            node = visible_children(node)[0]
            chain.append(Python3Parser.ruleNames[node.getRuleIndex()])
        counter[0] += 1
        children = [converted for converted in (convert(child) for child in visible_children(node)) if converted is not None]
        converted = {"rule": chain[-1], "line": node.start.line, "children": children}
        if len(chain) > 1:
            converted["chain"] = chain
        return converted

    parse_tree = convert(tree, compact=False)
    return parse_tree if counter[0] <= MAX_PARSE_TREE_NODES else None
